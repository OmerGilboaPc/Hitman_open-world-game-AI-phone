import * as THREE from 'three';
import type { InputState } from '../core/Input';
import type { CollisionWorld } from '../world/Collision';
import type { Character } from './Character';

export type Stance = 'stand' | 'crouch';
/** Vertical state: on the ground, crouching for take-off, or in the air. */
export type AirState = 'ground' | 'takeoff' | 'air';

const WALK_SPEED = 1.45;
const RUN_SPEED = 3.9;
const CROUCH_SPEED = 0.85;
export const RADIUS = 0.3;
export const HEIGHT = 1.8;
export const CROUCH_HEIGHT = 1.15;
const STEP = 0.42;

/** Jump tuning: ~0.46 m apex, ~0.43 s in the air. Snappier than real gravity so it is not floaty. */
export const GRAVITY = 20;
export const JUMP_SPEED = 4.3;
/** Standing/walking jumps crouch briefly first; running jumps leave immediately. */
const TAKEOFF_DELAY = 0.07;
/** After landing, a short recovery before the next jump (no bunny hopping). */
const LAND_RECOVERY = 0.18;
/** Horizontal steering in the air (fraction of ground acceleration). */
const AIR_ACCEL = 2.2;
/** Maximum fall speed. */
const TERMINAL = 18;

/**
 * Third-person player controller: camera-relative movement, smooth turning, walk / run / crouch /
 * jump, collision with the level (walls, furniture, door leaves, people), ground following on
 * stairs and the mezzanine, landing on low furniture, head bumps, and animation selection with
 * playback rates synced to the actual ground speed (no foot sliding).
 */
export class Player {
  readonly position = new THREE.Vector3();
  /** Where the player is trying to go (input direction x target speed), even if blocked. */
  readonly intent = new THREE.Vector3();
  yaw = 0;
  stance: Stance = 'stand';
  /** Horizontal speed (m/s). */
  speed = 0;
  running = false;
  air: AirState = 'ground';
  /** Seconds since the last landing (for recovery and animation). */
  sinceLand = 10;
  /** Last landing impact speed (m/s), for sound. */
  lastImpact = 0;
  /** Lowest ceiling above a point (absolute height); supplied by the level. */
  ceilingAt: (p: THREE.Vector3) => number = () => Infinity;
  /** Lets the level hold a step back (a door still swinging open toward the player). */
  holdStep: (prevX: number, prevZ: number, p: THREE.Vector3, r: number, dt: number) => boolean = () => false;
  /** Events for audio: footstep (left/right), jump, land. */
  onEvent: (e: 'jump' | 'land' | 'step', strength: number) => void = () => undefined;

  private velY = 0;
  private vel = new THREE.Vector3();
  private takeoffT = 0;
  private stanceT = 10;
  private moveDir = new THREE.Vector3();
  private fwd = new THREE.Vector3();
  private right = new THREE.Vector3();
  private prev = new THREE.Vector3();
  private stepPhase = 0;

  constructor(readonly character: Character, private collision: CollisionWorld) {
    character.play('idle', 0);
  }

  get grounded(): boolean {
    return this.air !== 'air';
  }

  teleport(p: THREE.Vector3, yaw: number): void {
    this.position.copy(p);
    // land on the walkable surface at the destination (a point on a stair is above the given floor)
    const g = this.collision.groundHeight(p.x, p.z, p.y, 1.2);
    if (g !== null) this.position.y = g;
    this.yaw = yaw;
    this.velY = 0;
    this.vel.set(0, 0, 0);
    this.speed = 0;
    this.air = 'ground';
    this.sync();
  }

  /** Free space above the player for standing up / jumping? */
  private headroom(extra: number): boolean {
    const p = this.position;
    const top = p.y + HEIGHT + extra;
    if (this.ceilingAt(p) < top) return false;
    const box = this.collision.overheadAt(p.x, p.z, RADIUS * 0.9, p.y, top);
    return box === null || box >= top;
  }

