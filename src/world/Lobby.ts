import * as THREE from 'three';
import type { Assets } from '../core/Assets';
import type { QualityProfile } from '../core/Settings';
import { patchStaticMaterial, type ProbeBox } from '../render/StaticMaterial';
import { CollisionWorld, type AABB, type Walkable } from './Collision';

export interface NpcSpawn {
  id: string;
  model: string;
  anim: string;
  position: [number, number, number];
  rotY: number;
}

export interface LevelManifest {
  version: number;
  lightmaps: Record<string, { file: string; scale: number }>;
  objects: Record<string, string | null>;
  colliders: AABB[];
  walkable: Walkable[];
  probe: { file: string; position: [number, number, number]; box: { min: number[]; max: number[] } };
  background?: { file: string; intensity: number };
  lightGrid?: LightGrid;
  spawn: { position: [number, number, number]; rotY: number };
  npcs: NpcSpawn[];
  bounds: { min: number[]; max: number[] };
}

/** Irradiance sampled from the bake on a horizontal grid; used to light dynamic characters. */
export interface LightGrid {
  origin: [number, number];
  cell: number;
  nx: number;
  nz: number;
  levels: { y: number; data: number[] }[];
}

export interface LoadedLevel {
  root: THREE.Group;
  manifest: LevelManifest;
  collision: CollisionWorld;
  envMap: THREE.Texture;
  probe: ProbeBox;
  stats: { meshes: number; triangles: number; materials: number };
  sampleLight(x: number, y: number, z: number, out: THREE.Color): THREE.Color;
}

const LEVEL_DIR = 'assets/lobby/';

