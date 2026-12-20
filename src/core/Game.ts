import * as THREE from 'three';
import { Assets } from './Assets';
import { InputState } from './Input';
import { isTouchDevice, loadSettings, resolveProfile, saveSettings, type QualityProfile, type Settings } from './Settings';
import { Renderer } from '../render/Renderer';
import { PerfMonitor } from '../render/PerfMonitor';
import { Hotel, type NpcSpawn } from '../world/Hotel';
import { CharacterFactory, CHARACTER_DEFS } from '../characters/CharacterFactory';
import { Character } from '../characters/Character';
import { Player } from '../characters/Player';
import { ThirdPersonCamera } from '../camera/ThirdPersonCamera';
import { TouchControls } from '../ui/TouchControls';
import { UI } from '../ui/UI';
import { AmbientNpc, type Behavior } from '../world/Ambient';
import { Npc } from '../ai/Npc';
import { lodTotals } from '../characters/MeshLod';
import { buildPopulation } from '../ai/Population';
import { GameClock, Reservations, type Plan, type Spot } from '../ai/Schedule';
import type { CrowdBody } from '../ai/Crowd';
import type { Opener } from '../world/Doors';
import { AudioSystem } from '../audio/AudioSystem';

type State = 'loading' | 'title' | 'play' | 'pause';

interface Actor {
  character: Character;
  id: string;
  blob: THREE.Mesh;
  /** zone the actor stands in (null for the player: always rendered) */
  zone: string | null;
  /** ambient behaviour (NPCs only) */
  npc?: AmbientNpc | Npc;
}

/** How close the player must be to a locked door for the "Locked" prompt. */
const LOCKED_PROMPT_RADIUS = 1.4;

/** Character model forward axis correction (Rocketbox exports face +Z after the Blender rebuild). */
const MODEL_YAW = 0;
/** Level manifest yaws are authored with "forward = -Z"; characters face +Z at yaw 0. */
const MANIFEST_YAW = Math.PI;
/** Input stand-in while the player is frozen (elevator ride). */
const NO_INPUT = { move: { x: 0, y: 0 }, run: false } as unknown as InputState;

/**
 * Top-level game object: owns renderer, level, characters, camera, input and UI, and runs the
 * frame loop. Kept deliberately thin; systems live in their own modules.
 */
export class Game {
  private settings: Settings;
  private profile: QualityProfile;
  private renderer: Renderer;
  private scene = new THREE.Scene();
  private assets = new Assets();
  private input: InputState;
  private ui: UI;
  private touch: TouchControls | null = null;
  private hotel!: Hotel;
  private factory!: CharacterFactory;
  private playerZone: string | null = 'lobby';
  private travelling = false;
  /** debug still cameras hide the player model */
  private hidePlayer = false;
  private prompt: { kind: 'elevator' | 'locked'; label: string } | null = null;
  private catcher?: THREE.Mesh;
  private spawned = new Set<string>();
  private cam!: ThirdPersonCamera;
  private player!: Player;
  private actors: Actor[] = [];
  private perf!: PerfMonitor;
  private state: State = 'loading';
  private clock = new THREE.Clock();
  private keyLight?: THREE.DirectionalLight;
  private titleT = 0;
  private statsTimer = 0;
  private lightTmp = new THREE.Color();
  private params = new URLSearchParams(location.search);
  private frameCount = 0;
  private npcs: (AmbientNpc | Npc)[] = [];
  /** Milestone 3 NPC AI: schedules, reservations, crowd bodies (player first) */
  private pop: { spots: Spot[]; plans: Map<string, Plan> } | null = null;
  private reservations = new Reservations();
  readonly gameClock = new GameClock();
  private bodies: CrowdBody[] = [{ x: 0, z: 0, vx: 0, vz: 0, r: 0.3, y: 0 }];
  private playerPrev = new THREE.Vector3();
  private openers: Opener[] = [];
  private openerPool: Opener[] = [];
  private hiddenTick = 0;
  private audio = new AudioSystem();

