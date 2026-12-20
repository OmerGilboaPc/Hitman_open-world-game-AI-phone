import * as THREE from 'three';

/**
 * Clips derived at load time from the Rocketbox motion-capture library (MIT), for motions the
 * library does not contain:
 *
 * - `crouch_enter` / `crouch_exit`: the mocap crouch-down / stand-up transitions trimmed to the part
 *   where the body actually moves (the source clips hold still for seconds around it).
 * - `crouch_walk`: a sneaking walk. The walk cycle's leg swing is layered (relative to the standing
 *   idle) onto a half-crouch pose, then every frame is **ground-locked**: the root is moved so the
 *   lowest sole touches the floor, which keeps the stance foot planted (no floating, no sinking).
 * - `jump_takeoff`, `jump_air`, `jump_air_run`, `jump_fall`, `jump_land`, `jump_land_run`: key poses
 *   built from the library's own idle / crouch / run poses (squat, extension, tuck, stride),
 *   interpolated by the mixer. Ground contact poses are ground-locked the same way.
 *
 * Everything is computed once per animation library (one per gender) and shared by every character.
 */

type Pose = Map<string, { q: THREE.Quaternion; p?: THREE.Vector3 }>;

const LEG = /(Thigh|Calf|Foot|Toe0?)$/;
const ROOT = /^(Bip01|Bip01_Pelvis)$/;
const SPINE = /(Spine\d?|Neck|Head)$/;
const ARM = /(Clavicle|UpperArm|Forearm|Hand|Finger\d*\d*)$/;
const SOLES = ['Bip01_L_Toe0', 'Bip01_R_Toe0', 'Bip01_L_Foot', 'Bip01_R_Foot'];

class PoseProbe {
  readonly root: THREE.Object3D;
  readonly mixer: THREE.AnimationMixer;
  readonly bones = new Map<string, THREE.Object3D>();
  /** rest offsets of the sole reference bones above the floor */
  private soleRest = new Map<string, number>();
  private v = new THREE.Vector3();

  constructor(skeleton: THREE.Object3D) {
    this.root = skeleton.clone(true);
    this.root.traverse((o) => this.bones.set(o.name, o));
    this.mixer = new THREE.AnimationMixer(this.root);
    this.root.updateMatrixWorld(true);
    const minY = Math.min(...SOLES.map((n) => this.bones.get(n)?.getWorldPosition(this.v).y ?? Infinity));
    for (const n of SOLES) {
      const b = this.bones.get(n);
      if (b) this.soleRest.set(n, b.getWorldPosition(this.v).y - minY);
    }
  }

  sample(clip: THREE.AnimationClip, t: number): Pose {
    this.mixer.stopAllAction();
    const a = this.mixer.clipAction(clip);
    a.reset().play();
    this.mixer.setTime(Math.min(t, clip.duration - 1e-4));
    const pose: Pose = new Map();
    for (const tr of clip.tracks) {
      const dot = tr.name.lastIndexOf('.');
      const node = tr.name.slice(0, dot);
      const b = this.bones.get(node);
      if (!b || pose.has(node)) continue;
      pose.set(node, { q: b.quaternion.clone(), p: ROOT.test(node) ? b.position.clone() : undefined });
    }
    a.stop();
    this.mixer.uncacheAction(clip);
    return pose;
  }

  apply(pose: Pose): void {
    for (const [n, v] of pose) {
      const b = this.bones.get(n);
      if (!b) continue;
      b.quaternion.copy(v.q);
      if (v.p) b.position.copy(v.p);
    }
    this.root.updateMatrixWorld(true);
  }

  /** Height of the lowest sole above the floor for a pose. */
  soleHeight(pose: Pose): number {
    this.apply(pose);
    let m = Infinity;
    for (const n of SOLES) {
      const b = this.bones.get(n);
      if (b) m = Math.min(m, b.getWorldPosition(this.v).y - (this.soleRest.get(n) ?? 0));
    }
    return m;
  }

  /** World height of a bone for a pose. */
  boneY(pose: Pose, name: string): number {
    this.apply(pose);
    return this.bones.get(name)?.getWorldPosition(this.v).y ?? 0;
  }

  /** Shift the root bone so the lowest sole sits `clearance` above the floor. */
  groundLock(pose: Pose, clearance = 0): Pose {
    const dy = clearance - this.soleHeight(pose);
    return this.lift(pose, dy);
  }

  /** Move the root bone by dy metres in world space (converted into its parent's frame). */
  lift(pose: Pose, dy: number): Pose {
    const out = clonePose(pose);
    const rootName = out.get('Bip01')?.p ? 'Bip01' : 'Bip01_Pelvis';
    const r = out.get(rootName);
    const b = this.bones.get(rootName);
    if (!r?.p || !b?.parent) return out;
    this.apply(out);
    const toLocal = new THREE.Matrix3().setFromMatrix4(new THREE.Matrix4().copy(b.parent.matrixWorld).invert());
    r.p = r.p.clone().add(new THREE.Vector3(0, dy, 0).applyMatrix3(toLocal));
    return out;
  }
}

