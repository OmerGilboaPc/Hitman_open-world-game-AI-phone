import * as THREE from 'three';
import type { CollisionWorld, Slab } from './Collision';

/**
 * Hotel doors.
 *
 * - Hinged doors rotate about their real hinge line (the leaf node's origin is on the hinge, on the
 *   leaf's swing-side face, so the leaf never cuts into its jamb or frame).
 * - `swing: "single"` doors open one way only, the architecturally correct way (guest rooms swing
 *   into the room, the bar's doors into the bar...). `swing: "double"` doors are double-acting
 *   (the kitchen's service doors) and open away from whoever pushes them.
 * - While a leaf is off its frame it is a physical obstacle (a thin slab in the collision world) for
 *   the player, and for the camera; it stops instead of passing through a person standing in its
 *   sweep, and never closes onto someone in the doorway.
 * - Anyone can open an unlocked automatic door: the player and walking NPCs are "openers".
 * - Sliding doors (elevator landings) are driven remotely by the elevator system.
 * - Locked doors keep their collider and only report their name.
 *
 * Each door also has one collider (kind "door") spanning its opening, enabled while it is shut.
 */

export interface DoorLeafDef {
  node: string;
  hinge?: [number, number, number];
  /** Open angle (radians, rotation about +Y; the sign gives the authored swing direction). */
  open?: number;
  slide?: [number, number, number];
  /** Closed-leaf direction from the hinge to the free edge (game XZ, unit). */
  dir?: [number, number];
  width?: number;
  thick?: number;
  height?: number;
}

export interface DoorDef {
  id: string;
  zones: [string, string];
  kind: 'swing' | 'slide';
  label: string;
  leaves: DoorLeafDef[];
  center: [number, number, number];
  radius: number;
  collider: number;
  locked?: boolean;
  auto?: boolean;
  glass?: boolean;
  /** "single": opens only toward its authored side. "double": double-acting. Default "double". */
  swing?: 'single' | 'double';
}

interface Leaf {
  def: DoorLeafDef;
  obj: THREE.Object3D | null;
  base: THREE.Vector3;
  slab: Slab | null;
}

export interface DoorState {
  def: DoorDef;
  leaves: Leaf[];
  /** 0 closed .. 1 open (eased when applied) */
  t: number;
  target: 0 | 1;
  /** +1 or -1: swing direction (fixed for single doors; away from the opener for double doors) */
  sign: number;
  /** seconds since the last opener left */
  away: number;
  /** remote open request (elevators) */
  hold: boolean;
  /** the leaf is stopped by someone in its sweep */
  blocked: boolean;
  /** direction of travel last frame: +1 opening, -1 closing, 0 at rest */
  moving: number;
}

/** Someone who can open doors (and who doors must not pass through). */
export interface Opener {
  x: number;
  y: number;
  z: number;
  r: number;
  /** if set, this person only opens that door (NPCs on a route through it) */
  only?: string | null;
  /** horizontal movement intent (m/s), when known: a closed door does not swing open toward
   *  someone on its swing side who is walking past it or standing with their back to it, only
   *  toward someone heading into it (or standing facing it) */
  vx?: number;
  vz?: number;
  /** facing direction (unit), used for intent when standing still */
  fx?: number;
  fz?: number;
}

export type DoorEvent = 'open' | 'close' | 'latch';

/** Seconds for a full swing. Door closers bring a leaf back more slowly than it is pushed open. */
export const OPEN_TIME = 0.85;
export const CLOSE_TIME = 1.15;
const SLIDE_SPEED = 1.25;
/** How long a door waits after the last opener left before closing. */
const CLOSE_DELAY = 0.8;

/**
 * Swing sign that opens a leaf away from a person standing at (px, pz).
 * hinge/center: door hinge and door centre (game XZ); open: authored open angle (radians, +Y).
 */
export function swingSignAwayFrom(
  hinge: [number, number], center: [number, number], open: number, px: number, pz: number,
): number {
  const dx = center[0] - hinge[0];
  const dz = center[1] - hinge[1];
  // door plane normal (XZ)
  const nx = -dz;
  const nz = dx;
  // leaf direction rotated by `open` about +Y (three.js convention)
  const c = Math.cos(open);
  const s = Math.sin(open);
  const tx = dx * c + dz * s;
  const tz = -dx * s + dz * c;
  const tipSide = Math.sign(tx * nx + tz * nz);
  const personSide = Math.sign((px - center[0]) * nx + (pz - center[1]) * nz);
  if (tipSide === 0 || personSide === 0) return 1;
  return tipSide === personSide ? -1 : 1;
}

/** Ease for the swing: smooth start, smooth stop. */
const ease = (t: number) => t * t * (3 - 2 * t);