  toggleCrouch(): boolean {
    if (this.air !== 'ground') return false;
    if (this.stance === 'crouch') {
      // only stand up where there is headroom (e.g. not under a table)
      if (!this.headroom(0)) return false;
      this.stance = 'stand';
    } else {
      this.stance = 'crouch';
    }
    this.stanceT = 0;
    return true;
  }

  /** Jump request. Crouched: stand up instead (a deliberate stance change, no crouch-jump). */
  jump(): boolean {
    if (this.air !== 'ground' || this.sinceLand < LAND_RECOVERY) return false;
    if (this.stance === 'crouch') return this.toggleCrouch();
    if (this.stanceT < 0.25) return false;
    if (!this.headroom(0.25)) return false;
    if (this.speed > 2.4) {
      this.launch();
    } else {
      this.air = 'takeoff';
      this.takeoffT = 0;
    }
    return true;
  }

  private launch(): void {
    this.air = 'air';
    this.velY = JUMP_SPEED;
    // keep the running/walking momentum
    const heading = new THREE.Vector3(Math.sin(this.yaw), 0, Math.cos(this.yaw));
    if (this.vel.lengthSq() < 1e-4) this.vel.copy(heading).multiplyScalar(this.speed);
    this.onEvent('jump', this.speed / RUN_SPEED);
  }

  update(dt: number, input: InputState, camForward: THREE.Vector3): void {
    const crouch = this.stance === 'crouch';
    this.stanceT += dt;
    this.sinceLand += dt;
    this.fwd.copy(camForward).setY(0).normalize();
    this.right.set(-this.fwd.z, 0, this.fwd.x);
    const mx = input.move.x;
    const my = input.move.y;
    const mag = Math.min(1, Math.hypot(mx, my));
    this.moveDir.set(0, 0, 0).addScaledVector(this.fwd, my).addScaledVector(this.right, mx);
    if (this.moveDir.lengthSq() > 1e-6) this.moveDir.normalize();

    if (this.air !== 'air') this.running = !crouch && input.run && mag > 0.3;
    const maxSpeed = crouch ? CROUCH_SPEED : this.running ? RUN_SPEED : WALK_SPEED;
    // analogue stick: partial deflection walks slower
    let targetSpeed = mag < 0.08 ? 0 : maxSpeed * (this.running ? 1 : Math.max(0.45, mag));
    // crouching down / standing up and the take-off crouch slow you briefly
    if (this.stanceT < 0.3) targetSpeed *= 0.6;
    if (this.air === 'takeoff') targetSpeed = this.speed;
    this.intent.copy(this.moveDir).multiplyScalar(mag > 0.08 ? targetSpeed : 0);

    if (mag > 0.08) {
      const want = Math.atan2(this.moveDir.x, this.moveDir.z);
      let d = want - this.yaw;
      d = Math.atan2(Math.sin(d), Math.cos(d));
      const turnRate = this.air === 'air' ? 3 : this.running ? 9 : 11;
      this.yaw += d * Math.min(1, dt * turnRate);
    }

    const heading = new THREE.Vector3(Math.sin(this.yaw), 0, Math.cos(this.yaw));
    this.prev.copy(this.position);
    if (this.air === 'air') {
      // momentum with light steering
      const want = (mag > 0.08 ? this.moveDir : this.vel.clone().normalize()).clone().multiplyScalar(
        mag > 0.08 ? Math.max(targetSpeed, Math.min(this.speed, RUN_SPEED)) : this.speed,
      );
      this.vel.lerp(want, Math.min(1, dt * AIR_ACCEL));
      this.speed = this.vel.length();
    } else {
      const accel = targetSpeed > this.speed ? 7 : 10;
      this.speed += (targetSpeed - this.speed) * Math.min(1, dt * accel);
      if (this.speed < 0.02 && targetSpeed === 0) this.speed = 0;
      // move mostly along input direction (responsive) but blend with heading for natural arcs
      const dir = mag > 0.08 ? this.moveDir.clone().lerp(heading, 0.35).normalize() : heading;
      this.vel.copy(dir).multiplyScalar(this.speed);
    }
    this.position.addScaledVector(this.vel, dt);

    // take-off: a brief crouch, then leave the ground
    if (this.air === 'takeoff') {
      this.takeoffT += dt;
      if (this.takeoffT >= TAKEOFF_DELAY) this.launch();
    }

    const h = crouch ? CROUCH_HEIGHT : HEIGHT;
    // airborne: furniture is solid all the way down (no stepping onto it mid-air)
    const stepAllow = this.air === 'air' ? 0.05 : STEP;
    this.collision.resolveCylinder(this.position, RADIUS, h, stepAllow);

    if (this.air === 'air') this.airborne(dt);
    else {
      if (this.holdStep(this.prev.x, this.prev.z, this.position, RADIUS, dt)) this.collision.resolveCylinder(this.position, RADIUS, h, stepAllow);
      this.grounding(dt);
    }

    const actual = this.position.clone().sub(this.prev).setY(0).length() / Math.max(dt, 1e-4);
    if (this.air !== 'air') {
      // stop sliding along walls at full animation speed
      this.speed = Math.min(this.speed, actual + 0.3);
    }
    this.animate(actual, dt);
    this.footsteps(actual, dt);
    this.sync();
  }

