import * as THREE from 'three';
import type { AABB, CollisionWorld } from '../world/Collision';

/**
 * Over-the-shoulder orbit camera.
 * - yaw/pitch driven by look input (touch drag / mouse)
 * - critically damped follow of the character
 * - collision that keeps a usable view in tight spaces:
 *   1. the shoulder offset is itself collision-checked from the body centre, so in a narrow doorway
 *      the pivot slides toward the character's centre instead of ending up inside the jamb (that
 *      was the guest-room "walking blind" bug: the boom started inside the wall and collapsed onto
 *      the character's head until the player was well inside the room);
 *   2. the boom is a bundle of rays (centre + four offsets at the near-plane radius), so the camera
 *      stops before the near plane can clip into a wall edge beside it;
 *   3. open door leaves are obstacles too (the camera cannot end up behind a door);
 *   4. pulls in fast, eases back out slowly (no popping); respects local ceilings.
 * `closeness` reports how close the camera is to the character, so the game can fade the
 * character out if the camera ever has to come right up to it.
 */
export class ThirdPersonCamera {
  readonly camera: THREE.PerspectiveCamera;
  yaw = Math.PI; // looking toward -Z (into the lobby) from behind the player
  pitch = 0.12;
  distance = 3.1;
  shoulder = 0.42;
  pivotHeight = 1.58;
  private pivot = new THREE.Vector3();
  private pivotVel = new THREE.Vector3();
  private currentDist = 3.1;
  private currentShoulder = 0.42;
  private targetDistance = 3.1;
  private tmp = new THREE.Vector3();
  private dir = new THREE.Vector3();
  private right = new THREE.Vector3();
  private up = new THREE.Vector3();
  private side = new THREE.Vector3();
  private sp = new THREE.Vector3();
  private sp2 = new THREE.Vector3();
  minPitch = -0.55;
  maxPitch = 1.05;
  /** Bounds used to keep the camera inside the building. */
  ceiling = 7.9;
  /** Radius of the camera "head" used for the collision ray bundle (covers the near plane). */
  readonly radius = 0.16;
  /** Distance from the shoulder pivot to the camera this frame (after collision). */
  get boom(): number {
    return this.currentDist;
  }

  constructor(aspect: number, private collision: CollisionWorld) {
    this.camera = new THREE.PerspectiveCamera(58, aspect, 0.05, 160);
  }

  snapTo(target: THREE.Vector3): void {
    this.pivot.set(target.x, target.y + this.pivotHeight, target.z);
    this.pivotVel.set(0, 0, 0);
    this.update(0, target, 0, 0, false);
  }

  setCrouched(c: boolean): void {
    this.targetDistance = c ? 2.55 : 3.1;
  }

  /** Only architecture and doors block the camera (furniture would make it twitchy). */
  private static solid(b: AABB): boolean {
    return b.kind !== 'prop' && b.kind !== 'stairmass';
  }

  private cast(o: THREE.Vector3, d: THREE.Vector3, len: number): number | null {
    return this.collision.raycast(o.x, o.y, o.z, d.x, d.y, d.z, len, ThirdPersonCamera.solid);
  }

