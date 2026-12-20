import * as THREE from 'three';
import type { Character } from '../characters/Character';
import type { CollisionWorld, Disc } from '../world/Collision';
import type { DoorSystem, Opener } from '../world/Doors';
import type { NavGrid, NavPath } from './NavGrid';
import { steer, type CrowdBody } from './Crowd';
import { NpcAnimator, SIT_TIME } from './NpcAnimator';
import { nextActivity, type Activity, type GameClock, type Plan, type Reservations, type Spot } from './Schedule';

/**
 * A hotel NPC (Milestone 3): schedule-driven, nav-grid pathing, crowd avoidance, animation state
 * machine. Still no perception or stealth reactions (Milestone 4).
 *
 *   act ──duration──▶ leave (stand up) ──▶ move (path, avoid, doors) ──▶ arrive (sit / face) ──▶ act
 */
export interface NpcHost {
  collision: CollisionWorld;
  doors: DoorSystem;
  nav: NavGrid;
  /** manifest door index -> id */
  doorId: (i: number) => string;
  /** manifest rotY -> character root yaw */
  yawOffset: number;
  zoneAt: (p: THREE.Vector3, prev: string | null) => string | null;
  bodies: CrowdBody[];
  spots: Spot[];
  reservations: Reservations;
  clock: GameClock;
  /** can an NPC go there now (its zone streamed in) */
  usable: (s: Spot) => boolean;
}

export const NPC_RADIUS = 0.28;
const TURN = 6;
const DOOR_WAIT = 1.7;

let seed = 1;
function rnd(): number {
  seed = (seed * 16807) % 2147483647;
  return (seed - 1) / 2147483646;
}
const range = (r: [number, number]) => r[0] + (r[1] - r[0]) * rnd();

type Phase = 'act' | 'leave' | 'move' | 'arrive';

export class Npc {
  readonly position = new THREE.Vector3();
  yaw = 0;
  zone: string | null;
  walking = false;
  doorTarget: string | null = null;
  readonly disc: Disc;
  readonly body: CrowdBody;
  readonly anim: NpcAnimator;
  phase: Phase = 'act';
  activity: Activity;
  /** diagnostics */
  stuckCount = 0;
  arrivals = 0;
  private timer = 0;
  private path: NavPath | null = null;
  private wp = 0;
  private from = new THREE.Vector3();
  private seatFrom = new THREE.Vector3();
  private progressT = 0;
  private progressAt = new THREE.Vector3();
  private zoneT = 0;
  private steerOut = { vx: 0, vz: 0 };
  private speed: number;
  private walkClip: string;

  constructor(
    readonly id: string,
    readonly character: Character,
    readonly plan: Plan,
    zone: string,
    private host: NpcHost,
    walkClip = 'walk',
  ) {
    this.zone = zone;
    seed = (seed + hash(id)) % 2147483646 || 1;
    this.position.copy(character.root.position);
    this.yaw = character.root.rotation.y;
    this.walkClip = character.has(walkClip) ? walkClip : 'walk';
    this.speed = Math.min(1.35, character.clipSpeed.get(this.walkClip) ?? 1.25);
    this.disc = { x: this.position.x, y: this.position.y, z: this.position.z, r: NPC_RADIUS, h: 1.7, active: true };
    host.collision.discs.push(this.disc);
    this.body = { x: this.position.x, z: this.position.z, vx: 0, vz: 0, r: NPC_RADIUS, y: this.position.y };
    host.bodies.push(this.body);
    this.anim = new NpcAnimator(character, rnd);
    this.activity = plan.kind === 'cycle' ? plan.steps[plan.index] : plan.home;
    host.reservations.claim(this.activity.spot, id);
    this.anim.perform(this.activity.anims, 0, true);
    this.timer = range(this.activity.duration) * (0.2 + 0.8 * rnd());
  }

  opener(out: Opener): Opener {
    out.x = this.position.x;
    out.y = this.position.y;
    out.z = this.position.z;
    out.r = NPC_RADIUS;
    out.only = this.doorTarget ?? '-';
    out.vx = out.vz = out.fx = out.fz = undefined;
    return out;
  }

  get seated(): boolean {
    return this.activity.spot.pose !== 'stand' && (this.phase === 'act' || this.phase === 'arrive');
  }

