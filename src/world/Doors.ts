import * as THREE from 'three';
import type { CollisionWorld } from './Collision';

/**
 * Hotel doors: hinged swing doors that open automatically when the player approaches (away from
 * the player, like a real push door), sliding elevator landing doors driven by the elevator
 * system, and locked doors that only report their name.
 *
 * Each door has one collider (kind "door") spanning its opening; it is switched off while the
 * door is open and on again once it has closed.
 */

export interface DoorLeafDef {
  node: string;
  hinge?: [number, number, number];
  open?: number;
  slide?: [number, number, number];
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
}

interface Leaf {
  def: DoorLeafDef;
  obj: THREE.Object3D | null;
  base: THREE.Vector3;
}

export interface DoorState {
  def: DoorDef;
  leaves: Leaf[];
  /** 0 closed .. 1 open (eased when applied) */
  t: number;
  target: 0 | 1;
  /** +1 or -1: swing direction chosen when opening (away from the opener) */
  sign: number;
  /** seconds the opener has been away */
  away: number;
  /** remote open request (elevators) */
  hold: boolean;
}

const SPEED_SWING = 1.6; // full open in ~0.6 s
const SPEED_SLIDE = 1.25;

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

const ease = (t: number) => t * t * (3 - 2 * t);

export class DoorSystem {
  readonly doors = new Map<string, DoorState>();
  /** zones whose geometry is loaded; doors into unloaded zones stay shut */
  loadedZones = new Set<string>();

  constructor(defs: DoorDef[], private collision: CollisionWorld) {
    for (const def of defs) {
      this.doors.set(def.id, {
        def,
        leaves: def.leaves.map((l) => ({ def: l, obj: null, base: new THREE.Vector3() })),
        t: 0,
        target: 0,
        sign: 1,
        away: 0,
        hold: false,
      });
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

  update(dt: number, player: THREE.Vector3, playerRadius = 0.3): void {
    for (const d of this.doors.values()) {
      const def = d.def;
      const usable = this.usable(d);
      if (def.auto !== false && usable) {
        const c = def.center;
        const near = Math.abs(player.y - c[1]) < 1.6 && Math.hypot(player.x - c[0], player.z - c[2]) < def.radius;
        if (near) {
          d.away = 0;
          if (d.target === 0 && d.t <= 0.05 && def.kind === 'swing') {
            const l0 = d.leaves[0]?.def;
            if (l0?.hinge && l0.open !== undefined) {
              d.sign = swingSignAwayFrom([l0.hinge[0], l0.hinge[2]], [c[0], c[2]], l0.open, player.x, player.z);
            }
          }
          d.target = 1;
        } else {
          d.away += dt;
          if (d.away > 0.6) d.target = 0;
        }
      } else if (def.auto === false) {
        d.target = d.hold && usable ? 1 : 0;
      } else {
        d.target = 0;
      }
      // never close onto the player
      if (d.target === 0 && d.t > 0 && this.overlapsCollider(def.collider, player, playerRadius)) d.target = 1;

      const speed = def.kind === 'slide' ? SPEED_SLIDE : SPEED_SWING;
      const prev = d.t;
      if (d.target === 1) d.t = Math.min(1, d.t + dt * speed);
      else d.t = Math.max(0, d.t - dt * speed);
      this.collision.setEnabled(def.collider, d.t <= 0.0);
      if (d.t !== prev || d.t === 0) this.apply(d);
    }
  }

  private overlapsCollider(index: number, p: THREE.Vector3, r: number): boolean {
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
      if (!l.obj) continue;
      if (d.def.kind === 'swing') {
        l.obj.rotation.y = (l.def.open ?? 0) * d.sign * k;
      } else if (l.def.slide) {
        l.obj.position.set(
          l.base.x + l.def.slide[0] * k,
          l.base.y + l.def.slide[1] * k,
          l.base.z + l.def.slide[2] * k,
        );
      }
    }
  }
}