/** Leaf angle (radians) for a door state. */
export function leafAngle(l: DoorLeafDef, sign: number, t: number): number {
  return (l.open ?? 0) * sign * ease(t);
}

/** Closed direction of a leaf (falls back to hinge -> door centre for older manifests). */
function leafDir(l: DoorLeafDef, center: [number, number, number]): [number, number] {
  if (l.dir) return l.dir;
  const h = l.hinge ?? center;
  const dx = center[0] - h[0];
  const dz = center[2] - h[2];
  const len = Math.hypot(dx, dz) || 1;
  return [dx / len, dz / len];
}

/** XZ segment occupied by a leaf at angle `ang`: hinge -> free edge. */
export function leafSegment(
  l: DoorLeafDef, center: [number, number, number], ang: number,
): [number, number, number, number] {
  const h = l.hinge ?? center;
  const [dx, dz] = leafDir(l, center);
  const w = l.width ?? Math.max(0.5, Math.hypot(center[0] - h[0], center[2] - h[2]) * 2);
  const c = Math.cos(ang);
  const s = Math.sin(ang);
  const tx = dx * c + dz * s;
  const tz = -dx * s + dz * c;
  return [h[0], h[2], h[0] + tx * w, h[2] + tz * w];
}

function segDist(px: number, pz: number, ax: number, az: number, bx: number, bz: number): number {
  const ux = bx - ax;
  const uz = bz - az;
  const l2 = ux * ux + uz * uz;
  const t = l2 > 0 ? Math.max(0, Math.min(1, ((px - ax) * ux + (pz - az) * uz) / l2)) : 0;
  return Math.hypot(px - (ax + ux * t), pz - (az + uz * t));
}

export class DoorSystem {
  readonly doors = new Map<string, DoorState>();
  /** zones whose geometry is loaded; doors into unloaded zones stay shut */
  loadedZones = new Set<string>();
  /** Sound hook: a door started opening / started closing / latched shut. */
  onEvent: (d: DoorState, e: DoorEvent) => void = () => undefined;

  constructor(defs: DoorDef[], private collision: CollisionWorld) {
    for (const def of defs) {
      const d: DoorState = {
        def,
        leaves: def.leaves.map((l) => ({ def: l, obj: null, base: new THREE.Vector3(), slab: null })),
        t: 0,
        target: 0,
        sign: 1,
        away: 0,
        hold: false,
        blocked: false,
        moving: 0,
      };
      if (def.kind === 'swing') {
        for (const l of d.leaves) {
          const h = l.def.hinge ?? def.center;
          l.slab = {
            ax: 0, az: 0, bx: 0, bz: 0,
            r: (l.def.thick ?? 0.05) / 2,
            y0: h[1],
            y1: h[1] + (l.def.height ?? 2.1),
            active: false,
          };
          collision.slabs.push(l.slab);
        }
      }
      this.doors.set(def.id, d);
    }
  }

  /** Attach loaded leaf nodes (called whenever a zone finishes loading). */
  bind(lookup: (name: string) => THREE.Object3D | undefined): void {
    for (const d of this.doors.values()) {
      for (const l of d.leaves) {
        if (l.obj) continue;
        const o = lookup(l.def.node);
        if (!o) continue;
        l.obj = o;
        l.base.copy(o.position);
        o.matrixAutoUpdate = true;
      }
    }
  }

  isOpen(id: string): boolean {
    const d = this.doors.get(id);
    if (!d) return true;
    return d.t > 0.02 || !!d.def.glass;
  }

  /** Fully open (for elevator sequencing). */
  isFullyOpen(id: string): boolean {
    const d = this.doors.get(id);
    return !!d && d.t >= 1;
  }

  isFullyClosed(id: string): boolean {
    const d = this.doors.get(id);
    return !d || d.t <= 0;
  }

  /** Open far enough to walk through (NPC routes wait for this). */
  isPassable(id: string): boolean {
    const d = this.doors.get(id);
    return !d || d.t >= 0.8;
  }

  /** Remote control (elevator landing doors). */
  setHeld(id: string, open: boolean): void {
    const d = this.doors.get(id);
    if (d) d.hold = open;
  }

  private usable(d: DoorState): boolean {
    if (d.def.locked) return false;
    return d.def.zones.every((z) => this.loadedZones.has(z)) && d.leaves.every((l) => l.obj);
  }

  /** Nearest door (within its radius) to a point; used for the "locked" prompt. */
  nearest(p: THREE.Vector3, filter?: (d: DoorState) => boolean): DoorState | null {
    let best: DoorState | null = null;
    let bd = Infinity;
    for (const d of this.doors.values()) {
      if (filter && !filter(d)) continue;
      const c = d.def.center;
      if (Math.abs(p.y - c[1]) > 1.6) continue;
      const dist = Math.hypot(p.x - c[0], p.z - c[2]);
      if (dist < d.def.radius && dist < bd) {
        bd = dist;
        best = d;
      }
    }
    return best;
  }