  constructor(canvas: HTMLCanvasElement, uiRoot: HTMLElement) {
    this.settings = loadSettings();
    const q = this.params.get('quality');
    if (q === 'high' || q === 'mobile') this.settings.quality = q;
    if (this.params.has('stats')) this.settings.showStats = true;
    this.profile = resolveProfile(this.settings.quality);
    this.renderer = new Renderer(canvas);
    this.input = new InputState(canvas);
    this.input.sensitivity = this.settings.lookSensitivity;
    this.input.invertY = this.settings.invertY;
    this.input.enabled = false;
    this.ui = new UI(uiRoot, this.settings);
    if (isTouchDevice() || this.params.has('touch')) {
      this.touch = new TouchControls(uiRoot, this.input);
      this.touch.show(false);
      this.touch.onPause = () => this.setPaused(true);
      this.touch.onInventory = () => this.ui.showInventory(!this.ui.inventoryOpen);
      this.touch.onAction = () => this.ui.toast('No action available yet');
      this.touch.setInteractVisible(false);
      document.body.classList.add('touch');
    }
    this.ui.onStart = () => this.startPlay();
    this.ui.onResume = () => this.setPaused(false);
    this.ui.onQuitToTitle = () => this.toTitle();
    this.ui.onSettings = (s) => this.applySettings(s);
    this.installGuards();
  }

  async init(): Promise<void> {
    this.ui.showLoading(true);
    this.assets.onProgress = (l, t, label) => this.ui.setProgress(t > 0 ? l / t : 0, `Loading ${label}…`);
    const factory = (this.factory = new CharacterFactory(this.assets));
    try {
      const levelP = Hotel.load(this.assets, this.renderer.gl, this.profile);
      this.assets.label = 'hotel and guests';
      const playerP = factory.create('agent');
      this.hotel = await levelP;
      const { object, clips } = await playerP;
      this.scene.add(this.hotel.root);
      this.scene.environment = this.hotel.envFor('lobby');
      const bg = this.hotel.background;
      this.scene.background = bg ?? new THREE.Color(0x1a1612);
      // dusk exterior, kept a little under the bake's world strength so the warm interior leads
      if (bg) this.scene.backgroundIntensity = (this.hotel.manifest.background?.intensity ?? 1) * 0.7;

      this.cam = new ThirdPersonCamera(innerWidth / innerHeight, this.hotel.collision);
      const character = new Character(object, clips, MODEL_YAW);
      this.scene.add(character.root);
      this.player = new Player(character, this.hotel.collision);
      this.player.ceilingAt = (p) => this.hotel.ceilingAt(p);
      this.player.holdStep = (px, pz, p, r, dt) => this.hotel.doors.keepClear(px, pz, p, r, dt);
      this.player.onEvent = (e, k) => this.audio.playerEvent(e, k, this.surfaceAt(this.player.position));
      this.hotel.doors.onEvent = (d, e) => this.audio.doorEvent(e, d.def.center, !!d.def.glass);
      this.actors.push({ character, id: 'agent', blob: this.makeBlob(character.root), zone: null });
      const sp = this.hotel.manifest.spawn;
      this.player.teleport(new THREE.Vector3(...sp.position), sp.rotY + MANIFEST_YAW);
      this.cam.yaw = sp.rotY;
      this.cam.snapTo(this.player.position);

      // ambient NPCs of the zones loaded so far (static idle performances, no AI in this milestone)
      await Promise.all([...this.hotel.zones.values()].filter((z) => z.loaded).map((z) => this.spawnNpcs(z.id)));
      this.hotel.elevators.onTravel = (dy, done) => void this.elevatorRide(dy, done);
      this.hotel.elevators.onChime = (at) => this.audio.chime(at);

      this.setupLights();
      this.renderer.configure(this.profile, this.scene, this.cam.camera, this.settings.exposure);
      this.perf = new PerfMonitor(
        this.renderer.gl,
        () => this.renderer.pixelRatio,
        (r) => this.renderer.setPixelRatio(r),
        this.profile.minPixelRatio,
        Math.min(this.profile.maxPixelRatio, devicePixelRatio || 1),
        this.settings.adaptiveResolution,
      );
      this.onResize();
      // compile shaders up front so the first seconds of play do not stutter
      this.ui.setProgress(1, 'Preparing shaders…');
      await this.renderer.gl.compileAsync(this.scene, this.cam.camera);
    } catch (err) {
      console.error(err);
      this.ui.showError(err instanceof Error ? err.message : String(err));
      return;
    }
    this.ui.showLoading(false);
    if (this.params.has('autostart')) this.startPlay();
    else this.toTitle();
    this.clock.start();
    this.renderer.gl.setAnimationLoop(() => this.frame());
    (window as unknown as { __game: unknown }).__game = this.debugApi();
    // the rest of the hotel streams in behind play; each zone brings its NPCs and warms its shaders
    this.hotel.onZoneLoaded = (id) => void this.onZoneStreamed(id);
    void this.hotel.streamRest();
  }

