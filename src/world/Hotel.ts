import * as THREE from 'three';
import type { Assets } from '../core/Assets';
import type { QualityProfile } from '../core/Settings';
import { patchStaticMaterial, type ProbeBox } from '../render/StaticMaterial';
import { CollisionWorld, type AABB, type Walkable } from './Collision';
import { DoorSystem, type DoorDef } from './Doors';
import { ElevatorSystem, type ElevatorDef } from './Elevators';
import type { Behavior } from './Ambient';
import { NavGrid, type NavBake, type NavSource } from '../ai/NavGrid';
import type { PopSeat } from '../ai/Population';
import { ceilingAt, visibleZones, zoneAt, type CeilingRegion, type PortalDef, type ZoneDef } from './Zones';

/**
 * The Hotel Aurelian level (Milestone 2): one connected building split into zones, each exported
 * as its own glTF with its own lightmaps and reflection probe.
 *
 * - Zones load on demand: the lobby and elevators block the start, everything else streams in the
 *   background (doors into a zone stay shut until it has loaded).
 * - Portal culling: each frame only the camera's zone and zones visible through open doorways in
 *   the view frustum are rendered.
 * - Doors and elevators are driven by DoorSystem / ElevatorSystem; their collider boxes are
 *   switched by state.
 */

export interface NpcSpawn {
  id: string;
  model: string;
  anim: string;
  position: [number, number, number];
  rotY: number;
  zone: string;
  /** ambient behaviour (phase 3); idle variation when absent */
  behavior?: Behavior;
}

/** Irradiance sampled from the bake on a horizontal grid; used to light dynamic characters. */
export interface LightGrid {
  origin: [number, number];
  cell: number;
  nx: number;
  nz: number;
  levels: { y: number; data: number[] }[];
}

export interface HotelManifest {
  version: number;
  zones: Record<string, ZoneDef>;
  lightmaps: Record<string, { file: string; scale: number; zone: string }>;
  objects: Record<string, { atlas: string | null; zone: string; dynamic: boolean }>;
  colliders: AABB[];
  walkable: Walkable[];
  ceilings: CeilingRegion[];
  doors: DoorDef[];
  portals: PortalDef[];
  elevators: ElevatorDef[];
  spawn: { position: [number, number, number]; rotY: number };
  npcs: NpcSpawn[];
  /** seat placements (Milestone 3 schedules) */
  seats?: PopSeat[];
  background?: { file: string; intensity: number };
  lightGrid?: LightGrid;
}

export const LEVEL_DIR = 'assets/hotel/';

/** Zones loaded before play starts; the rest stream in afterwards (in this order first). */
const BLOCKING = ['lobby', 'elevators'];
const STREAM_ORDER = ['restaurant', 'bar', 'upper', 'service', 'kitchen', 'suite', 'room101', 'room102', 'housekeeping'];

interface ZoneRuntime {
  id: string;
  def: ZoneDef;
  root: THREE.Group;
  envMap: THREE.Texture | null;
  probe: ProbeBox;
  loaded: boolean;
  loading: Promise<void> | null;
}

export class Hotel {
  readonly root = new THREE.Group();
  /** door leaves live outside the zone roots: visible when either side is visible */
  readonly doorRoot = new THREE.Group();
  readonly zones = new Map<string, ZoneRuntime>();
  readonly collision: CollisionWorld;
  readonly doors: DoorSystem;
  readonly elevators: ElevatorSystem;
  readonly stats = { meshes: 0, triangles: 0, materials: 0 };
  background: THREE.Texture | null = null;
  /** NPC navigation grid (Milestone 3), null if nav.json is missing */
  nav: NavGrid | null = null;
  visible = new Set<string>();
  onZoneLoaded: (id: string) => void = () => undefined;

  private matCache = new Map<string, THREE.Material>();
  private nodes = new Map<string, THREE.Object3D>();
  private frustum = new THREE.Frustum();
  private projView = new THREE.Matrix4();
  private tmpBox = new THREE.Box3();
  private camZone: string | null = null;