  /** Which side of the door plane a point is on, relative to the authored swing side (+1 = swing side). */
  private sideOf(d: DoorState, x: number, z: number): number {
    const l = d.leaves[0]?.def;
    if (!l?.hinge || l.open === undefined) return 0;
    const c = d.def.center;
    // a point just off the leaf tip at the open angle lies on the swing side
    const [ax, az, bx, bz] = leafSegment(l, c, l.open * 0.5);
    const mx = (ax + bx) / 2;
    const mz = (az + bz) / 2;
    const [dx, dz] = leafDir(l, c);
    const nx = -dz;
    const nz = dx;
    const swingSide = Math.sign((mx - c[0]) * nx + (mz - c[2]) * nz);
    return Math.sign((x - c[0]) * nx + (z - c[2]) * nz) * swingSide;
  }

  /**
   * Advance all doors. `openers` are the player (first) and walking NPCs; a single Vector3 is
   * accepted for the player alone.
   */
  update(dt: number, openers: Opener[] | THREE.Vector3, playerRadius = 0.3): void {
    const list: Opener[] = openers instanceof THREE.Vector3
      ? [{ x: openers.x, y: openers.y, z: openers.z, r: playerRadius }]
      : openers;
    for (const d of this.doors.values()) {
      const def = d.def;
      const usable = this.usable(d);
      const c = def.center;
      if (def.auto !== false && usable) {
        let near: Opener | null = null;
        let nearD = Infinity;
        for (const o of list) {
          if (o.only && o.only !== def.id) continue;
          if (Math.abs(o.y - c[1]) > 1.6) continue;
          const dist = Math.hypot(o.x - c[0], o.z - c[2]);
          // people on the side the door swings toward are met a little earlier, so the leaf is
          // already out of their way when they arrive
          const swingSide = def.swing === 'single' && this.sideOf(d, o.x, o.z) > 0;
          const reach = swingSide ? def.radius + 0.6 : def.radius;
          if (dist >= reach || dist >= nearD) continue;
          if (swingSide && d.target === 0 && d.t <= 0.05 && o.vx !== undefined && o.vz !== undefined) {
            // which way the person means to go: where they are walking, or where they face if
            // standing; the door opens toward them only if that is within 60 degrees of it
            const sp = Math.hypot(o.vx, o.vz);
            const ix = sp > 0.3 ? o.vx / sp : o.fx ?? 0;
            const iz = sp > 0.3 ? o.vz / sp : o.fz ?? 0;
            const toward = dist > 1e-3 ? (ix * (c[0] - o.x) + iz * (c[2] - o.z)) / dist : 1;
            if (toward < 0.5) continue;
          }
          {
            near = o;
            nearD = dist;
          }
        }
        if (near) {
          d.away = 0;
          if (d.target === 0 && d.t <= 0.05 && def.kind === 'swing') {
            if (def.swing === 'single') d.sign = 1;
            else {
              const l0 = d.leaves[0]?.def;
              if (l0?.hinge && l0.open !== undefined) {
                d.sign = swingSignAwayFrom([l0.hinge[0], l0.hinge[2]], [c[0], c[2]], l0.open, near.x, near.z);
              }
            }
          }
          d.target = 1;
        } else {
          d.away += dt;
          if (d.away > CLOSE_DELAY) d.target = 0;
        }
      } else if (def.auto === false) {
        d.target = d.hold && usable ? 1 : 0;
      } else {
        d.target = 0;
      }
      // never close onto someone standing in the doorway
      if (d.target === 0 && d.t > 0) {
        for (const o of list) {
          if (this.overlapsCollider(def.collider, o, o.r)) {
            d.target = 1;
            break;
          }
        }
      }

      const prev = d.t;
      let next: number;
      if (def.kind === 'slide') {
        next = d.target === 1 ? Math.min(1, d.t + dt * SLIDE_SPEED) : Math.max(0, d.t - dt * SLIDE_SPEED);
      } else {
        next = d.target === 1 ? Math.min(1, d.t + dt / OPEN_TIME) : Math.max(0, d.t - dt / CLOSE_TIME);
      }
      // a swinging leaf stops rather than pass through a person in its sweep
      d.blocked = false;
      if (def.kind === 'swing' && next !== prev) {
        for (const l of d.leaves) {
          if (!l.def.hinge) continue;
          const a1 = leafAngle(l.def, d.sign, next);
          const a0 = leafAngle(l.def, d.sign, prev);
          for (const o of list) {
            if (Math.abs(o.y - l.def.hinge[1]) > 1.6) continue;
            const r = o.r + (l.def.thick ?? 0.05) / 2 + 0.03;
            const s1 = leafSegment(l.def, c, a1);
            const s0 = leafSegment(l.def, c, a0);
            if (segDist(o.x, o.z, ...s1) < r && segDist(o.x, o.z, ...s0) >= r) d.blocked = true;
          }
        }
        if (d.blocked) next = prev;
      }
      d.t = next;
      const moving = Math.sign(d.t - prev);
      if (moving > 0 && d.moving <= 0) this.onEvent(d, 'open');
      else if (moving < 0 && d.moving >= 0) this.onEvent(d, 'close');
      if (prev > 0 && d.t === 0) this.onEvent(d, 'latch');
      if (moving !== 0 || !d.blocked) d.moving = moving;
      this.collision.setEnabled(def.collider, d.t <= 0.0);
      if (d.t !== prev || d.t === 0) this.apply(d);
    }
  }