  private async onZoneStreamed(id: string): Promise<void> {
    await this.spawnNpcs(id);
    const z = this.hotel.zones.get(id);
    if (!z) return;
    // compile the zone's programs now (hidden zones are skipped by compile's traversal)
    const was = z.root.visible;
    z.root.visible = true;
    const p = this.renderer.gl.compileAsync(z.root, this.cam.camera, this.scene);
    z.root.visible = was;
    await p.catch(() => undefined);
  }

  private async spawnNpcs(zone: string): Promise<void> {
    const list = this.hotel.manifest.npcs.filter((n) => n.zone === zone && CHARACTER_DEFS[n.model] && !this.spawned.has(n.id));
    list.forEach((n) => this.spawned.add(n.id));
    const res = await Promise.allSettled(list.map((n) => this.spawnNpc(n)));
    res.forEach((r) => r.status === 'rejected' && console.warn('NPC failed to load', r.reason));
  }

  private async spawnNpc(n: NpcSpawn): Promise<void> {
    const { object: o, clips: c } = await this.factory.create(n.model);
    const ch = new Character(o, c, MODEL_YAW);
    ch.root.position.set(...n.position);
    ch.root.rotation.y = n.rotY + MANIFEST_YAW;
    const behavior: Behavior = n.behavior ?? { type: 'idle' };
    const nav = this.hotel.nav;
    if (nav && !this.params.has('ambient')) {
      this.pop ??= buildPopulation(this.hotel.manifest.npcs, this.hotel.manifest.seats ?? []);
      const plan = this.pop.plans.get(n.id);
      if (plan) {
        const doors = this.hotel.manifest.doors;
        const walk = behavior.type === 'route' && behavior.walk ? behavior.walk : 'walk';
        const agent = new Npc(n.id, ch, plan, n.zone, {
          collision: this.hotel.collision,
          doors: this.hotel.doors,
          nav,
          doorId: (i) => doors[i]?.id ?? '-',
          yawOffset: MANIFEST_YAW,
          zoneAt: (p, prev) => this.hotel.zoneAt(p, prev),
          bodies: this.bodies,
          spots: this.pop.spots,
          reservations: this.reservations,
          clock: this.gameClock,
          usable: (s) => !!this.hotel.zones.get(s.zone)?.loaded,
        }, walk);
        this.npcs.push(agent);
        this.scene.add(ch.root);
        this.actors.push({ character: ch, id: n.id, blob: this.makeBlob(ch.root), zone: n.zone, npc: agent });
        return;
      }
    }
    const npc = new AmbientNpc(n.id, ch, behavior, c.has(n.anim) ? n.anim : 'idle', n.zone, {
      collision: this.hotel.collision,
      doors: this.hotel.doors,
      yawOffset: MANIFEST_YAW,
      zoneAt: (p, prev) => this.hotel.zoneAt(p, prev),
    });
    this.npcs.push(npc);
    this.scene.add(ch.root);
    this.actors.push({ character: ch, id: n.id, blob: this.makeBlob(ch.root), zone: n.zone, npc });
  }

  /** Elevator ride: fade out, move the player (and camera) by dy with the car, fade back in. */
  private async elevatorRide(dy: number, done: () => void): Promise<void> {
    this.travelling = true;
    await this.ui.fade(true, 350);
    const p = this.player.position.clone();
    p.y += dy;
    this.player.teleport(p, this.player.yaw);
    this.cam.snapTo(this.player.position);
    done();
    await new Promise((r) => window.setTimeout(r, 450));
    await this.ui.fade(false, 400);
    this.travelling = false;
  }

  /** Elevator call/ride, or a locked door: what E / the interact button would do here. */
  private updatePrompt(): void {
    const p = this.player.position;
    let next: typeof this.prompt = null;
    if (!this.travelling) {
      const ep = this.hotel.elevators.prompt(p);
      if (ep) next = { kind: 'elevator', label: ep.label };
      else {
        const d = this.hotel.doors.nearest(p, (dd) => !!dd.def.locked);
        if (d && Math.hypot(p.x - d.def.center[0], p.z - d.def.center[2]) < LOCKED_PROMPT_RADIUS) {
          next = { kind: 'locked', label: d.def.label || 'Locked door' };
        }
      }
    }
    const changed = next?.label !== this.prompt?.label || next?.kind !== this.prompt?.kind;
    this.prompt = next;
    if (!changed) return;
    if (this.touch) this.touch.setInteractVisible(!!next, next ? (next.kind === 'locked' ? 'Locked' : next.label) : 'Interact');
    else this.ui.setHint(next ? (next.kind === 'locked' ? `${next.label} · locked` : `E · ${next.label}`) : '');
  }