  private constructor(
    private assets: Assets,
    private renderer: THREE.WebGLRenderer,
    private profile: QualityProfile,
    readonly manifest: HotelManifest,
  ) {
    this.root.name = 'Hotel';
    this.doorRoot.name = 'Doors';
    this.root.add(this.doorRoot);
    this.collision = new CollisionWorld(manifest.colliders, manifest.walkable);
    this.doors = new DoorSystem(manifest.doors, this.collision);
    this.elevators = new ElevatorSystem(manifest.elevators, this.doors);
    for (const [id, def] of Object.entries(manifest.zones)) {
      const pb = def.probe.box;
      const root = new THREE.Group();
      root.name = `zone:${id}`;
      root.visible = false;
      this.root.add(root);
      this.zones.set(id, {
        id,
        def,
        root,
        envMap: null,
        probe: {
          min: new THREE.Vector3(...(pb.min as [number, number, number])),
          max: new THREE.Vector3(...(pb.max as [number, number, number])),
          position: new THREE.Vector3(...def.probe.position),
        },
        loaded: false,
        loading: null,
      });
    }
  }

  static async load(assets: Assets, renderer: THREE.WebGLRenderer, profile: QualityProfile): Promise<Hotel> {
    assets.label = 'Hotel Aurelian';
    const manifest = await assets.loadJSON<HotelManifest>(LEVEL_DIR + 'manifest.json');
    const hotel = new Hotel(assets, renderer, profile, manifest);
    const navP = assets
      .loadJSON<NavBake>(LEVEL_DIR + 'nav.json')
      .then((b) => (hotel.nav = new NavGrid(b, manifest as unknown as NavSource)))
      .catch((e) => console.warn('nav grid unavailable', e));
    const bgP = manifest.background ? assets.loadTexture(LEVEL_DIR + manifest.background.file) : Promise.resolve(null);
    await Promise.all(BLOCKING.filter((z) => hotel.zones.has(z)).map((z) => hotel.loadZone(z)));
    const bg = await bgP;
    await navP;
    if (bg) {
      bg.mapping = THREE.EquirectangularReflectionMapping;
      bg.colorSpace = THREE.SRGBColorSpace;
      hotel.background = bg;
    }
    return hotel;
  }

  /** Load the remaining zones one after another (background streaming). */
  async streamRest(): Promise<void> {
    const order = [...STREAM_ORDER, ...this.zones.keys()];
    for (const id of order) {
      const z = this.zones.get(id);
      if (!z || z.loaded) continue;
      try {
        await this.loadZone(id);
      } catch (e) {
        console.warn(`zone ${id} failed to load`, e);
      }
    }
  }

  get allLoaded(): boolean {
    for (const z of this.zones.values()) if (!z.loaded) return false;
    return true;
  }

  loadZone(id: string): Promise<void> {
    const z = this.zones.get(id);
    if (!z) return Promise.resolve();
    if (!z.loading) z.loading = this.doLoadZone(z);
    return z.loading;
  }