  update(dt: number, target: THREE.Vector3, lookX: number, lookY: number, crouched: boolean): void {
    this.yaw -= lookX * 2.2;
    this.pitch = THREE.MathUtils.clamp(this.pitch + lookY * 1.8, this.minPitch, this.maxPitch);
    const ph = crouched ? 1.05 : this.pivotHeight;

    // critically damped spring on the pivot (smooths stairs, jumps and stops)
    const goal = this.tmp.set(target.x, target.y + ph, target.z);
    if (dt > 0) {
      const omega = 14;
      const x = this.pivot.clone().sub(goal);
      const exp = Math.exp(-omega * dt);
      const temp = this.pivotVel.clone().add(x.clone().multiplyScalar(omega)).multiplyScalar(dt);
      this.pivotVel.sub(temp.clone().multiplyScalar(omega)).multiplyScalar(exp);
      this.pivot.copy(goal).add(x.add(temp).multiplyScalar(exp));
    } else {
      this.pivot.copy(goal);
    }
    // the pivot never strays outside the character's body (the spring can lag on fast moves)
    const lag = this.tmp.set(this.pivot.x - target.x, 0, this.pivot.z - target.z);
    if (lag.length() > 0.25) this.pivot.addScaledVector(lag, 1 - 0.25 / lag.length());

    this.distance += (this.targetDistance - this.distance) * Math.min(1, dt * 4);
    const cp = Math.cos(this.pitch);
    // camera looks along -dir; dir points from pivot to camera
    this.dir.set(Math.sin(this.yaw) * cp, Math.sin(this.pitch), Math.cos(this.yaw) * cp).normalize();
    this.right.set(Math.cos(this.yaw), 0, -Math.sin(this.yaw));

    // 1. shoulder offset, collision-checked from the body centre (the pivot is inside the
    //    character's collision cylinder, so it is never inside a wall)
    let wantShoulder = this.shoulder;
    const hs = this.cast(this.pivot, this.right, this.shoulder + this.radius + 0.05);
    if (hs !== null) wantShoulder = Math.max(0, hs - this.radius - 0.05);
    // a side wall limits the shoulder at once (the pivot must never enter it)
    if (wantShoulder < this.currentShoulder || dt === 0) this.currentShoulder = wantShoulder;

    // 2. boom: nearest hit over a small bundle of rays. When the over-the-shoulder boom is blocked
    //    (typically by a jamb as the character steps through a narrow doorway) a centred boom is
    //    tried too, and the shoulder slides toward whichever keeps the camera further back.
    this.up.crossVectors(this.dir, this.right).normalize();
    let pick = wantShoulder;
    let pickBoom = this.boomFrom(wantShoulder);
    if (pickBoom < this.distance - 0.2) {
      for (const f of [0.5, 0]) {
        const b = this.boomFrom(wantShoulder * f);
        if (b > pickBoom + 0.25) {
          pickBoom = b;
          pick = wantShoulder * f;
        }
      }
    }
    if (dt > 0 && pick !== this.currentShoulder) {
      const rate = pick < this.currentShoulder ? 7 : 2.5;
      this.currentShoulder += (pick - this.currentShoulder) * Math.min(1, dt * rate);
    } else if (dt === 0) this.currentShoulder = pick;
    const shoulderPivot = this.sp.copy(this.pivot).addScaledVector(this.right, this.currentShoulder);
    let want = Math.abs(this.currentShoulder - pick) < 1e-3 ? pickBoom : this.boomFrom(this.currentShoulder);
    // also stay under the ceiling and above the floor
    const camY = shoulderPivot.y + this.dir.y * want;
    if (camY > this.ceiling - 0.1) want = Math.max(0.3, (this.ceiling - 0.1 - shoulderPivot.y) / Math.max(1e-3, this.dir.y));
    if (camY < target.y + 0.25 && this.dir.y < 0)
      want = Math.max(0.3, (target.y + 0.25 - shoulderPivot.y) / this.dir.y);

    if (want < this.currentDist || dt === 0) this.currentDist = want;
    else this.currentDist += (want - this.currentDist) * Math.min(1, dt * 3);

    this.camera.position.copy(shoulderPivot).addScaledVector(this.dir, this.currentDist);
    this.camera.lookAt(shoulderPivot.x, shoulderPivot.y - 0.08, shoulderPivot.z);
  }

  /** Collision-limited boom length for a given shoulder offset (bundle of five rays). */
  private boomFrom(shoulder: number): number {
    const p = this.sp2.copy(this.pivot).addScaledVector(this.right, shoulder);
    const len = this.distance + 0.3;
    let hit = this.cast(p, this.dir, len);
    for (const [a, b] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      this.side.copy(p).addScaledVector(this.right, a * this.radius).addScaledVector(this.up, b * this.radius);
      // offset rays start from the pivot side of any wall they would begin inside
      const t = this.cast(this.side, this.dir, len);
      if (t !== null && t > 0.02 && (hit === null || t < hit)) hit = t;
    }
    return hit === null ? this.distance : Math.max(0.3, hit - this.radius);
  }

  /** 0 = normal framing, 1 = camera right at the character (used to fade the character). */
  closeness(): number {
    return THREE.MathUtils.clamp((1.0 - this.currentDist) / 0.6, 0, 1);
  }

  /** Horizontal forward vector of the camera (for camera-relative movement). */
  forward(out: THREE.Vector3): THREE.Vector3 {
    return out.set(-Math.sin(this.yaw), 0, -Math.cos(this.yaw));
  }
}