export async function loadLobby(
  assets: Assets,
  renderer: THREE.WebGLRenderer,
  profile: QualityProfile,
): Promise<LoadedLevel> {
  assets.label = 'Hotel lobby';
  const manifest = await assets.loadJSON<LevelManifest>(LEVEL_DIR + 'manifest.json');

  const lmFiles = Object.entries(manifest.lightmaps);
  const [gltf, probeTex, bgTex, ...lightmaps] = await Promise.all([
    assets.loadGLTF(LEVEL_DIR + 'lobby.glb'),
    assets.loadHDR(LEVEL_DIR + manifest.probe.file),
    manifest.background ? assets.loadTexture(LEVEL_DIR + manifest.background.file) : Promise.resolve(null),
    ...lmFiles.map(([, v]) => assets.loadTexture(LEVEL_DIR + v.file, true)),
  ]);

  // --- environment probe (interior radiance, rendered in Cycles at the lobby centre) -----------
  probeTex.mapping = THREE.EquirectangularReflectionMapping;
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envRT = pmrem.fromEquirectangular(probeTex);
  pmrem.dispose();
  probeTex.dispose();
  const envMap = envRT.texture;

  const pb = manifest.probe;
  const probe: ProbeBox = {
    min: new THREE.Vector3(...(pb.box.min as [number, number, number])),
    max: new THREE.Vector3(...(pb.box.max as [number, number, number])),
    position: new THREE.Vector3(...pb.position),
  };

  const lmByAtlas = new Map<string, { tex: THREE.Texture; intensity: number }>();
  lmFiles.forEach(([atlas, meta], i) => {
    const t = lightmaps[i];
    t.channel = 1;
    t.flipY = false;
    t.generateMipmaps = false;
    t.minFilter = THREE.LinearFilter;
    t.magFilter = THREE.LinearFilter;
    t.needsUpdate = true;
    lmByAtlas.set(atlas, { tex: t, intensity: meta.scale * Math.PI });
  });

  const root = gltf.scene;
  root.name = 'Lobby';
  const matCache = new Map<string, THREE.Material>();
  const glass = new THREE.MeshStandardMaterial({
    color: 0xdfe8ea,
    roughness: 0.04,
    metalness: 0.0,
    transparent: true,
    opacity: 0.16,
    depthWrite: false,
    side: THREE.DoubleSide,
    envMap,
    envMapIntensity: 1.2,
  });
  glass.name = 'Glass';
  patchStaticMaterial(glass, { lightmapped: false, boxProjection: probe });

  let triangles = 0;
  let meshes = 0;
  const bmin = probe.min.clone().addScalar(-0.5);
  const bmax = probe.max.clone().addScalar(0.5);
  const tmpBox = new THREE.Box3();

  root.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    meshes++;
    const geo = mesh.geometry as THREE.BufferGeometry;
    triangles += (geo.index ? geo.index.count : geo.attributes.position.count) / 3;
    const atlas = findAtlas(mesh, manifest.objects);
    const src = mesh.material as THREE.MeshStandardMaterial;
    mesh.castShadow = false;
    mesh.receiveShadow = false;
    mesh.matrixAutoUpdate = false;
    mesh.updateMatrix();

    if (/glass/i.test(src.name)) {
      mesh.material = glass;
      mesh.renderOrder = 2;
      return;
    }
    tmpBox.setFromObject(mesh);
    const inside = tmpBox.min.x >= bmin.x && tmpBox.max.x <= bmax.x && tmpBox.min.z >= bmin.z && tmpBox.max.z <= bmax.z;
    const lm = atlas ? lmByAtlas.get(atlas) : undefined;
    const hasUv1 = !!geo.attributes.uv1;
    const k = `${src.uuid}|${lm && hasUv1 ? atlas : '-'}|${inside ? 1 : 0}`;
    let mat = matCache.get(k) as THREE.MeshStandardMaterial | undefined;
    if (!mat) {
      mat = src.clone();
      mat.envMap = envMap;
      mat.envMapIntensity = 1.0;
      for (const t of [mat.map, mat.normalMap, mat.roughnessMap, mat.metalnessMap, mat.aoMap, mat.emissiveMap]) {
        if (t) t.anisotropy = profile.anisotropy;
      }
      if (lm && hasUv1) {
        mat.lightMap = lm.tex;
        mat.lightMapIntensity = lm.intensity;
        // Poly Haven props ship an AO texture; the lightmap already contains occlusion.
        mat.aoMap = null;
      }
      if (mat.emissiveMap || mat.emissiveIntensity > 1) {
        // Emissive surfaces (backlit onyx, LED coves, downlights) feed the bloom pass.
        mat.toneMapped = true;
      }
      if (mat.transparent && mat.alphaTest === 0 && mat.map) {
        // foliage cut-outs: alpha test is cheaper and sorts correctly
        mat.alphaTest = 0.5;
        mat.transparent = false;
      }
      patchStaticMaterial(mat, {
        lightmapped: !!(lm && hasUv1),
        boxProjection: inside ? probe : null,
        specRef: 0.55,
      });
      matCache.set(k, mat);
    }
    mesh.material = mat;
  });

  // Exterior backdrop seen through the facade glazing (dusk city, CC0 HDRI)
  if (bgTex) {
    bgTex.mapping = THREE.EquirectangularReflectionMapping;
    bgTex.colorSpace = THREE.SRGBColorSpace;
  }

  const collision = new CollisionWorld(manifest.colliders, manifest.walkable);

  const grid = manifest.lightGrid;
  const sampleLight = (x: number, y: number, z: number, out: THREE.Color): THREE.Color => {
    if (!grid) return out.setRGB(1, 1, 1);
    // pick the grid level closest below the character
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
  };

  return {
    root,
    manifest,
    collision,
    envMap,
    probe,
    stats: { meshes, triangles, materials: matCache.size },
    sampleLight,
    ...(bgTex ? { background: bgTex } : {}),
  } as LoadedLevel & { background?: THREE.Texture };
}

function findAtlas(o: THREE.Object3D, objects: Record<string, string | null>): string | null {
  let cur: THREE.Object3D | null = o;
  while (cur) {
    if (cur.name in objects) return objects[cur.name];
    cur = cur.parent;
  }
  return null;
}