  private async doLoadZone(z: ZoneRuntime): Promise<void> {
    const m = this.manifest;
    const lmEntries = Object.entries(m.lightmaps).filter(([, v]) => v.zone === z.id);
    const [gltf, probeTex, ...lightmaps] = await Promise.all([
      this.assets.loadGLTF(LEVEL_DIR + z.def.file),
      this.assets.loadHDR(LEVEL_DIR + z.def.probe.file),
      ...lmEntries.map(([, v]) => this.assets.loadTexture(LEVEL_DIR + v.file, true)),
    ]);
    probeTex.mapping = THREE.EquirectangularReflectionMapping;
    const pmrem = new THREE.PMREMGenerator(this.renderer);
    const envRT = pmrem.fromEquirectangular(probeTex);
    pmrem.dispose();
    probeTex.dispose();
    z.envMap = envRT.texture;

    const gain = z.def.gain ?? 1;
    const lmByAtlas = new Map<string, { tex: THREE.Texture; intensity: number }>();
    lmEntries.forEach(([atlas, meta], i) => {
      const t = lightmaps[i];
      t.channel = 1;
      t.flipY = false;
      t.generateMipmaps = false;
      t.minFilter = THREE.LinearFilter;
      t.magFilter = THREE.LinearFilter;
      t.needsUpdate = true;
      lmByAtlas.set(atlas, { tex: t, intensity: meta.scale * Math.PI * gain });
    });

    const scene = gltf.scene;
    const glass = this.glassFor(z);
    const bmin = z.probe.min.clone().addScalar(-0.5);
    const bmax = z.probe.max.clone().addScalar(0.5);
    const dynamic: THREE.Object3D[] = [];
    scene.traverse((o) => {
      const info = m.objects[o.name];
      if (info?.dynamic) dynamic.push(o);
      this.nodes.set(o.name, o);
      const mesh = o as THREE.Mesh;
      if (!mesh.isMesh) return;
      this.stats.meshes++;
      const geo = mesh.geometry as THREE.BufferGeometry;
      this.stats.triangles += (geo.index ? geo.index.count : geo.attributes.position.count) / 3;
      const atlas = findAtlas(mesh, m.objects);
      const src = mesh.material as THREE.MeshStandardMaterial;
      mesh.castShadow = false;
      mesh.receiveShadow = false;
      if (/glass/i.test(src.name)) {
        mesh.material = glass;
        mesh.renderOrder = 2;
        return;
      }
      this.tmpBox.setFromObject(mesh);
      const inside =
        this.tmpBox.min.x >= bmin.x && this.tmpBox.max.x <= bmax.x &&
        this.tmpBox.min.z >= bmin.z && this.tmpBox.max.z <= bmax.z &&
        this.tmpBox.min.y >= bmin.y && this.tmpBox.max.y <= bmax.y;
      const lm = atlas ? lmByAtlas.get(atlas) : undefined;
      const hasUv1 = !!geo.attributes.uv1;
      const k = `${z.id}|${src.name}|${src.uuid}|${lm && hasUv1 ? atlas : '-'}|${inside ? 1 : 0}`;
      let mat = this.matCache.get(k) as THREE.MeshStandardMaterial | undefined;
      if (!mat) {
        mat = src.clone();
        mat.envMap = z.envMap;
        mat.envMapIntensity = gain;
        for (const t of [mat.map, mat.normalMap, mat.roughnessMap, mat.metalnessMap, mat.emissiveMap]) {
          if (t) t.anisotropy = this.profile.anisotropy;
        }
        if (lm && hasUv1) {
          mat.lightMap = lm.tex;
          mat.lightMapIntensity = lm.intensity;
          mat.aoMap = null; // the lightmap already contains occlusion
        }
        if (mat.transparent && mat.alphaTest === 0 && mat.map) {
          mat.alphaTest = 0.5; // foliage cut-outs
          mat.transparent = false;
        }
        patchStaticMaterial(mat, {
          lightmapped: !!(lm && hasUv1),
          boxProjection: inside ? z.probe : null,
          specRef: 0.55,
        });
        this.matCache.set(k, mat);
        this.stats.materials = this.matCache.size;
      }
      mesh.material = mat;
    });
    // static meshes never move
    scene.traverse((o) => {
      o.matrixAutoUpdate = false;
      o.updateMatrix();
    });
    scene.updateMatrixWorld(true);
    z.root.add(scene);
    // door leaves are re-parented so they can show when either neighbouring zone is visible
    for (const o of dynamic) {
      if (o.name.startsWith('Door__')) {
        this.doorRoot.attach(o);
        o.matrixAutoUpdate = true;
      }
    }
    z.loaded = true;
    this.doors.loadedZones.add(z.id);
    const lookup = (n: string) => this.nodes.get(n);
    this.doors.bind(lookup);
    this.elevators.bind(lookup);
    this.onZoneLoaded(z.id);
  }

  private glassMats = new Map<string, THREE.MeshStandardMaterial>();

  private glassFor(z: ZoneRuntime): THREE.MeshStandardMaterial {
    let g = this.glassMats.get(z.id);
    if (!g) {
      g = new THREE.MeshStandardMaterial({
        color: 0xdfe8ea,
        roughness: 0.04,
        metalness: 0.0,
        transparent: true,
        opacity: 0.16,
        depthWrite: false,
        side: THREE.DoubleSide,
        envMap: z.envMap,
        envMapIntensity: 1.2 * (z.def.gain ?? 1),
      });
      g.name = 'Glass';
      patchStaticMaterial(g, { lightmapped: false, boxProjection: z.probe });
      this.glassMats.set(z.id, g);
    }
    return g;
  }

