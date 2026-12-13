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

/**
 * A moving thin obstacle: a vertical slab between (ax,az) and (bx,bz), half-thickness r, from y0 to
 * y1 (door leaves). Updated every frame by its owner; inactive slabs are skipped.
 */
export interface Slab {
  ax: number;
  az: number;
  bx: number;
  bz: number;
  r: number;
  y0: number;
  y1: number;
  active: boolean;
}

/** A moving round obstacle (an NPC's body), feet at y. */
export interface Disc {
  x: number;
  y: number;
  z: number;
  r: number;
  h: number;
  active: boolean;
}

const CELL = 2;

export class CollisionWorld {
  readonly boxes: AABB[];
  readonly walkables: Walkable[];
  /** Per-box enable flag (door colliders are switched off while the door is open). */
  readonly enabled: Uint8Array;
  /** Moving obstacles: door leaves (slabs) and people (discs). */
  readonly slabs: Slab[] = [];
  readonly discs: Disc[] = [];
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
      for (const sl of this.slabs) {
        if (!sl.active || sl.y1 <= p.y + 0.05 || sl.y0 >= p.y + height) continue;
        if (pushFromSegment(p, radius + sl.r, sl.ax, sl.az, sl.bx, sl.bz)) moved = hit = true;
      }
      for (const d of this.discs) {
        if (!d.active || d.y + d.h <= p.y + 0.05 || d.y >= p.y + height) continue;
        const dx = p.x - d.x;
        const dz = p.z - d.z;
        const rr = radius + d.r;
        const d2 = dx * dx + dz * dz;
        if (d2 >= rr * rr) continue;
        const dd = Math.sqrt(d2) || 1e-4;
        p.x = d.x + (dx / dd) * rr;
        p.z = d.z + (dz / dd) * rr;
        moved = hit = true;
      }
      if (!moved) break;
    }
    return hit;
  }

  /**
   * Highest box top (furniture, kind "prop") under the cylinder footprint that is at most `reach`
   * above y: lets a jumping player land on a low table or bench and stand there.
   */
  topSurface(x: number, z: number, y: number, radius: number, reach: number): number | null {
    let best: number | null = null;
    const inset = radius * 0.35;
    for (const i of this.near(x, z, radius, this.tmp)) {
      if (!this.enabled[i]) continue;
      const b = this.boxes[i];
      if (b.kind !== 'prop') continue;
      const top = b.max[1];
      if (top > y + reach || top < y - 0.6 || top < 0.25 + b.min[1]) continue;
      if (x < b.min[0] - inset || x > b.max[0] + inset || z < b.min[2] - inset || z > b.max[2] + inset) continue;
      if (best === null || top > best) best = top;
    }
    return best;
  }

  /** Lowest box bottom above `headY` overlapping the cylinder (for head bumps while jumping). */
  overheadAt(x: number, z: number, radius: number, footY: number, headY: number): number | null {
    let best: number | null = null;
    for (const i of this.near(x, z, radius + 0.2, this.tmp)) {
      if (!this.enabled[i]) continue;
      const b = this.boxes[i];
      if (b.min[1] <= footY + 0.5 || b.min[1] > headY + 0.6) continue;
      const cx = clamp(x, b.min[0], b.max[0]);
      const cz = clamp(z, b.min[2], b.max[2]);
      if ((x - cx) ** 2 + (z - cz) ** 2 >= radius * radius) continue;
      if (best === null || b.min[1] < best) best = b.min[1];
    }
    return best;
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
    for (const sl of this.slabs) {
      if (!sl.active) continue;
      const t = raySlab(ox, oy, oz, dx, dy, dz, maxT, sl);
      if (t !== null && (best === null || t < best)) best = t;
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

/** Push point p out of a segment's radius-r neighbourhood (XZ). Returns true if it moved. */
export function pushFromSegment(
  p: { x: number; z: number }, r: number, ax: number, az: number, bx: number, bz: number,
): boolean {
  const ux = bx - ax;
  const uz = bz - az;
  const l2 = ux * ux + uz * uz;
  let t = l2 > 0 ? ((p.x - ax) * ux + (p.z - az) * uz) / l2 : 0;
  t = clamp(t, 0, 1);
  const cx = ax + ux * t;
  const cz = az + uz * t;
  let dx = p.x - cx;
  let dz = p.z - cz;
  const d2 = dx * dx + dz * dz;
  if (d2 >= r * r) return false;
  let d = Math.sqrt(d2);
  if (d < 1e-5) {
    // exactly on the segment: push along its normal
    const l = Math.sqrt(l2) || 1;
    dx = -uz / l;
    dz = ux / l;
    d = 1;
  } else {
    dx /= d;
    dz /= d;
    d = 1;
  }
  p.x = cx + dx * r;
  p.z = cz + dz * r;
  return true;
}

/** Ray vs. a thick vertical slab (an oriented box in XZ with a y range). */
function raySlab(
  ox: number, oy: number, oz: number, dx: number, dy: number, dz: number, maxT: number, s: Slab,
): number | null {
  const ux0 = s.bx - s.ax;
  const uz0 = s.bz - s.az;
  const len = Math.hypot(ux0, uz0);
  if (len < 1e-6) return null;
  const ux = ux0 / len;
  const uz = uz0 / len;
  // local frame: u along the leaf, n across it, y up; origin at the leaf midpoint
  const mx = (s.ax + s.bx) / 2;
  const mz = (s.az + s.bz) / 2;
  const rx = ox - mx;
  const rz = oz - mz;
  const o = [rx * ux + rz * uz, rx * -uz + rz * ux, oy - (s.y0 + s.y1) / 2];
  const d = [dx * ux + dz * uz, dx * -uz + dz * ux, dy];
  const h = [len / 2 + s.r, s.r, (s.y1 - s.y0) / 2];
  let t0 = 0;
  let t1 = maxT;
  for (let a = 0; a < 3; a++) {
    if (Math.abs(d[a]) < 1e-9) {
      if (o[a] < -h[a] || o[a] > h[a]) return null;
      continue;
    }
    let ta = (-h[a] - o[a]) / d[a];
    let tb = (h[a] - o[a]) / d[a];
    if (ta > tb) [ta, tb] = [tb, ta];
    t0 = Math.max(t0, ta);
    t1 = Math.min(t1, tb);
    if (t0 > t1) return null;
  }
  return t0;
}

function key(x: number, z: number): number {
  return (x + 1024) * 4096 + (z + 1024);
}

function clamp(v: number, a: number, b: number): number {
  return v < a ? a : v > b ? b : v;
}