  update(dt: number, _player?: unknown): void {
    this.anim.update(dt);
    switch (this.phase) {
      case 'act':
        this.timer -= dt;
        if (this.activity.spot.pose === 'stand' && Number.isFinite(this.activity.spot.rotY))
          this.turnToward(this.activity.spot.rotY + this.host.yawOffset, dt, 3);
        if (this.timer <= 0) this.depart();
        break;
      case 'leave': {
        const k = Math.min(1, this.anim.t / SIT_TIME);
        this.position.lerpVectors(this.seatFrom, this.from, k);
        if (k >= 1) this.startMove();
        break;
      }
      case 'move':
        this.move(dt);
        break;
      case 'arrive': {
        const s = this.activity.spot;
        const k = Math.min(1, this.anim.t / SIT_TIME);
        this.position.set(
          this.from.x + (s.x - this.from.x) * k,
          this.from.y + (s.y - this.from.y) * k,
          this.from.z + (s.z - this.from.z) * k,
        );
        this.turnToward(s.rotY + this.host.yawOffset, dt, 8);
        if (k >= 1) this.settle();
        break;
      }
    }
    this.sync();
    this.zoneT -= dt;
    if (this.zoneT <= 0) {
      this.zoneT = 0.4;
      this.zone = this.host.zoneAt(this.position, this.zone) ?? this.zone;
    }
  }

  /** Leave the current activity for the next one. */
  private depart(): void {
    const prev = this.activity;
    const next = nextActivity(this.plan, this.id, this.host.spots, this.host.reservations, this.host.clock, rnd, this.host.usable, prev);
    if (next === prev) {
      // staying: just a new variation and duration
      this.timer = range(prev.duration);
      return;
    }
    this.host.reservations.release(prev.spot, this.id);
    this.activity = next;
    this.doorTarget = prev.door ?? null;
    if (prev.spot.pose !== 'stand') {
      // stand up and step out to the nav grid
      const n = this.host.nav.nearest(this.position.x, this.position.y, this.position.z, 1.6);
      this.seatFrom.copy(this.position);
      if (n >= 0) this.from.set(this.host.nav.x[n], this.host.nav.y[n], this.host.nav.z[n]);
      else this.from.copy(this.position);
      this.phase = 'leave';
      this.anim.standUp();
      return;
    }
    this.startMove();
  }

  private startMove(): void {
    this.phase = 'move';
    this.walking = true;
    this.stuckCount = 0;
    this.progressT = 0;
    this.progressAt.copy(this.position);
    if (!this.repath()) this.settleInPlace();
  }

  private repath(): boolean {
    const nav = this.host.nav;
    const s = this.activity.spot;
    const a = nav.nearest(this.position.x, this.position.y, this.position.z, 1.6);
    const b = nav.nearest(s.x, s.y, s.z, 1.6);
    this.path = nav.path(a, b);
    this.wp = 0;
    return !!this.path;
  }

