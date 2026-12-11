import * as THREE from 'three';
import type { CollisionWorld } from '../world/Collision';

/**
 * Over-the-shoulder orbit camera.
 * - yaw/pitch driven by look input (touch drag / mouse)
 * - critically damped follow of the character
 * - collision: ray from the pivot to the desired position against walls/columns, with smoothing
 *   that pulls in fast and eases back out slowly (no popping)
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
  private targetDistance = 3.1;
  private tmp = new THREE.Vector3();
  private dir = new THREE.Vector3();
  minPitch = -0.55;
  maxPitch = 1.05;
  /** Bounds used to keep the camera inside the building. */
  ceiling = 7.9;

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

  update(dt: number, target: THREE.Vector3, lookX: number, lookY: number, crouched: boolean): void {
    this.yaw -= lookX * 2.2;
    this.pitch = THREE.MathUtils.clamp(this.pitch + lookY * 1.8, this.minPitch, this.maxPitch);
    const ph = crouched ? 1.05 : this.pivotHeight;

    // critically damped spring on the pivot (smooths stairs and stops)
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

    this.distance += (this.targetDistance - this.distance) * Math.min(1, dt * 4);
    const cp = Math.cos(this.pitch);
    // camera looks along -dir; dir points from pivot to camera
    this.dir.set(Math.sin(this.yaw) * cp, Math.sin(this.pitch), Math.cos(this.yaw) * cp).normalize();
    const right = new THREE.Vector3(Math.cos(this.yaw), 0, -Math.sin(this.yaw));
    const shoulderPivot = this.pivot.clone().addScaledVector(right, this.shoulder);

    // collision against solid architecture only (furniture would make the camera twitchy)
    let want = this.distance;
    const t = this.collision.raycast(
      shoulderPivot.x, shoulderPivot.y, shoulderPivot.z, this.dir.x, this.dir.y, this.dir.z, want + 0.3,
      (b) => b.kind !== 'prop' && b.kind !== 'stairmass',
    );
    if (t !== null) want = Math.max(0.35, t - 0.25);
    // also stay under the ceiling and above the floor
    const camY = shoulderPivot.y + this.dir.y * want;
    if (camY > this.ceiling) want = Math.max(0.35, (this.ceiling - shoulderPivot.y) / Math.max(1e-3, this.dir.y));
    if (camY < target.y + 0.25 && this.dir.y < 0)
      want = Math.max(0.35, (target.y + 0.25 - shoulderPivot.y) / this.dir.y);

    if (want < this.currentDist || dt === 0) this.currentDist = want;
    else this.currentDist += (want - this.currentDist) * Math.min(1, dt * 3);

    this.camera.position.copy(shoulderPivot).addScaledVector(this.dir, this.currentDist);
    this.camera.lookAt(shoulderPivot.x, shoulderPivot.y - 0.08, shoulderPivot.z);
  }

  /** Horizontal forward vector of the camera (for camera-relative movement). */
  forward(out: THREE.Vector3): THREE.Vector3 {
    return out.set(-Math.sin(this.yaw), 0, -Math.cos(this.yaw));
  }
}