function clonePose(p: Pose): Pose {
  const o: Pose = new Map();
  for (const [k, v] of p) o.set(k, { q: v.q.clone(), p: v.p?.clone() });
  return o;
}

/** Blend b into a with weight w for bones matching `filter` (all bones if omitted). */
function mix(a: Pose, b: Pose, w: number, filter?: RegExp): Pose {
  const o = clonePose(a);
  for (const [k, v] of o) {
    if (filter && !filter.test(k)) continue;
    const bv = b.get(k);
    if (!bv) continue;
    v.q.slerp(bv.q, w);
    if (v.p && bv.p) v.p.lerp(bv.p, w);
  }
  return o;
}

/** Layer the delta (ref -> src) onto base, scaled by k, for bones matching filter. */
function layer(base: Pose, ref: Pose, src: Pose, k: number, filter: RegExp): Pose {
  const o = clonePose(base);
  const id = new THREE.Quaternion();
  for (const [n, v] of o) {
    if (!filter.test(n)) continue;
    const r = ref.get(n);
    const s = src.get(n);
    if (!r || !s) continue;
    const delta = r.q.clone().invert().multiply(s.q);
    v.q.multiply(id.clone().slerp(delta, k));
  }
  return o;
}

function poseClip(name: string, keys: { t: number; pose: Pose }[]): THREE.AnimationClip {
  const first = keys[0].pose;
  const times = keys.map((k) => k.t);
  const tracks: THREE.KeyframeTrack[] = [];
  for (const [bone, v] of first) {
    const q: number[] = [];
    for (const k of keys) {
      const kv = k.pose.get(bone) ?? v;
      q.push(kv.q.x, kv.q.y, kv.q.z, kv.q.w);
    }
    tracks.push(new THREE.QuaternionKeyframeTrack(`${bone}.quaternion`, times, q));
    if (v.p) {
      const p: number[] = [];
      for (const k of keys) {
        const kv = k.pose.get(bone)?.p ?? v.p;
        p.push(kv.x, kv.y, kv.z);
      }
      tracks.push(new THREE.VectorKeyframeTrack(`${bone}.position`, times, p));
    }
  }
  return new THREE.AnimationClip(name, times[times.length - 1], tracks);
}

/** Time in [0, duration) where the given foot is furthest forward relative to the pelvis. */
function strideTime(probe: PoseProbe, clip: THREE.AnimationClip, foot: string): number {
  let best = 0;
  let bestZ = -Infinity;
  const v = new THREE.Vector3();
  const pv = new THREE.Vector3();
  for (let i = 0; i < 24; i++) {
    const t = (clip.duration * i) / 24;
    probe.apply(probe.sample(clip, t));
    const f = probe.bones.get(foot);
    const pel = probe.bones.get('Bip01_Pelvis');
    if (!f || !pel) continue;
    f.getWorldPosition(v);
    pel.getWorldPosition(pv);
    // characters face +Z in model space
    const z = v.z - pv.z;
    if (z > bestZ) {
      bestZ = z;
      best = t;
    }
  }
  return best;
}

/** Pelvis-height window [t0, t1] of a transition clip where the body moves between two levels. */
function transitionWindow(probe: PoseProbe, clip: THREE.AnimationClip): [number, number] {
  const N = 60;
  const ys: number[] = [];
  for (let i = 0; i <= N; i++) ys.push(probe.boneY(probe.sample(clip, (clip.duration * i) / N), 'Bip01_Pelvis'));
  const a = ys[0];
  const b = ys[N];
  let i0 = 0;
  let i1 = N;
  for (let i = 0; i <= N; i++) {
    const done = (ys[i] - a) / (b - a || 1);
    if (done < 0.03) i0 = i;
    if (done < 0.97) i1 = Math.min(N, i + 1);
  }
  return [(clip.duration * i0) / N, (clip.duration * i1) / N];
}

function subclip(src: THREE.AnimationClip, name: string, t0: number, t1: number): THREE.AnimationClip {
  const tracks = src.tracks.map((tr) => {
    const t = tr.clone();
    t.trim(t0, t1);
    t.shift(-t0);
    return t;
  });
  return new THREE.AnimationClip(name, t1 - t0, tracks);
}