  private interact(): void {
    if (!this.prompt || this.travelling) return;
    if (this.prompt.kind === 'elevator') this.hotel.elevators.interact(this.player.position);
    else this.ui.toast(`${this.prompt.label} — it's locked.`);
  }

  // ------------------------------------------------------------------------------------------
  private setupLights(): void {
    // Characters are lit by the interior probe (IBL) plus one soft key light that approximates the
    // grand chandelier. Static architecture ignores punctual lights (it is fully baked).
    const key = new THREE.DirectionalLight(0xffe2c0, 1.6);
    key.position.set(1.5, 9, 2.5);
    key.castShadow = this.profile.shadows;
    if (this.profile.shadows) {
      key.shadow.mapSize.set(this.profile.shadowMapSize, this.profile.shadowMapSize);
      const c = key.shadow.camera;
      c.left = c.bottom = -4;
      c.right = c.top = 4;
      c.near = 1;
      c.far = 20;
      key.shadow.bias = -0.0004;
      key.shadow.normalBias = 0.02;
      key.shadow.radius = 4;
      // receivers: invisible catchers over the floors (static materials are unlit, so the
      // dynamic shadow is composited by a ShadowMaterial instead)
      const catcherMat = new THREE.ShadowMaterial({ opacity: 0.32, depthWrite: false });
      const mk = (w: number, d: number, x: number, y: number, z: number) => {
        const m = new THREE.Mesh(new THREE.PlaneGeometry(w, d), catcherMat);
        m.rotation.x = -Math.PI / 2;
        m.position.set(x, y + 0.004, z);
        m.receiveShadow = true;
        m.renderOrder = 1;
        this.scene.add(m);
        return m;
      };
      // one catcher that follows the player (covers the shadow frustum)
      this.catcher = mk(9, 9, 0, 0, 0);
    }
    this.scene.add(key, key.target);
    this.keyLight = key;
    const fill = new THREE.HemisphereLight(0xfff0dc, 0x3a2a1c, 0.25);
    this.scene.add(fill);
  }

  private blobTex?: THREE.Texture;

  /** Soft contact shadow under every character (always on; very cheap). */
  private makeBlob(parent: THREE.Object3D): THREE.Mesh {
    if (!this.blobTex) {
      const c = document.createElement('canvas');
      c.width = c.height = 128;
      const g = c.getContext('2d')!;
      const grd = g.createRadialGradient(64, 64, 4, 64, 64, 62);
      grd.addColorStop(0, 'rgba(0,0,0,0.55)');
      grd.addColorStop(0.45, 'rgba(0,0,0,0.3)');
      grd.addColorStop(1, 'rgba(0,0,0,0)');
      g.fillStyle = grd;
      g.fillRect(0, 0, 128, 128);
      this.blobTex = new THREE.CanvasTexture(c);
    }
    const m = new THREE.Mesh(
      new THREE.PlaneGeometry(1.1, 1.1),
      new THREE.MeshBasicMaterial({ map: this.blobTex, transparent: true, depthWrite: false, toneMapped: false }),
    );
    m.rotation.x = -Math.PI / 2;
    m.position.y = 0.012;
    m.renderOrder = 1;
    parent.add(m);
    return m;
  }

  // ------------------------------------------------------------------------------------------
  private startPlay(): void {
    // browsers only allow audio after a user gesture; "Free Roam" is one
    this.audio.unlock();
    this.ui.showTitle(false);
    this.ui.showPause(false);
    this.ui.showHUD(true);
    this.touch?.show(true);
    this.input.enabled = true;
    this.state = 'play';
    this.travelling = false;
    this.hidePlayer = false;
    void this.ui.fade(false, 1);
    const sp = this.hotel.manifest.spawn;
    this.player.teleport(new THREE.Vector3(...sp.position), sp.rotY + MANIFEST_YAW);
    this.cam.yaw = sp.rotY;
    this.cam.pitch = 0.12;
    this.cam.snapTo(this.player.position);
    this.ui.setHint(this.touch ? 'Left thumb to move · right thumb to look' : 'WASD to move · mouse to look · Shift run · Space jump · C crouch');
    window.setTimeout(() => this.ui.setHint(''), 7000);
    this.tryFullscreen();
  }

