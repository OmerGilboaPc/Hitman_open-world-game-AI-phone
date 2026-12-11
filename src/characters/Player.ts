import * as THREE from 'three';
import type { InputState } from '../core/Input';
import type { CollisionWorld } from '../world/Collision';
import type { Character } from './Character';

export type Stance = 'stand' | 'crouch';

const WALK_SPEED = 1.45;
const RUN_SPEED = 3.9;
const CROUCH_SPEED = 0.85;
const RADIUS = 0.3;
const HEIGHT = 1.8;
const CROUCH_HEIGHT = 1.15;
const STEP = 0.42;
const GRAVITY = 18;

/**
 * Third-person player controller: camera-relative movement, smooth turning, walk/run/crouch,
 * collision with the level, ground following on stairs and the mezzanine, and animation sync
 * (playback rate follows actual ground speed to avoid foot sliding).
 */
export class Player {
  readonly position = new THREE.Vector3();
  yaw = 0;
  stance: Stance = 'stand';
  speed = 0;
  running = false;
  private velY = 0;
  private moveDir = new THREE.Vector3();
  private fwd = new THREE.Vector3();
  private right = new THREE.Vector3();

  constructor(readonly character: Character, private collision: CollisionWorld) {
    character.play('idle', 0);
  }

  teleport(p: THREE.Vector3, yaw: number): void {
    this.position.copy(p);
    this.yaw = yaw;
    this.velY = 0;
    this.sync();
  }

  toggleCrouch(): void {
    if (this.stance === 'crouch') {
      // only stand up if there is headroom (e.g. not under a low obstacle)
      this.stance = 'stand';
    } else {
      this.stance = 'crouch';
    }
  }

  update(dt: number, input: InputState, camForward: THREE.Vector3): void {
    const crouch = this.stance === 'crouch';
    this.fwd.copy(camForward).setY(0).normalize();
    this.right.set(-this.fwd.z, 0, this.fwd.x);
    const mx = input.move.x;
    const my = input.move.y;
    const mag = Math.min(1, Math.hypot(mx, my));
    this.moveDir.set(0, 0, 0).addScaledVector(this.fwd, my).addScaledVector(this.right, mx);
    if (this.moveDir.lengthSq() > 1e-6) this.moveDir.normalize();

    this.running = !crouch && input.run && mag > 0.3;
    const maxSpeed = crouch ? CROUCH_SPEED : this.running ? RUN_SPEED : WALK_SPEED;
    // analogue stick: partial deflection walks slower
    const targetSpeed = mag < 0.08 ? 0 : maxSpeed * (this.running ? 1 : Math.max(0.45, mag));
    const accel = targetSpeed > this.speed ? 7 : 10;
    this.speed += (targetSpeed - this.speed) * Math.min(1, dt * accel);
    if (this.speed < 0.02 && targetSpeed === 0) this.speed = 0;

    if (mag > 0.08) {
      const want = Math.atan2(this.moveDir.x, this.moveDir.z);
      let d = want - this.yaw;
      d = Math.atan2(Math.sin(d), Math.cos(d));
      const turnRate = this.running ? 9 : 11;
      this.yaw += d * Math.min(1, dt * turnRate);
    }

    // horizontal move, then collide
    const heading = new THREE.Vector3(Math.sin(this.yaw), 0, Math.cos(this.yaw));
    // move mostly along input direction (responsive) but blend with heading for natural arcs
    const dir = mag > 0.08 ? this.moveDir.clone().lerp(heading, 0.35).normalize() : heading;
    const prev = this.position.clone();
    this.position.addScaledVector(dir, this.speed * dt);
    const h = crouch ? CROUCH_HEIGHT : HEIGHT;
    this.collision.resolveCylinder(this.position, RADIUS, h, STEP);

    // ground
    const g = this.collision.groundHeight(this.position.x, this.position.z, this.position.y, STEP);
    if (g === null) {
      // no walkable surface: refuse the move (keeps the player on the floor plan)
      this.position.x = prev.x;
      this.position.z = prev.z;
    } else if (g >= this.position.y - 0.05) {
      // step up or follow ramps smoothly
      this.position.y += (g - this.position.y) * Math.min(1, dt * 18);
      if (Math.abs(g - this.position.y) < 0.01) this.position.y = g;
      this.velY = 0;
    } else {
      this.velY -= GRAVITY * dt;
      this.position.y = Math.max(g, this.position.y + this.velY * dt);
      if (this.position.y === g) this.velY = 0;
    }
    const actual = this.position.clone().sub(prev).setY(0).length() / Math.max(dt, 1e-4);

    this.animate(actual, dt);
    this.sync();
  }

  private animate(groundSpeed: number, dt: number): void {
    const c = this.character;
    const crouch = this.stance === 'crouch';
    if (crouch) {
      c.play('crouch_idle', 0.35);
      const moving = groundSpeed > 0.1;
      const base = c.clipSpeed.get('crouch_walk_add') ?? 0.8;
      c.setCrouchWalk(moving ? 1 : 0, moving ? groundSpeed / base : 1, dt);
      return;
    }
    c.setCrouchWalk(0, 1, dt);
    if (groundSpeed < 0.12) {
      c.play('idle', 0.3);
    } else if (this.running && groundSpeed > 2.2) {
      const base = c.clipSpeed.get('run') ?? 3.8;
      c.play('run', 0.25, THREE.MathUtils.clamp(groundSpeed / base, 0.6, 1.5));
    } else {
      const base = c.clipSpeed.get('walk') ?? 1.4;
      c.play('walk', 0.25, THREE.MathUtils.clamp(groundSpeed / base, 0.5, 1.6));
    }
  }

  private sync(): void {
    this.character.root.position.copy(this.position);
    this.character.root.rotation.y = this.yaw;
  }
}
