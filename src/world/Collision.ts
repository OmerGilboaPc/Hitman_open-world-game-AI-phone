/**
 * Lightweight collision world for a character-scale stealth game.
 *
 * - Solid geometry is a set of axis-aligned boxes (walls, columns, furniture) exported by the
 *   Blender level build.
 * - Walkable surfaces are flat rectangles and linear ramps (stairs). Ground height is resolved by
 *   picking the highest surface below the character's step-up reach.
 * - A uniform XZ grid accelerates queries so NPC counts can grow later without O(n*m) checks.
 */

export interface AABB {
  min: [number, number, number];
  max: [number, number, number];
  kind?: string;
}

export interface Walkable {
  type: 'flat' | 'ramp';
  min: [number, number];
  max: [number, number];
  h?: number;
  axis?: 'x' | 'z';
  /** height at min[axis] */
  h0?: number;
  /** height at max[axis] */
  h1?: number;
}

export interface Hit {
  t: number;
}

const CELL = 2;

export class CollisionWorld {
  readonly boxes: AABB[];
  readonly walkables: Walkable[];
  /** Per-box enable flag (door colliders are switched off while the door is open). */
  readonly enabled: Uint8Array;
  private grid = new Map<number, number[]>();

  constructor(boxes: AABB[], walkables: Walkable[]) {
    this.boxes = boxes;
    this.walkables = walkables;
    this.enabled = new Uint8Array(boxes.length).fill(1);
    boxes.forEach((b, i) => {
      const x0 = Math.floor(b.min[0] / CELL);
      const x1 = Math.floor(b.max[0] / CELL);
      const z0 = Math.floor(b.min[2] / CELL);
      const z1 = Math.floor(b.max[2] / CELL);
      for (let x = x0; x <= x1; x++)
        for (let z = z0; z <= z1; z++) {
          const k = key(x, z);
          let arr = this.grid.get(k);
          if (!arr) this.grid.set(k, (arr = []));
          arr.push(i);
        }
    });
  }

  private near(x: number, z: number, r: number, out: Set<number>): Set<number> {
    out.clear();
    const x0 = Math.floor((x - r) / CELL);
    const x1 = Math.floor((x + r) / CELL);
    const z0 = Math.floor((z - r) / CELL);
    const z1 = Math.floor((z + r) / CELL);
    for (let gx = x0; gx <= x1; gx++)
      for (let gz = z0; gz <= z1; gz++) {
        const arr = this.grid.get(key(gx, gz));
        if (arr) for (const i of arr) out.add(i);
      }
    return out;
  }

  private tmp = new Set<number>();

  setEnabled(index: number, on: boolean): void {
    if (index >= 0 && index < this.enabled.length) this.enabled[index] = on ? 1 : 0;
  }

  /**
   * Push a vertical cylinder (feet at y, given radius/height) out of solid boxes.
   * stepHeight: obstacles whose top is below feet + stepHeight are ignored (handled by ground).
   * Returns the corrected position.
   */
  resolveCylinder(p: { x: number; y: number; z: number }, radius: number, height: number, stepHeight: number): boolean {
    let hit = false;
    for (let iter = 0; iter < 3; iter++) {
      let moved = false;
      for (const i of this.near(p.x, p.z, radius + 0.5, this.tmp)) {
        if (!this.enabled[i]) continue;
        const b = this.boxes[i];
        if (b.max[1] <= p.y + stepHeight || b.min[1] >= p.y + height) continue;
        const cx = clamp(p.x, b.min[0], b.max[0]);
        const cz = clamp(p.z, b.min[2], b.max[2]);
        let dx = p.x - cx;
        let dz = p.z - cz;
        const d2 = dx * dx + dz * dz;
        if (d2 >= radius * radius) continue;
        if (d2 > 1e-10) {
          const d = Math.sqrt(d2);
          const push = radius - d;
          p.x += (dx / d) * push;
          p.z += (dz / d) * push;
        } else {
          // centre inside the box: push out along the shallowest axis
          const left = p.x - b.min[0];
          const right = b.max[0] - p.x;
          const back = p.z - b.min[2];
          const front = b.max[2] - p.z;
          const m = Math.min(left, right, back, front);
          if (m === left) p.x = b.min[0] - radius;
          else if (m === right) p.x = b.max[0] + radius;
          else if (m === back) p.z = b.min[2] - radius;
          else p.z = b.max[2] + radius;
          dx = dz = 0;
        }
        moved = hit = true;
      }
      if (!moved) break;
    }
    return hit;
  }

  /** Height of the walkable surface under (x,z) reachable from currentY (step up / fall down). */
  groundHeight(x: number, z: number, currentY: number, stepUp = 0.45): number | null {
    let best: number | null = null;
    for (const w of this.walkables) {
      if (x < w.min[0] || x > w.max[0] || z < w.min[1] || z > w.max[1]) continue;
      let h: number;
      if (w.type === 'flat') h = w.h ?? 0;
      else {
        const ai = w.axis === 'x' ? 0 : 1;
        const v = ai === 0 ? x : z;
        const t = (v - w.min[ai]) / (w.max[ai] - w.min[ai]);
        h = (w.h0 ?? 0) + ((w.h1 ?? 0) - (w.h0 ?? 0)) * t;
      }
      if (h <= currentY + stepUp && (best === null || h > best)) best = h;
    }
    return best;
  }

  /**
   * Ray vs. boxes (slab test). Returns nearest t in [0, maxT] or null.
   * filter: optional predicate on box kind (camera ignores small props).
   */
  raycast(
    ox: number, oy: number, oz: number, dx: number, dy: number, dz: number, maxT: number,
    filter?: (b: AABB) => boolean,
  ): number | null {
    let best: number | null = null;
    const inv = [1 / dx, 1 / dy, 1 / dz];
    const o = [ox, oy, oz];
    // conservative grid range along the ray
    const ex = ox + dx * maxT;
    const ez = oz + dz * maxT;
    const cands = this.nearSegment(ox, oz, ex, ez);
    for (const i of cands) {
      if (!this.enabled[i]) continue;
      const b = this.boxes[i];
      if (filter && !filter(b)) continue;
      let t0 = 0;
      let t1 = maxT;
      let ok = true;
      for (let a = 0; a < 3; a++) {
        let ta = (b.min[a] - o[a]) * inv[a];
        let tb = (b.max[a] - o[a]) * inv[a];
        if (ta > tb) [ta, tb] = [tb, ta];
        t0 = Math.max(t0, ta);
        t1 = Math.min(t1, tb);
        if (t0 > t1) {
          ok = false;
          break;
        }
      }
      if (ok && (best === null || t0 < best)) best = t0;
    }
    return best;
  }

  private segSet = new Set<number>();

  private nearSegment(x0: number, z0: number, x1: number, z1: number): Set<number> {
    this.segSet.clear();
    const gx0 = Math.floor(Math.min(x0, x1) / CELL) - 1;
    const gx1 = Math.floor(Math.max(x0, x1) / CELL) + 1;
    const gz0 = Math.floor(Math.min(z0, z1) / CELL) - 1;
    const gz1 = Math.floor(Math.max(z0, z1) / CELL) + 1;
    for (let gx = gx0; gx <= gx1; gx++)
      for (let gz = gz0; gz <= gz1; gz++) {
        const arr = this.grid.get(key(gx, gz));
        if (arr) for (const i of arr) this.segSet.add(i);
      }
    return this.segSet;
  }
}

function key(x: number, z: number): number {
  return (x + 1024) * 4096 + (z + 1024);
}

function clamp(v: number, a: number, b: number): number {
  return v < a ? a : v > b ? b : v;
}