  private toTitle(): void {
    this.state = 'title';
    this.input.enabled = false;
    this.input.releasePointer();
    this.ui.showPause(false);
    this.ui.showHUD(false);
    this.touch?.show(false);
    this.ui.showTitle(true);
  }

  private setPaused(p: boolean): void {
    if (this.state !== 'play' && this.state !== 'pause') return;
    this.state = p ? 'pause' : 'play';
    this.input.enabled = !p;
    this.audio.setPaused(p);
    this.ui.showPause(p);
    this.touch?.show(!p);
    if (p) this.input.releasePointer();
  }

  private applySettings(s: Settings): void {
    saveSettings(s);
    this.input.sensitivity = s.lookSensitivity;
    this.input.invertY = s.invertY;
    this.renderer.setExposure(s.exposure);
    this.perf.adaptive = s.adaptiveResolution;
    const p = resolveProfile(s.quality);
    if (p.id !== this.profile.id) {
      this.profile = p;
      this.renderer.configure(p, this.scene, this.cam.camera, s.exposure);
      this.perf.minRatio = p.minPixelRatio;
      this.perf.maxRatio = Math.min(p.maxPixelRatio, devicePixelRatio || 1);
      this.onResize();
      this.ui.toast('Quality changed — shadows and texture sizes update on next reload');
    }
    if (!s.adaptiveResolution) this.renderer.setPixelRatio(Math.min(p.startPixelRatio, devicePixelRatio || 1));
  }

  // ------------------------------------------------------------------------------------------
  private frame(): void {
    const dtRaw = this.clock.getDelta();
    const dt = Math.min(dtRaw, 1 / 20);
    this.frameCount++;
    this.perf.update(dtRaw * 1000);

    if (this.input.consumePause()) {
      if (this.state === 'play') this.setPaused(true);
      else if (this.state === 'pause') this.setPaused(false);
    }

    this.input.update();
    if (this.state === 'play') {
      if (this.input.consumeCrouch()) {
        const wasCrouched = this.player.stance === 'crouch';
        if (!this.player.toggleCrouch() && wasCrouched) this.ui.toast('No room to stand up here');
        this.touch?.setCrouched(this.player.stance === 'crouch');
      }
      if (this.input.consumeJump() && !this.travelling) {
        const wasCrouched = this.player.stance === 'crouch';
        this.player.jump();
        if (wasCrouched) this.touch?.setCrouched(this.player.stance === 'crouch');
      }
      if (this.input.consumeInteract()) this.interact();
      const look = this.input.consumeLook();
      if (this.travelling) {
        this.input.touchMove = null;
        this.player.update(dt, NO_INPUT, this.cam.forward(new THREE.Vector3()));
      } else {
        this.player.update(dt, this.input, this.cam.forward(new THREE.Vector3()));
      }
      const crouched = this.player.stance === 'crouch';
      this.cam.setCrouched(crouched);
      this.cam.ceiling = this.ceilingAt(this.player.position);
      this.cam.update(dt, this.player.position, look.x, look.y, crouched);
      // if the camera has to come right up to the character (a tight corner), fade it out
      this.player.character.setOpacity(1 - this.cam.closeness());
      this.ui.setStance(crouched ? 'Crouched' : this.player.running && this.player.speed > 2 ? 'Running' : '');
      this.audio.setListener(this.cam.camera, this.playerZone);
      this.ui.setLocation(this.locationLabel(), 'Hotel Aurelian');
      this.updatePrompt();
    } else if (this.state === 'title') {
      this.titleCamera(dt);
      this.input.consumeLook();
      this.input.consumeCrouch();
      this.input.consumeJump();
    } else {
      this.input.consumeLook();
      this.input.consumeJump();
    }

    if (this.player) {
      const p = this.player.position;
      // world systems keep running while paused so doors do not freeze half-open
      if (this.state !== 'pause') {
        this.updateNpcs(dt, p);
        this.hotel.doors.update(dt, this.collectOpeners(p));
        this.hotel.elevators.update(dt, p);
      }
      this.playerZone = this.hotel.zoneAt(p, this.playerZone) ?? this.playerZone;
      const vis = this.hotel.updateVisibility(this.cam.camera, this.state === 'title' ? null : this.playerZone);
      const envZone = this.hotel.cameraZone ?? this.playerZone;
      this.scene.environment = this.hotel.envFor(envZone);
      this.scene.environmentIntensity = this.hotel.gainOf(envZone);
      if (this.state !== 'pause') {
        const step = this.profile.farAnimStep;
        for (const a of this.actors) {
          if (a.npc) a.zone = a.npc.zone;
          let shown = a.zone === null ? !this.hidePlayer : vis.has(a.zone);
          // the camera passing through somebody: hide them rather than show their insides
          if (shown && a.npc && a.character.root.position.distanceToSquared(this.cam.camera.position) < 0.3) {
            const cp0 = this.cam.camera.position;
            const rp = a.character.root.position;
            if (cp0.y > rp.y - 0.1 && cp0.y < rp.y + 1.9) shown = false;
          }
          // the far end of a long view (lobby -> restaurant) is not worth the skinning cost
          if (shown && a.npc && a.character.root.position.distanceToSquared(p) > this.profile.npcDrawDistance ** 2) shown = false;
          a.character.root.visible = shown;
          if (!shown) continue;
          // animation LOD (M3): full rate up close, every 2nd frame beyond 14 m, every 4th beyond
          // 26 m; mobile profiles start their reduced rate at 12 m (profile.farAnimStep)
          const d2 = a.character.root.position.distanceToSquared(p);
          const k = a.zone === null ? 1 : animStep(d2, step);
          // mesh LOD: simplified triangles beyond 15 m (10 m on mobile profiles)
          if (a.npc) a.character.lod.set(d2 > (step > 1 ? 100 : 225) ? 1 : 0);
          if (k > 1 && (this.frameCount + a.id.length) % k !== 0) continue;
          a.character.update(dt * k);
          const cp = a.character.root.position;
          this.hotel.sampleLight(cp.x, cp.y + 1, cp.z, this.lightTmp);
          a.character.setAmbient(this.lightTmp, 1.0);
        }
      }
    }

    if (this.keyLight && this.player) {
      // keep the shadow frustum centred on the player
      const p = this.player.position;
      this.keyLight.position.set(p.x + 1.5, p.y + 9, p.z + 2.5);
      this.keyLight.target.position.copy(p);
      if (this.catcher) this.catcher.position.set(p.x, p.y + 0.004, p.z);
    }

    this.renderer.render(dt);

    this.statsTimer += dtRaw;
    if (this.statsTimer > 0.5) {
      this.statsTimer = 0;
      this.ui.setStats(this.settings.showStats ? this.perf.report(this.profile.label) : null);
    }
  }

