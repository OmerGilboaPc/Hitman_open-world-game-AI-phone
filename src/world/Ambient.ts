import * as THREE from 'three';
import type { Character } from '../characters/Character';
import type { CollisionWorld, Disc } from './Collision';
import type { DoorSystem, Opener } from './Doors';

/**
 * Ambient hotel life (phase 3): lightweight behaviours for the NPC population. This is *not* the
 * stealth AI (no perception, suspicion or investigation): people simply go about their work.
 *
 * Behaviours (authored per NPC in the level build, see tools/blender/hotel/*.py):
 * - `idle`  : stand / sit in place, switching between a set of idle performances at random
 *             intervals (so neighbours never loop the same clip in sync).
 * - `route` : walk a list of points, pausing at each with its own performances and facing
 *             (waiters doing rounds, a guard's patrol, housekeeping, a porter, guests strolling).
 *             Doors on the way are opened by walking up to them; the NPC waits until the door is
 *             open, pauses if the player stands in its way, and is a solid body for the player.
 *
 * Cost control: behaviour logic is a few vector ops per NPC; NPCs in zones the camera cannot see
 * tick at 4 Hz (and the game skips their skinning and animation).
 */

export interface RoutePoint {
  p: [number, number, number];
  /** pause range at this point (s) */
  wait?: [number, number];
  /** performances while paused (cycled) */
  anims?: string[];
  /** facing while paused (manifest rotY convention) */
  face?: number;
  /** a door between this point and the next: wait here until it is open */
  door?: string;
}

export type Behavior =
  | { type: 'idle'; anims?: string[]; hold?: [number, number] }
  | { type: 'route'; points: RoutePoint[]; walk?: string; speed?: number; loop?: boolean; start?: number };

/** Default idle variations for a base performance (so authored NPCs vary automatically). */
export const IDLE_SETS: Record<string, string[]> = {
  idle: ['idle', 'idle_b', 'idle_look', 'idle_c'],
  idle_b: ['idle_b', 'idle', 'idle_look_b'],
  idle_look: ['idle_look', 'idle', 'idle_look_b', 'idle_b'],
  wait: ['wait', 'wait_b', 'idle_look'],
  talk: ['talk', 'idle_b', 'talk_b', 'idle', 'talk_relaxed'],
  phone: ['phone', 'text', 'idle_look'],
  sit_table: ['sit_table', 'sit_table_look', 'sit_table', 'sit_table_think'],
  sit_idle: ['sit_idle', 'sit_look', 'sit_relaxed'],
  drink: ['drink', 'drinking', 'drink', 'idle_look'],
  documents: ['documents', 'clipboard', 'documents', 'idle_b'],
  newspaper: ['newspaper'],
};

/** Seated performances can only switch among seated clips (and so on). */
function family(a: string): string {
  if (a.startsWith('sit_table')) return 'sit_table';
  if (a.startsWith('sit')) return 'sit';
  return 'stand';
}

export interface AmbientHost {
  collision: CollisionWorld;
  doors: DoorSystem;
  /** manifest rotY -> character root yaw */
  yawOffset: number;
  zoneAt: (p: THREE.Vector3, prev: string | null) => string | null;
}

const NPC_RADIUS = 0.28;
const TURN_RATE = 5.5;
const ARRIVE = 0.12;

let seed = 1;
function rnd(): number {
  // deterministic per session order, varied per NPC
  seed = (seed * 16807) % 2147483647;
  return (seed - 1) / 2147483646;
}
const range = (r: [number, number]) => r[0] + (r[1] - r[0]) * rnd();

