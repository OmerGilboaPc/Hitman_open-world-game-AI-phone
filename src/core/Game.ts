import * as THREE from 'three';
import { Assets } from './Assets';
import { InputState } from './Input';
import { isTouchDevice, loadSettings, resolveProfile, saveSettings, type QualityProfile, type Settings } from './Settings';
import { Renderer } from '../render/Renderer';
import { PerfMonitor } from '../render/PerfMonitor';
import { loadLobby, type LoadedLevel } from '../world/Lobby';
import { CharacterFactory, CHARACTER_DEFS } from '../characters/CharacterFactory';
import { Character } from '../characters/Character';
import { Player } from '../characters/Player';
import { ThirdPersonCamera } from '../camera/ThirdPersonCamera';
import { TouchControls } from '../ui/TouchControls';
import { UI } from '../ui/UI';

type State = 'loading' | 'title' | 'play' | 'pause';

interface Actor {
  character: Character;
  id: string;
  blob: THREE.Mesh;
}

/** Character model forward axis correction (Rocketbox exports face +Z after the Blender rebuild). */
const MODEL_YAW = 0;
/** Level manifest yaws are authored with "forward = -Z"; characters face +Z at yaw 0. */
const MANIFEST_YAW = Math.PI;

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
  private level!: LoadedLevel;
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
    const factory = new CharacterFactory(this.assets);
    try {
      const levelP = loadLobby(this.assets, this.renderer.gl, this.profile);
      this.assets.label = 'hotel and guests';
      const playerP = factory.create('agent');
      this.level = await levelP;
      const { object, clips } = await playerP;
      this.scene.add(this.level.root);
      this.scene.environment = this.level.envMap;
      const bg = (this.level as LoadedLevel & { background?: THREE.Texture }).background;
      this.scene.background = bg ?? new THREE.Color(0x1a1612);
      // dusk exterior, kept a little under the bake's world strength so the warm interior leads
      if (bg) this.scene.backgroundIntensity = (this.level.manifest.background?.intensity ?? 1) * 0.7;

      this.cam = new ThirdPersonCamera(innerWidth / innerHeight, this.level.collision);
      const character = new Character(object, clips, MODEL_YAW);
      this.scene.add(character.root);
      this.player = new Player(character, this.level.collision);
      this.actors.push({ character, id: 'agent', blob: this.makeBlob(character.root) });
      const sp = this.level.manifest.spawn;
      this.player.teleport(new THREE.Vector3(...sp.position), sp.rotY + MANIFEST_YAW);
      this.cam.yaw = sp.rotY;
      this.cam.snapTo(this.player.position);

      // ambient NPCs (static idle performances; AI arrives in a later milestone)
      const npcs = await Promise.allSettled(
        this.level.manifest.npcs
          .filter((n) => CHARACTER_DEFS[n.model])
          .map(async (n) => {
            const { object: o, clips: c } = await factory.create(n.model);
            const ch = new Character(o, c, MODEL_YAW);
            ch.root.position.set(...n.position);
            ch.root.rotation.y = n.rotY + MANIFEST_YAW;
            ch.play(c.has(n.anim) ? n.anim : 'idle', 0);
            // desynchronise idles
            ch.mixer.update(Math.random() * 5);
            this.scene.add(ch.root);
            this.actors.push({ character: ch, id: n.id, blob: this.makeBlob(ch.root) });
          }),
      );
      npcs.forEach((r) => r.status === 'rejected' && console.warn('NPC failed to load', r.reason));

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
      };
      mk(28, 20, 0, 0, 0);
      mk(8, 3.5, -10, 4, -8.25);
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
    this.ui.showTitle(false);
    this.ui.showPause(false);
    this.ui.showHUD(true);
    this.touch?.show(true);
    this.input.enabled = true;
    this.state = 'play';
    const sp = this.level.manifest.spawn;
    this.player.teleport(new THREE.Vector3(...sp.position), sp.rotY + MANIFEST_YAW);
    this.cam.yaw = sp.rotY;
    this.cam.pitch = 0.12;
    this.cam.snapTo(this.player.position);
    this.ui.setHint(this.touch ? 'Left thumb to move · right thumb to look' : 'WASD to move · mouse to look · Shift run · C crouch');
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
        this.player.toggleCrouch();
        this.touch?.setCrouched(this.player.stance === 'crouch');
      }
      this.input.consumeInteract();
      const look = this.input.consumeLook();
      this.player.update(dt, this.input, this.cam.forward(new THREE.Vector3()));
      const crouched = this.player.stance === 'crouch';
      this.cam.setCrouched(crouched);
      this.cam.ceiling = this.ceilingAt(this.player.position);
      this.cam.update(dt, this.player.position, look.x, look.y, crouched);
      this.ui.setStance(crouched ? 'Crouched' : this.player.running && this.player.speed > 2 ? 'Running' : '');
      this.ui.setLocation(this.player.position.y > 2 ? 'Mezzanine' : 'Grand Lobby', 'Hotel Aurelian');
    } else if (this.state === 'title') {
      this.titleCamera(dt);
      this.input.consumeLook();
      this.input.consumeCrouch();
    } else {
      this.input.consumeLook();
    }

    if (this.state !== 'pause') {
      for (const a of this.actors) {
        a.character.update(dt);
        const p = a.character.root.position;
        this.level.sampleLight(p.x, p.y + 1, p.z, this.lightTmp);
        a.character.setAmbient(this.lightTmp, 1.0);
      }
    }

    if (this.keyLight && this.player) {
      // keep the shadow frustum centred on the player
      const p = this.player.position;
      this.keyLight.position.set(p.x + 1.5, p.y + 9, p.z + 2.5);
      this.keyLight.target.position.copy(p);
    }

    this.renderer.render(dt);

    this.statsTimer += dtRaw;
    if (this.statsTimer > 0.5) {
      this.statsTimer = 0;
      this.ui.setStats(this.settings.showStats ? this.perf.report(this.profile.label) : null);
    }
  }

  /** Lowest ceiling above the player: under the mezzanine, flat ceiling, or the coffer. */
  private ceilingAt(p: THREE.Vector3): number {
    if (p.y < 2 && p.x < -5.6 && p.z < -6.2) return 3.35; // mezzanine soffit
    if (Math.abs(p.x) < 6.3 && Math.abs(p.z) < 3.3) return 7.7; // coffer
    return 6.95;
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
      player: () => ({ ...this.player.position, yaw: this.player.yaw, anim: this.player.character.currentName }),
      stats: () => this.perf.report(this.profile.label),
      info: () => ({ ...this.level.stats, pixelRatio: this.renderer.pixelRatio, profile: this.profile.id, frames: this.frameCount }),
      freeCam: (px: number, py: number, pz: number, tx: number, ty: number, tz: number) => {
        this.state = 'pause';
        this.ui.showPause(false);
        this.ui.showHUD(false);
        this.touch?.show(false);
        this.cam.camera.position.set(px, py, pz);
        this.cam.camera.lookAt(tx, ty, tz);
      },
    };
  }
}