  /** Ambient NPC behaviours. NPCs in zones nobody can see tick at ~4 Hz. */
  private updateNpcs(dt: number, player: THREE.Vector3): void {
    this.hiddenTick += dt;
    const coarse = this.hiddenTick >= 0.25;
    this.gameClock.update(dt);
    // the player as a crowd body (NPCs steer around them)
    const me = this.bodies[0];
    me.vx = dt > 0 ? (player.x - this.playerPrev.x) / dt : 0;
    me.vz = dt > 0 ? (player.z - this.playerPrev.z) / dt : 0;
    if (me.vx * me.vx + me.vz * me.vz > 36) me.vx = me.vz = 0; // teleport
    me.x = player.x;
    me.y = player.y;
    me.z = player.z;
    this.playerPrev.copy(player);
    for (const n of this.npcs) {
      const seen = n.zone !== null && this.hotel.visible.has(n.zone);
      if (seen) n.update(dt, player);
      else if (coarse) n.update(this.hiddenTick, player);
    }
    if (coarse) this.hiddenTick = 0;
  }

  /** The player and every walking NPC can open doors. */
  private collectOpeners(p: THREE.Vector3): Opener[] {
    const list = this.openers;
    list.length = 0;
    const take = (i: number) => (this.openerPool[i] ??= { x: 0, y: 0, z: 0, r: 0.3 });
    const me = take(0);
    // where the player is trying to go (movement input), so a door also opens for someone
    // pushing against it, and a teleport (elevator arrival) never reads as a dash at a door
    const intent = this.player?.intent;
    me.vx = intent ? intent.x : 0;
    me.vz = intent ? intent.z : 0;
    const yaw = this.player?.yaw ?? 0;
    me.fx = Math.sin(yaw);
    me.fz = Math.cos(yaw);
    me.x = p.x;
    me.y = p.y;
    me.z = p.z;
    me.r = 0.3;
    me.only = null;
    list.push(me);
    let k = 1;
    // NPCs on their way through a door open it; everyone walking is kept out of a closing leaf
    for (const n of this.npcs) if (n.walking) list.push(n.opener(take(k++)));
    return list;
  }