export class AmbientNpc {
  readonly position = new THREE.Vector3();
  yaw = 0;
  zone: string | null;
  /** Walking (or waiting at a door on its way): solid while moving. */
  walking = false;
  /** The door this NPC is on its way through (it opens that door only, so people walking past
   * a doorway do not set it swinging). */
  doorTarget: string | null = null;
  readonly disc: Disc;
  private state: 'hold' | 'walk' | 'door' = 'hold';
  private holdT = 0;
  private animT = 0;
  private anims: string[];
  private animIdx = 0;
  private idx = 0;
  private faceYaw: number | null = null;
  private blockedT = 0;
  private zoneT = 0;
  private hold: [number, number];
  private walkClip: string;
  private walkSpeed: number;

  constructor(
    readonly id: string,
    readonly character: Character,
    readonly behavior: Behavior,
    baseAnim: string,
    zone: string,
    private host: AmbientHost,
  ) {
    this.zone = zone;
    this.position.copy(character.root.position);
    this.yaw = character.root.rotation.y;
    seed = (seed + hash(id)) % 2147483646 || 1;
    const set = behavior.type === 'idle' && behavior.anims?.length ? behavior.anims : IDLE_SETS[baseAnim] ?? [baseAnim];
    this.anims = set.filter((a) => character.has(a) && family(a) === family(baseAnim));
    if (!this.anims.length) this.anims = [character.has(baseAnim) ? baseAnim : 'idle'];
    this.hold = behavior.type === 'idle' && behavior.hold ? behavior.hold : [7, 18];
    this.walkClip = behavior.type === 'route' && behavior.walk && character.has(behavior.walk) ? behavior.walk : 'walk';
    const natural = character.clipSpeed.get(this.walkClip) ?? 1.3;
    this.walkSpeed = behavior.type === 'route' && behavior.speed ? behavior.speed : natural;
    this.disc = { x: this.position.x, y: this.position.y, z: this.position.z, r: NPC_RADIUS, h: 1.7, active: true };
    host.collision.discs.push(this.disc);

    // start somewhere in the performance so neighbours are out of phase
    this.animIdx = Math.floor(rnd() * this.anims.length);
    const first = this.anims[this.animIdx] ?? baseAnim;
    character.play(first, 0, 1, false, rnd() * 20);
    this.holdT = range(this.hold) * (0.3 + rnd() * 0.7);
    if (behavior.type === 'route' && behavior.points.length) {
      this.idx = (behavior.start ?? 0) % behavior.points.length;
      this.beginHold(behavior.points[this.idx], true);
    }
  }

  /** Opener record for the door system (only while walking). */
  opener(out: Opener): Opener {
    out.x = this.position.x;
    out.y = this.position.y;
    out.z = this.position.z;
    out.r = NPC_RADIUS;
    out.only = this.doorTarget ?? '-'; // '-': opens no door
    return out;
  }

  private beginHold(pt: RoutePoint, initial = false): void {
    this.state = 'hold';
    this.walking = false;
    this.doorTarget = null;
    this.holdT = range(pt.wait ?? [2, 5]) * (initial ? rnd() : 1);
    const set = (pt.anims ?? ['idle']).filter((a) => this.character.has(a));
    this.anims = set.length ? set : ['idle'];
    this.animIdx = 0;
    this.animT = 0;
    this.faceYaw = pt.face !== undefined ? pt.face + this.host.yawOffset : null;
    this.character.play(this.anims[0], 0.45);
  }

