import * as THREE from 'three';

/**
 * A skinned character instance with an animation controller.
 *
 * Base layer: one looping clip at a time with cross-fades (idle / walk / run / crouch_idle ...).
 * Additive layer: a leg-cycle derived from the walk, layered on top of crouch_idle to produce a
 * crouched walk (the source library has crouch idle/in/out but no crouch locomotion).
 */
export class Character {
  readonly root = new THREE.Group();
  readonly mixer: THREE.AnimationMixer;
  private actions = new Map<string, THREE.AnimationAction>();
  private current: THREE.AnimationAction | null = null;
  currentName = '';
  private crouchWalk?: THREE.AnimationAction;
  private crouchWalkWeight = 0;
  private materials: THREE.MeshStandardMaterial[] = [];
  private baseColors: THREE.Color[] = [];
  /** Natural ground speed of locomotion clips (m/s at timeScale 1), measured from foot motion. */
  readonly clipSpeed = new Map<string, number>();
  private lightColor = new THREE.Color(1, 1, 1);

  constructor(readonly model: THREE.Object3D, readonly clips: Map<string, THREE.AnimationClip>, modelYaw = 0) {
    model.rotation.y = modelYaw;
    this.root.add(model);
    this.mixer = new THREE.AnimationMixer(model);
    model.traverse((o) => {
      const m = o as THREE.Mesh;
      if (!m.isMesh) return;
      const mats = Array.isArray(m.material) ? m.material : [m.material];
      for (const mat of mats) {
        this.materials.push(mat as THREE.MeshStandardMaterial);
        this.baseColors.push((mat as THREE.MeshStandardMaterial).color.clone());
      }
    });
    for (const name of ['walk', 'walk_slow', 'run']) {
      const c = clips.get(name);
      if (c) this.clipSpeed.set(name, measureClipSpeed(model, c));
    }
    const walk = clips.get('walk_slow') ?? clips.get('walk');
    const crouch = clips.get('crouch_idle');
    if (walk && crouch) {
      // leg swing only (pelvis/spine would tip the whole crouched body), expressed relative to
      // the standing idle pose so the delta is "how far the leg swings from neutral"
      const legs = walk.tracks.filter((t) => /(Thigh|Calf|Foot|Toe0?)\.quaternion$/.test(t.name));
      const legClip = new THREE.AnimationClip('crouch_walk_add', walk.duration, legs.map((t) => t.clone()));
      const idle = clips.get('idle');
      const ref = idle
        ? new THREE.AnimationClip('ref', idle.duration, idle.tracks.filter((t) => legs.some((l) => l.name === t.name)))
        : undefined;
      THREE.AnimationUtils.makeClipAdditive(legClip, 0, ref);
      this.crouchWalk = this.mixer.clipAction(legClip);
      this.crouchWalk.blendMode = THREE.AdditiveAnimationBlendMode;
      this.crouchWalk.setEffectiveWeight(0);
      this.crouchWalk.play();
      this.clipSpeed.set('crouch_walk_add', (this.clipSpeed.get(walk.name) ?? 1.1) * 0.7);
    }
  }

  action(name: string): THREE.AnimationAction | null {
    let a = this.actions.get(name);
    if (!a) {
      const clip = this.clips.get(name);
      if (!clip) return null;
      a = this.mixer.clipAction(clip);
      this.actions.set(name, a);
    }
    return a;
  }

  play(name: string, fade = 0.25, timeScale = 1): void {
    if (this.currentName === name) {
      if (this.current) this.current.timeScale = timeScale;
      return;
    }
    const next = this.action(name);
    if (!next) return;
    next.enabled = true;
    next.reset();
    next.setEffectiveWeight(1);
    next.timeScale = timeScale;
    next.play();
    if (this.current) next.crossFadeFrom(this.current, fade, false);
    this.current = next;
    this.currentName = name;
  }

  setTimeScale(ts: number): void {
    if (this.current) this.current.timeScale = ts;
  }

  /** 0..1 weight of the additive crouch leg cycle, with its playback rate. */
  setCrouchWalk(weight: number, timeScale: number, dt: number): void {
    if (!this.crouchWalk) return;
    this.crouchWalkWeight += (weight * 0.75 - this.crouchWalkWeight) * Math.min(1, dt * 8);
    this.crouchWalk.setEffectiveWeight(this.crouchWalkWeight);
    this.crouchWalk.timeScale = timeScale;
  }

  /** Tint/intensity from the baked light grid so characters match the lighting around them. */
  setAmbient(c: THREE.Color, envIntensity: number): void {
    this.lightColor.lerp(c, 0.15);
    this.materials.forEach((m, i) => {
      m.envMapIntensity = envIntensity;
      m.color.copy(this.baseColors[i]).multiply(this.lightColor);
    });
  }

  update(dt: number): void {
    this.mixer.update(dt);
  }
}

/**
 * Estimate the ground speed of an in-place locomotion clip from its foot bones: during stance the
 * planted foot moves backwards relative to the body at the walking speed.
 */
export function measureClipSpeed(model: THREE.Object3D, clip: THREE.AnimationClip): number {
  const probe = model.clone(true);
  const mixer = new THREE.AnimationMixer(probe);
  const act = mixer.clipAction(clip);
  act.play();
  const feet: THREE.Object3D[] = [];
  probe.traverse((o) => {
    if (/Bip01_(L|R)_Foot$/.test(o.name)) feet.push(o);
  });
  if (feet.length < 2) return 1.3;
  const N = 90;
  const dt = clip.duration / N;
  const samples: { x: number; y: number; z: number }[][] = [[], []];
  const v = new THREE.Vector3();
  const inv = new THREE.Matrix4();
  probe.updateMatrixWorld(true);
  inv.copy(probe.matrixWorld).invert();
  for (let i = 0; i <= N; i++) {
    mixer.setTime(i * dt);
    probe.updateMatrixWorld(true);
    feet.forEach((f, k) => {
      f.getWorldPosition(v).applyMatrix4(inv);
      samples[k].push({ x: v.x, y: v.y, z: v.z });
    });
  }
  // dominant horizontal axis of foot travel (the model's forward axis)
  const all = samples.flat();
  const rx = Math.max(...all.map((p) => p.x)) - Math.min(...all.map((p) => p.x));
  const rz = Math.max(...all.map((p) => p.z)) - Math.min(...all.map((p) => p.z));
  const ax: 'x' | 'z' = rx > rz ? 'x' : 'z';
  let speedSum = 0;
  let count = 0;
  feet.forEach((_, k) => {
    const s = samples[k];
    const minY = Math.min(...s.map((p) => p.y));
    for (let i = 1; i < s.length; i++) {
      if (s[i].y < minY + 0.03 && s[i - 1].y < minY + 0.03) {
        speedSum += Math.abs(s[i][ax] - s[i - 1][ax]) / dt;
        count++;
      }
    }
  });
  mixer.stopAllAction();
  const sp = count ? speedSum / count : 1.3;
  return Number.isFinite(sp) && sp > 0.2 && sp < 8 ? sp : 1.3;
}