  /**
   * Someone heading into a door that is still swinging open toward them waits for the leaf:
   * while a leaf has yet to sweep past a person, they cannot step closer to its hinge inside
   * that sweep (they pause at its edge for at most one opening time, instead of being shoved
   * sideways by the leaf), and if the leaf has stopped against them they step back from the
   * hinge (1 m/s) until it can pass. Returns true if the step was changed.
   */
  keepClear(prevX: number, prevZ: number, p: { x: number; y: number; z: number }, r: number, dt: number): boolean {
    for (const d of this.doors.values()) {
      if (d.def.kind !== 'swing' || d.target !== 1 || d.t >= 1) continue;
      for (const l of d.leaves) {
        const h = l.def.hinge;
        if (!h || l.def.open === undefined || Math.abs(p.y - h[1]) > 1.6) continue;
        // clear of the leaf's tip by more than the margin at which a leaf stops on a person
        const R = (l.def.width ?? 1) + r + (l.def.thick ?? 0.05) / 2 + 0.05;
        let dx = p.x - h[0];
        let dz = p.z - h[2];
        let dist = Math.hypot(dx, dz);
        if (dist >= R || dist < 0.05) continue;
        // the person's angle from the closed leaf, in the same sense as leafAngle
        const [ex, ez] = leafDir(l.def, d.def.center);
        const phi = Math.atan2((dx * ez - dz * ex) / dist, (dx * ex + dz * ez) / dist);
        const cur = leafAngle(l.def, d.sign, d.t);
        const end = leafAngle(l.def, d.sign, 1);
        const m = Math.asin(Math.min(1, (r + 0.05) / dist));
        // still ahead of the leaf (between its current angle and where it stops)?
        const ahead = end > cur ? phi > cur - m && phi < end + m : phi < cur + m && phi > end - m;
        if (!ahead) continue;
        let changed = false;
        if (dist < Math.hypot(prevX - h[0], prevZ - h[2]) - 1e-4) {
          p.x = prevX;
          p.z = prevZ;
          dx = p.x - h[0];
          dz = p.z - h[2];
          dist = Math.max(0.05, Math.hypot(dx, dz));
          changed = true;
        }
        if (d.blocked && dist < R) {
          const nd = Math.min(R, dist + dt * 1.0);
          p.x = h[0] + (dx / dist) * nd;
          p.z = h[2] + (dz / dist) * nd;
          changed = true;
        }
        if (changed) return true;
      }
    }
    return false;
  }

  private overlapsCollider(index: number, p: Opener, r: number): boolean {
    const b = this.collision.boxes[index];
    if (!b) return false;
    return (
      p.x > b.min[0] - r && p.x < b.max[0] + r && p.z > b.min[2] - r && p.z < b.max[2] + r &&
      p.y < b.max[1] && p.y + 1.7 > b.min[1]
    );
  }

  private apply(d: DoorState): void {
    const k = ease(d.t);
    for (const l of d.leaves) {
      if (d.def.kind === 'swing') {
        const ang = (l.def.open ?? 0) * d.sign * k;
        if (l.obj) l.obj.rotation.y = ang;
        if (l.slab && l.def.hinge) {
          // the closed leaf is covered by the doorway collider; once it moves it is its own obstacle
          const [ax, az, bx, bz] = leafSegment(l.def, d.def.center, ang);
          l.slab.ax = ax;
          l.slab.az = az;
          l.slab.bx = bx;
          l.slab.bz = bz;
          l.slab.active = d.t > 0 && !!l.obj;
        }
      } else if (l.obj && l.def.slide) {
        l.obj.position.set(
          l.base.x + l.def.slide[0] * k,
          l.base.y + l.def.slide[1] * k,
          l.base.z + l.def.slide[2] * k,
        );
      }
    }
  }
}