  /** Floor material under a point, for footstep sounds. */
  private surfaceAt(p: THREE.Vector3): 'marble' | 'carpet' | 'wood' | 'tile' {
    const z = this.playerZone;
    if (z === 'upper' || z === 'room101' || z === 'room102' || z === 'suite') return 'carpet';
    if (z === 'bar') return 'wood';
    if (z === 'kitchen' || z === 'service' || z === 'housekeeping') return 'tile';
    if (z === 'lobby' && p.y > 2) return 'carpet';
    return 'marble';
  }

  /** Lowest ceiling above the player (manifest regions: mezzanine soffit, coffer, rooms...). */
  private ceilingAt(p: THREE.Vector3): number {
    return this.hotel.ceilingAt(p);
  }

  private locationLabel(): string {
    const z = this.playerZone;
    if (z === 'lobby' && this.player.position.y > 2) return 'Mezzanine';
    return this.hotel.label(z) || 'Hotel Aurelian';
  }

  private titleCamera(dt: number): void {
    // slow cinematic drift through the lobby behind the title menu
    this.titleT += dt;
    const t = this.titleT * 0.035;
    const c = this.cam.camera;
    c.position.set(Math.sin(t) * 6.5 + 1, 2.1 + Math.sin(t * 0.7) * 0.3, 7.6 - Math.cos(t) * 1.2);
    c.lookAt(-1 + Math.sin(t * 0.8) * 2.5, 2.4, -3);
  }

  // ------------------------------------------------------------------------------------------
  private installGuards(): void {
    const resize = () => this.onResize();
    addEventListener('resize', resize);
    visualViewport?.addEventListener('resize', resize);
    addEventListener('orientationchange', () => setTimeout(resize, 250));
    document.addEventListener('visibilitychange', () => {
      if (document.hidden && this.state === 'play') this.setPaused(true);
    });
    // block iOS page gestures (pinch zoom, double-tap zoom, rubber-band scroll)
    for (const ev of ['gesturestart', 'gesturechange', 'gestureend']) {
      document.addEventListener(ev, (e) => e.preventDefault(), { passive: false });
    }
    document.addEventListener(
      'touchmove',
      (e) => {
        if ((e.target as HTMLElement).closest('.settings, .inv-panel')) return;
        e.preventDefault();
      },
      { passive: false },
    );
    document.addEventListener('dblclick', (e) => e.preventDefault());
    document.addEventListener('contextmenu', (e) => e.preventDefault());
  }

  private onResize(): void {
    const w = Math.round(visualViewport?.width ?? innerWidth);
    const h = Math.round(visualViewport?.height ?? innerHeight);
    this.renderer.resize(w, h);
    if (this.cam) {
      this.cam.camera.aspect = w / h;
      // keep a usable horizontal field of view on very wide phone screens
      this.cam.camera.fov = w / h > 1.9 ? 52 : 58;
      this.cam.camera.updateProjectionMatrix();
    }
  }

  private tryFullscreen(): void {
    // Android/desktop only; iOS Safari does not allow element fullscreen for non-video content.
    if (!this.touch || this.params.has('nofs')) return;
    const el = document.documentElement as HTMLElement & { webkitRequestFullscreen?: () => void };
    try {
      if (el.requestFullscreen) el.requestFullscreen({ navigationUI: 'hide' }).catch(() => undefined);
      else el.webkitRequestFullscreen?.();
    } catch {
      /* ignore */
    }
  }