  /** Ground following while walking (stairs, ramps, steps), falling off edges. */
  private grounding(dt: number): void {
    const p = this.position;
    let g = this.collision.groundHeight(p.x, p.z, p.y, STEP);
    // standing on furniture we jumped onto
    const top = this.collision.topSurface(p.x, p.z, p.y, RADIUS, 0.08);
    if (top !== null && (g === null || top > g)) g = top;
    if (g === null) {
      // no walkable surface: refuse the move (keeps the player on the floor plan)
      p.x = this.prev.x;
      p.z = this.prev.z;
      return;
    }
    if (g >= p.y - 0.05) {
      // step up or follow ramps smoothly
      p.y += (g - p.y) * Math.min(1, dt * 18);
      if (Math.abs(g - p.y) < 0.01) p.y = g;
      this.velY = 0;
    } else if (g < p.y - 0.3) {
      // walked off an edge (a table top, the mezzanine stair side...): fall
      this.air = 'air';
      this.velY = 0;
    } else {
      this.velY -= GRAVITY * dt;
      p.y = Math.max(g, p.y + this.velY * dt);
      if (p.y === g) this.velY = 0;
    }
  }

  private airborne(dt: number): void {
    const p = this.position;
    this.velY = Math.max(-TERMINAL, this.velY - GRAVITY * dt);
    const ny = p.y + this.velY * dt;
    // head bumps: ceilings and anything overhead (stair soffits, door heads...)
    if (this.velY > 0) {
      const ceil = Math.min(this.ceilingAt(p), this.collision.overheadAt(p.x, p.z, RADIUS * 0.9, p.y, ny + HEIGHT) ?? Infinity);
      if (ny + HEIGHT > ceil - 0.02) {
        p.y = Math.max(p.y, ceil - 0.02 - HEIGHT);
        this.velY = 0;
        return;
      }
    }
    // landing: floors, stairs, or the top of low furniture
    let g = this.collision.groundHeight(p.x, p.z, Math.max(p.y, ny), 0.05);
    const top = this.collision.topSurface(p.x, p.z, Math.max(p.y, ny), RADIUS, 0.05);
    if (top !== null && (g === null || top > g)) g = top;
    if (g === null) {
      // off the floor plan: stay over the last valid floor
      p.x = this.prev.x;
      p.z = this.prev.z;
      g = this.collision.groundHeight(p.x, p.z, Math.max(p.y, ny), 0.05);
    }
    if (g !== null && ny <= g && this.velY <= 0) {
      p.y = g;
      this.lastImpact = -this.velY;
      this.velY = 0;
      this.air = 'ground';
      this.sinceLand = 0;
      // landing bleeds off some speed
      this.speed *= this.running ? 0.85 : 0.5;
      this.onEvent('land', Math.min(1, this.lastImpact / 6));
      return;
    }
    p.y = ny;
  }