  private move(dt: number): void {
    const path = this.path;
    if (!path) return this.settleInPlace();
    const nav = this.host.nav;
    const s = this.activity.spot;
    const last = this.wp >= path.points.length - 1;
    const w = last && s.pose === 'stand' ? s : path.points[Math.min(this.wp, path.points.length - 1)];
    const dx = w.x - this.position.x;
    const dz = w.z - this.position.z;
    const dist = Math.hypot(dx, dz);
    if (dist < (last ? 0.14 : 0.35)) {
      if (last) return this.arrive();
      this.wp++;
      return;
    }
    // doors ahead on the path: open (by approaching) and wait until passable
    this.doorTarget = null;
    let wait = false;
    for (let k = this.wp; k < Math.min(path.points.length, this.wp + 3); k++) {
      const d = path.points[k].door;
      if (d < 0) continue;
      const id = this.host.doorId(d);
      const dd = Math.hypot(path.points[k].x - this.position.x, path.points[k].z - this.position.z);
      if (dd > 3) break;
      this.doorTarget = id;
      if (dd < DOOR_WAIT && !this.host.doors.isPassable(id)) wait = true;
      break;
    }
    let speed = this.speed * Math.min(1, 0.35 + (last ? dist : 1));
    if (wait) speed = 0;
    const want = Math.atan2(dx, dz);
    const turn = this.turnToward(want, dt, TURN);
    speed *= Math.max(0.2, Math.cos(Math.min(Math.abs(turn), 1.4)));
    const px = (dx / dist) * speed;
    const pz = (dz / dist) * speed;
    const b = this.body;
    const minT = speed > 0 ? steer(b, px, pz, this.host.bodies, this.steerOut) : Infinity;
    let vx = speed > 0 ? this.steerOut.vx : 0;
    let vz = speed > 0 ? this.steerOut.vz : 0;
    // constrain to the grid: slide along edges
    const y = this.position.y;
    let nx = this.position.x + vx * dt;
    let nz = this.position.z + vz * dt;
    if (!nav.walkable(nx, y, nz)) {
      if (nav.walkable(nx, y, this.position.z)) nz = this.position.z;
      else if (nav.walkable(this.position.x, y, nz)) nx = this.position.x;
      else if (nav.walkable(this.position.x, y, this.position.z)) {
        nx = this.position.x;
        nz = this.position.z;
      } // else off-grid (stepping out of a seat): carry on toward the path
    }
    vx = (nx - this.position.x) / Math.max(dt, 1e-4);
    vz = (nz - this.position.z) / Math.max(dt, 1e-4);
    this.position.x = nx;
    this.position.z = nz;
    const g = this.host.collision.groundHeight(nx, nz, y, 0.45);
    if (g !== null) this.position.y += (g - this.position.y) * Math.min(1, dt * 12);
    b.vx = vx;
    b.vz = vz;
    const v = Math.hypot(vx, vz);
    if (v > 0.12) this.anim.walk(v, this.walkClip);
    else if (wait || minT < 0.6) this.anim.hesitate();
    else this.anim.walk(0.5, this.walkClip);
    // stuck detection (not while waiting for a door)
    this.progressT += dt;
    if (this.progressT > 2.5) {
      const moved = this.progressAt.distanceTo(this.position);
      this.progressT = 0;
      this.progressAt.copy(this.position);
      if (moved < 0.2 && !wait) {
        this.stuckCount++;
        if (this.stuckCount > 4) return this.settleInPlace();
        this.repath();
      } else if (moved >= 0.2) this.stuckCount = 0;
    }
  }

  private arrive(): void {
    const s = this.activity.spot;
    this.walking = false;
    this.doorTarget = null;
    this.body.vx = this.body.vz = 0;
    this.arrivals++;
    if (s.pose !== 'stand') {
      this.phase = 'arrive';
      this.from.copy(this.position);
      this.anim.sitDown(this.activity.anims);
      return;
    }
    this.settle();
  }

  private settle(): void {
    this.phase = 'act';
    this.walking = false;
    let anims = this.activity.anims;
    // a guest arriving next to somebody standing strikes up a conversation
    if (this.plan.kind === 'wander' && this.activity.spot.pose === 'stand') {
      const other = this.host.bodies.find(
        (o) => o !== this.body && Math.hypot(o.x - this.position.x, o.z - this.position.z) < 1.6 && Math.abs(o.vx) + Math.abs(o.vz) < 0.05,
      );
      if (other) {
        anims = ['talk', 'idle_b', 'talk_b', 'talk_relaxed'];
        this.yaw = Math.atan2(other.x - this.position.x, other.z - this.position.z);
      }
    }
    this.anim.perform(anims, 0.6);
    this.timer = range(this.activity.duration);
  }

  /** Could not get there: do the activity where we stand (and pick again sooner). */
  private settleInPlace(): void {
    this.host.reservations.release(this.activity.spot, this.id);
    const home = this.plan.kind === 'cycle' ? this.activity : this.plan.home;
    this.activity = { ...home, spot: { ...home.spot, x: this.position.x, y: this.position.y, z: this.position.z, pose: 'stand', id: `${this.id}:here`, rotY: NaN }, anims: ['idle', 'idle_look'], duration: [4, 8] };
    this.walking = false;
    this.doorTarget = null;
    this.body.vx = this.body.vz = 0;
    this.phase = 'act';
    this.anim.perform(this.activity.anims);
    this.timer = range(this.activity.duration);
  }

  private turnToward(want: number, dt: number, rate: number): number {
    let d = want - this.yaw;
    d = Math.atan2(Math.sin(d), Math.cos(d));
    this.yaw += d * Math.min(1, dt * rate);
    return d;
  }

  private sync(): void {
    this.character.root.position.copy(this.position);
    this.character.root.rotation.y = this.yaw;
    this.disc.x = this.body.x = this.position.x;
    this.disc.y = this.body.y = this.position.y;
    this.disc.z = this.body.z = this.position.z;
  }
}

function hash(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return Math.abs(h) % 100000;
}