  /** Zone containing a point (null inside walls). */
  zoneAt(p: THREE.Vector3, prev: string | null = null): string | null {
    return zoneAt(this.manifest.zones, p.x, p.y, p.z, prev);
  }

  envFor(zone: string | null): THREE.Texture | null {
    return (zone && this.zones.get(zone)?.envMap) || this.zones.get('lobby')?.envMap || null;
  }

  /** Exposure grade of a zone (characters' IBL follows it so they sit in the room's light). */
  gainOf(zone: string | null): number {
    return (zone && this.manifest.zones[zone]?.gain) || 1;
  }

  label(zone: string | null): string {
    return (zone && this.manifest.zones[zone]?.label) || '';
  }

  ceilingAt(p: THREE.Vector3): number {
    return ceilingAt(this.manifest.ceilings, p.x, p.y, p.z, 7.0);
  }

  /** Portal culling. playerZone is always kept visible (the camera can sit inside a wall gap). */
  updateVisibility(camera: THREE.Camera, playerZone: string | null): Set<string> {
    const camPos = camera.getWorldPosition(new THREE.Vector3());
    this.camZone = this.zoneAt(camPos, this.camZone) ?? playerZone;
    this.projView.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
    this.frustum.setFromProjectionMatrix(this.projView);
    const start = [...new Set([this.camZone, playerZone].filter((z): z is string => !!z))];
    const box = this.tmpBox;
    const vis = visibleZones(
      start,
      this.manifest.portals,
      (d) => this.doors.isOpen(d),
      (p) => {
        box.min.set(p.min[0], p.min[1], p.min[2]);
        box.max.set(p.max[0], p.max[1], p.max[2]);
        return this.frustum.intersectsBox(box) || box.distanceToPoint(camPos) < 0.6;
      },
      3,
    );
    this.visible = vis;
    for (const z of this.zones.values()) z.root.visible = z.loaded && vis.has(z.id);
    for (const d of this.doors.doors.values()) {
      const show = d.def.zones.some((zz) => vis.has(zz));
      for (const l of d.leaves) if (l.obj) l.obj.visible = show;
    }
    return vis;
  }

  get cameraZone(): string | null {
    return this.camZone;
  }

  sampleLight(x: number, y: number, z: number, out: THREE.Color): THREE.Color {
    const grid = this.manifest.lightGrid;
    if (!grid) return out.setRGB(1, 1, 1);
    let lvl = grid.levels[0];
    for (const l of grid.levels) if (l.y <= y + 0.5 && l.y >= lvl.y) lvl = l;
    const fx = (x - grid.origin[0]) / grid.cell;
    const fz = (z - grid.origin[1]) / grid.cell;
    const ix = Math.max(0, Math.min(grid.nx - 2, Math.floor(fx)));
    const iz = Math.max(0, Math.min(grid.nz - 2, Math.floor(fz)));
    const tx = Math.max(0, Math.min(1, fx - ix));
    const tz = Math.max(0, Math.min(1, fz - iz));
    const d = lvl.data;
    const at = (i: number, j: number, c: number) => d[(j * grid.nx + i) * 3 + c];
    const r = [0, 1, 2].map((c) =>
      (at(ix, iz, c) * (1 - tx) + at(ix + 1, iz, c) * tx) * (1 - tz) +
      (at(ix, iz + 1, c) * (1 - tx) + at(ix + 1, iz + 1, c) * tx) * tz,
    );
    return out.setRGB(r[0], r[1], r[2]);
  }
}

function findAtlas(o: THREE.Object3D, objects: HotelManifest['objects']): string | null {
  let cur: THREE.Object3D | null = o;
  while (cur) {
    const info = objects[cur.name];
    if (info) return info.atlas;
    cur = cur.parent;
  }
  return null;
}