  /** Hooks for automated screenshots/tests (window.__game). */
  private debugApi() {
    return {
      state: () => this.state,
      start: () => this.startPlay(),
      teleport: (x: number, y: number, z: number, yaw: number) => {
        this.player.teleport(new THREE.Vector3(x, y, z), yaw);
        this.cam.yaw = yaw + Math.PI;
        this.cam.snapTo(this.player.position);
      },
      view: (yaw: number, pitch: number) => {
        this.cam.yaw = yaw;
        this.cam.pitch = pitch;
        this.cam.snapTo(this.player.position);
      },
      setMove: (x: number, y: number, run = false) => {
        this.input.touchMove = x || y ? { x, y } : null;
        this.input.touchRun = run;
      },
      crouch: () => (this.input.crouchToggled = true),
      jump: () => (this.input.jumpPressed = true),
      orbit: (yaw: number, pitch: number) => {
        this.cam.yaw = yaw;
        this.cam.pitch = pitch;
      },
      camera: () => ({
        ...this.cam.camera.position,
        boom: this.cam.boom,
        closeness: this.cam.closeness(),
        zone: this.hotel.cameraZone,
      }),
      air: () => ({ air: this.player.air, y: this.player.position.y, stance: this.player.stance }),
      npcs: () =>
        this.npcs.map((n) => ({
          id: n.id,
          x: +n.position.x.toFixed(2),
          y: +n.position.y.toFixed(2),
          z: +n.position.z.toFixed(2),
          zone: n.zone,
          walking: n.walking,
          anim: n.character.currentName,
          ...(n instanceof Npc
            ? { phase: n.phase, spot: n.activity.spot.id, arrivals: n.arrivals, stuck: n.stuckCount, state: n.anim.state, seated: n.seated }
            : {}),
        })),
      clock: () => this.gameClock.label(),
      lod: () => ({ ...lodTotals, far: this.actors.filter((a) => a.npc && a.character.lod.level === 1).length }),
      /** fast-forward NPC AI (tests): n steps of dt */
      simulate: (seconds: number, dt = 1 / 30) => {
        for (let t = 0; t < seconds; t += dt) {
          this.updateNpcs(dt, this.player.position);
          this.hotel.doors.update(dt, this.collectOpeners(this.player.position));
        }
      },
      audio: () => this.audio.debug(),
      /** World height of the player's soles (feet and toe bones) vs the ground they stand on. */
      feet: () => {
        const v = new THREE.Vector3();
        const ys: number[] = [];
        this.player.character.root.updateMatrixWorld(true);
        this.player.character.root.traverse((o) => {
          if ((o as THREE.Bone).isBone && /(Foot|Toe0)$/.test(o.name)) ys.push(o.getWorldPosition(v).y);
        });
        return { min: Math.min(...ys), ground: this.player.position.y, anim: this.player.character.currentName };
      },
      player: () => ({ ...this.player.position, yaw: this.player.yaw, anim: this.player.character.currentName }),
      stats: () => this.perf.report(this.profile.label),
      info: () => ({
        ...this.hotel.stats,
        pixelRatio: this.renderer.pixelRatio,
        profile: this.profile.id,
        frames: this.frameCount,
        zone: this.playerZone,
        cameraZone: this.hotel.cameraZone,
        visible: [...this.hotel.visible],
        loaded: [...this.hotel.zones.values()].filter((z) => z.loaded).map((z) => z.id),
        allLoaded: this.hotel.allLoaded,
        actors: this.actors.length,
        prompt: this.prompt?.label ?? null,
        travelling: this.travelling,
      }),
      interact: () => (this.input.interactPressed = true),
      doors: () => [...this.hotel.doors.doors.values()].map((d) => ({ id: d.def.id, t: +d.t.toFixed(2), locked: !!d.def.locked, sign: d.sign, swing: d.def.swing ?? 'double', blocked: d.blocked })),
      elevators: () => this.hotel.elevators.cars.map((c) => ({ id: c.def.id, floor: c.floor, phase: c.phase })),
      waitLoaded: () =>
        new Promise<boolean>((res) => {
          const t0 = performance.now();
          const tick = () => (this.hotel.allLoaded ? res(true) : performance.now() - t0 > 180000 ? res(false) : setTimeout(tick, 100));
          tick();
        }),
      freeCam: (px: number, py: number, pz: number, tx: number, ty: number, tz: number) => {
        this.state = 'pause';
        this.hidePlayer = true;
        this.player.character.root.visible = false;
        this.ui.showPause(false);
        this.ui.showHUD(false);
        this.touch?.show(false);
        this.cam.camera.position.set(px, py, pz);
        this.cam.camera.lookAt(tx, ty, tz);
      },
    };
  }
}

/** Animation update interval (frames) for a character at squared distance d2. */
export function animStep(d2: number, mobileStep: number): number {
  let k = d2 > 26 * 26 ? 4 : d2 > 14 * 14 ? 2 : 1;
  if (mobileStep > 1 && d2 > 144) k = Math.max(k, mobileStep);
  return k;
}