/** Add derived clips to a library (mutates `clips`). `skeleton` is the library's armature scene. */
export function addDerivedClips(skeleton: THREE.Object3D, clips: Map<string, THREE.AnimationClip>): void {
  const idle = clips.get('idle');
  const crouch = clips.get('crouch_idle');
  if (!idle || !crouch) return;
  const probe = new PoseProbe(skeleton);
  const I = probe.groundLock(probe.sample(idle, 0));
  const C = probe.groundLock(probe.sample(crouch, 0.5));

  // --- crouch transitions: the moving part of the mocap clips
  for (const [src, name] of [['crouch_in', 'crouch_enter'], ['crouch_out', 'crouch_exit']] as const) {
    const c = clips.get(src);
    if (!c) continue;
    const [t0, t1] = transitionWindow(probe, c);
    clips.set(name, subclip(c, name, Math.max(0, t0 - 0.05), Math.min(c.duration, t1 + 0.1)));
  }

  // --- sneaking crouch walk (grounded)
  const walk = clips.get('walk_slow') ?? clips.get('walk');
  if (walk) {
    // half-crouch: knees well bent, hips back, torso leaning forward over the knees
    let S = mix(I, C, 0.72, /(Thigh|Calf|Foot|Toe0?|Bip01|Bip01_Pelvis)$/);
    S = mix(S, C, 0.55, SPINE);
    S = mix(S, C, 0.35, ARM);
    const N = Math.max(16, Math.round(walk.duration * 30));
    const keys: { t: number; pose: Pose }[] = [];
    for (let i = 0; i <= N; i++) {
      const t = (walk.duration * i) / N;
      const W = probe.sample(walk, t);
      // leg swing relative to the idle stance, slightly shortened (crouched strides are shorter)
      let P = layer(S, I, W, 0.8, LEG);
      // a little of the walk's hip roll and arm swing
      P = layer(P, I, W, 0.45, /Bip01_Pelvis$/);
      P = layer(P, I, W, 0.4, ARM);
      keys.push({ t, pose: probe.groundLock(P) });
    }
    // seamless loop: the last key equals the first
    keys[keys.length - 1] = { t: walk.duration, pose: keys[0].pose };
    clips.set('crouch_walk', poseClip('crouch_walk', keys));
  }

  // --- jump poses
  const run = clips.get('run');
  const R = run ? probe.sample(run, strideTime(probe, run, 'Bip01_L_Foot')) : I;
  // squat (anticipation and landing absorb)
  let Q = mix(I, C, 0.38);
  Q = mix(Q, C, 0.2, ARM);
  Q = probe.groundLock(Q);
  // extension: legs straight, chest up, arms swinging up and forward (taken from the run swing)
  let E = mix(I, R, 0.55, ARM);
  E = mix(E, C, 0.1, SPINE);
  E = probe.groundLock(E);
  // tuck: knees drawn up under the body (hips stay where they are, so the feet lift)
  let A = mix(I, C, 0.55, LEG);
  A = mix(A, R, 0.6, ARM);
  A = mix(A, C, 0.15, SPINE);
  A = probe.lift(A, probe.boneY(I, 'Bip01_Pelvis') - probe.boneY(A, 'Bip01_Pelvis'));
  // running leap: the run stride, knees a little more bent
  let AR = mix(R, C, 0.22, LEG);
  AR = probe.lift(AR, probe.boneY(I, 'Bip01_Pelvis') - probe.boneY(AR, 'Bip01_Pelvis') - 0.02);
  // falling: legs reaching for the floor
  let F = mix(I, C, 0.14, LEG);
  F = mix(F, R, 0.45, ARM);
  F = probe.groundLock(F, 0.06);
  const Qrun = probe.groundLock(mix(I, C, 0.24));

  clips.set('jump_takeoff', poseClip('jump_takeoff', [
    { t: 0, pose: Q },
    { t: 0.12, pose: E },
    { t: 0.3, pose: A },
  ]));
  clips.set('jump_air', poseClip('jump_air', [
    { t: 0, pose: A },
    { t: 0.6, pose: mix(A, F, 0.35) },
  ]));
  clips.set('jump_air_run', poseClip('jump_air_run', [
    { t: 0, pose: AR },
    { t: 0.6, pose: mix(AR, F, 0.3) },
  ]));
  clips.set('jump_fall', poseClip('jump_fall', [
    { t: 0, pose: F },
    { t: 0.5, pose: F },
  ]));
  clips.set('jump_land', poseClip('jump_land', [
    { t: 0, pose: F },
    { t: 0.08, pose: Q },
    { t: 0.42, pose: I },
  ]));
  clips.set('jump_land_run', poseClip('jump_land_run', [
    { t: 0, pose: F },
    { t: 0.07, pose: Qrun },
    { t: 0.22, pose: probe.groundLock(mix(I, R, 0.4)) },
  ]));
  probe.mixer.stopAllAction();
}

/** Exposed for tests: sole height of a clip at time t on a skeleton. */
export function soleHeightAt(skeleton: THREE.Object3D, clip: THREE.AnimationClip, t: number): number {
  const probe = new PoseProbe(skeleton);
  return probe.soleHeight(probe.sample(clip, t));
}