  update(dt: number, player: THREE.Vector3): void {
    const b = this.behavior;
    if (b.type === 'idle') {
      this.holdT -= dt;
      if (this.holdT <= 0 && this.anims.length > 1) {
        this.animIdx = (this.animIdx + 1 + Math.floor(rnd() * (this.anims.length - 1))) % this.anims.length;
        this.character.play(this.anims[this.animIdx], 0.8);
        this.holdT = range(this.hold);
      }
      return;
    }
    const pts = b.points;
    if (this.state === 'hold') {
      this.holdT -= dt;
      this.animT += dt;
      if (this.anims.length > 1 && this.animT > 6 + rnd() * 6) {
        this.animT = 0;
        this.animIdx = (this.animIdx + 1) % this.anims.length;
        this.character.play(this.anims[this.animIdx], 0.7);
      }
      if (this.faceYaw !== null) this.turnToward(this.faceYaw, dt, 3);
      if (this.holdT <= 0) {
        const pt = pts[this.idx];
        if (b.loop === false && this.idx === pts.length - 1) return;
        this.state = pt.door ? 'door' : 'walk';
        this.walking = true;
        this.doorTarget = pt.door ?? null;
        this.idx = (this.idx + 1) % pts.length;
        if (this.state === 'walk') this.character.play(this.walkClip, 0.35, 1, false, rnd());
      }
      return;
    }
    if (this.state === 'door') {
      // walk up to the door's trigger, then wait for it to be open
      const prevPt = pts[(this.idx - 1 + pts.length) % pts.length];
      const doorId = prevPt.door!;
      if (this.host.doors.isPassable(doorId)) {
        this.state = 'walk';
        this.character.play(this.walkClip, 0.3);
      } else {
        this.character.play('idle', 0.3);
        const t = pts[this.idx].p;
        this.turnToward(Math.atan2(t[0] - this.position.x, t[2] - this.position.z), dt, TURN_RATE);
      }
      return;
    }
    // walk toward the current point
    const t = pts[this.idx].p;
    const dx = t[0] - this.position.x;
    const dz = t[2] - this.position.z;
    const dist = Math.hypot(dx, dz);
    if (dist < ARRIVE) {
      this.position.x = t[0];
      this.position.z = t[2];
      this.beginHold(pts[this.idx]);
      this.sync();
      return;
    }
    const want = Math.atan2(dx, dz);
    const diff = this.turnToward(want, dt, TURN_RATE);
    // somebody in the way? (the player): pause politely, then carry on
    const px = player.x - this.position.x;
    const pz = player.z - this.position.z;
    const pd = Math.hypot(px, pz);
    const ahead = pd < 0.95 && Math.abs(player.y - this.position.y) < 1.2 && (px * dx + pz * dz) / (pd * dist + 1e-6) > 0.5;
    if (ahead && this.blockedT < 2.5) {
      this.blockedT += dt;
      this.character.play('idle', 0.3);
      return;
    }
    if (!ahead) this.blockedT = 0;
    // slow into sharp turns, ease into the final metre
    const speed = this.walkSpeed * Math.max(0.15, Math.cos(Math.min(Math.abs(diff), 1.4))) * Math.min(1, 0.45 + dist);
    const step = Math.min(dist, speed * dt);
    this.position.x += (dx / dist) * step;
    this.position.z += (dz / dist) * step;
    const g = this.host.collision.groundHeight(this.position.x, this.position.z, this.position.y, 0.45);
    if (g !== null) this.position.y += (g - this.position.y) * Math.min(1, dt * 12);
    const natural = this.character.clipSpeed.get(this.walkClip) ?? 1.3;
    this.character.play(this.walkClip, 0.3, THREE.MathUtils.clamp(speed / natural, 0.4, 1.4));
    this.character.setTimeScale(THREE.MathUtils.clamp(speed / natural, 0.4, 1.4));
    this.sync();
    this.zoneT -= dt;
    if (this.zoneT <= 0) {
      this.zoneT = 0.4;
      this.zone = this.host.zoneAt(this.position, this.zone) ?? this.zone;
    }
  }

  /** Turn toward a yaw; returns the remaining difference. */
  private turnToward(want: number, dt: number, rate: number): number {
    let d = want - this.yaw;
    d = Math.atan2(Math.sin(d), Math.cos(d));
    this.yaw += d * Math.min(1, dt * rate);
    this.character.root.rotation.y = this.yaw;
    return d;
  }

  private sync(): void {
    this.character.root.position.copy(this.position);
    this.character.root.rotation.y = this.yaw;
    this.disc.x = this.position.x;
    this.disc.y = this.position.y;
    this.disc.z = this.position.z;
  }
}

function hash(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return Math.abs(h) % 100000;
}