  /** Time until the feet reach the ground at the current fall speed (for the landing pose). */
  private timeToGround(): number {
    const p = this.position;
    const g = this.collision.groundHeight(p.x, p.z, p.y, 0.05) ?? p.y - 10;
    const d = p.y - g;
    if (this.velY > 0) return Infinity;
    const v = -this.velY;
    // d = v t + g t^2 / 2
    return (-v + Math.sqrt(v * v + 2 * GRAVITY * Math.max(0, d))) / GRAVITY;
  }

  private animate(groundSpeed: number, _dt: number): void {
    const c = this.character;
    const crouch = this.stance === 'crouch';

    if (this.air === 'takeoff') {
      c.play('jump_takeoff', 0.06, 1, true);
      return;
    }
    if (this.air === 'air') {
      if (c.currentName === 'jump_takeoff' && c.remaining() > 0.02) return;
      if (this.velY < 0 && this.timeToGround() < 0.14) c.play('jump_fall', 0.12, 1, true);
      else if (c.currentName !== 'jump_fall') c.play(this.running ? 'jump_air_run' : 'jump_air', 0.16, 1, true);
      return;
    }
    // landing absorb (skipped into locomotion when moving fast)
    if (this.sinceLand < 0.45 && (c.currentName === 'jump_fall' || c.currentName.startsWith('jump_'))) {
      const runLand = groundSpeed > 2.2;
      const name = runLand ? 'jump_land_run' : 'jump_land';
      if (c.currentName !== 'jump_land' && c.currentName !== 'jump_land_run') {
        c.play(name, 0.05, 1, true);
        return;
      }
      if (c.remaining() > (groundSpeed > 0.3 ? 0.18 : 0.05)) return;
    }

    if (crouch) {
      const moving = groundSpeed > 0.1;
      if (this.stanceT < 0.55 && !moving && c.has('crouch_enter')) {
        c.play('crouch_enter', 0.12, 2.6, true);
        if (c.remaining() > 0.08) return;
      }
      if (moving) {
        const base = c.clipSpeed.get('crouch_walk') ?? 0.7;
        c.play('crouch_walk', 0.28, THREE.MathUtils.clamp(groundSpeed / base, 0.5, 1.7));
      } else {
        c.play('crouch_idle', 0.3);
      }
      return;
    }
    if (this.stanceT < 0.55 && groundSpeed < 0.1 && c.has('crouch_exit') &&
        (c.currentName === 'crouch_idle' || c.currentName === 'crouch_enter' || c.currentName === 'crouch_exit')) {
      c.play('crouch_exit', 0.12, 2.4, true);
      if (c.remaining() > 0.08) return;
    }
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

  /** Footstep events from the locomotion cycle (two steps per clip loop). */
  private footsteps(groundSpeed: number, _dt: number): void {
    const c = this.character;
    if (this.air === 'air' || groundSpeed < 0.25) {
      this.stepPhase = c.phase();
      return;
    }
    const n = c.currentName;
    if (n !== 'walk' && n !== 'run' && n !== 'crouch_walk') return;
    const ph = c.phase();
    const prevHalf = Math.floor(this.stepPhase * 2);
    const half = Math.floor(ph * 2);
    if (half !== prevHalf) {
      const s = n === 'run' ? 1 : n === 'crouch_walk' ? 0.25 : 0.55;
      this.onEvent('step', s);
    }
    this.stepPhase = ph;
  }

  private sync(): void {
    this.character.root.position.copy(this.position);
    this.character.root.rotation.y = this.yaw;
  }
}
