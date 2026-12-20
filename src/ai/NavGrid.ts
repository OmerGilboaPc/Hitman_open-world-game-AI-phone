/**
 * Navigation for NPCs (Milestone 3): a multi-level grid navigation mesh, baked offline from the
 * level manifest by `tools/bake-nav.mjs` (Recast-style voxel approach, simplified to what this
 * level is made of: axis-aligned colliders over flat floors and stair ramps).
 *
 * - Every walkable surface (floor rectangle or stair ramp) is sampled on a 0.2 m grid. A sample
 *   is a node if an agent of radius AGENT_R standing there has head room: no blocking collider
 *   overlaps its circle between 0.25 m and 1.7 m above the surface.
 * - Overlapping surfaces at the same height merge; neighbouring samples link if their heights
 *   differ by a step at most, so floors, landings and ramps join into one graph across storeys.
 * - Doors NPCs can use (unlocked, automatic) are passable and their nodes carry the door index;
 *   locked doors and lift doors block (NPCs take the stairs).
 * - Paths: A* (octile heuristic) and string pulling by grid line of sight.
 *
 * Dependency-free (type imports only) so the bake tool and unit tests run the same code.
 */

export interface NavBox {
  min: [number, number, number];
  max: [number, number, number];
  kind?: string;
}
export interface NavWalkable {
  type: 'flat' | 'ramp';
  min: [number, number];
  max: [number, number];
  h?: number;
  axis?: 'x' | 'z';
  h0?: number;
  h1?: number;
}
export interface NavDoorDef {
  id: string;
  collider: number;
  kind?: string;
  locked?: boolean;
  auto?: boolean;
}
export interface NavSource {
  walkable: NavWalkable[];
  colliders: NavBox[];
  doors: NavDoorDef[];
}

export interface NavBake {
  version: 1;
  cell: number;
  radius: number;
  surfaces: { w: number; i0: number; j0: number; ni: number; nj: number; bits: string }[];
}

export const CELL = 0.2;
export const AGENT_R = 0.3;
const STEP = 0.32;
const BAND0 = 0.25;
const BAND1 = 1.7;
const SQ2 = Math.SQRT2;

export function surfaceHeight(w: NavWalkable, x: number, z: number): number {
  if (w.type === 'flat') return w.h ?? 0;
  const ai = w.axis === 'x' ? 0 : 1;
  const v = ai === 0 ? x : z;
  const t = (v - w.min[ai]) / (w.max[ai] - w.min[ai]);
  return (w.h0 ?? 0) + ((w.h1 ?? 0) - (w.h0 ?? 0)) * t;
}

/** Doors NPCs may walk through. */
export function npcDoor(d: NavDoorDef): boolean {
  return !d.locked && d.auto !== false;
}

// ------------------------------------------------------------------------------------------ bake
/** Offline bake: which samples of each walkable surface are standable. */
export function bakeNav(src: NavSource, cell = CELL, radius = AGENT_R): NavBake {
  const passDoor = new Set(src.doors.filter(npcDoor).map((d) => d.collider));
  const blockers = src.colliders.filter((b, i) => !(b.kind === 'door' && passDoor.has(i)));
  // spatial hash of blockers (2 m buckets) to keep the bake fast
  const B = 2;
  const buckets = new Map<string, number[]>();
  blockers.forEach((b, k) => {
    for (let i = Math.floor((b.min[0] - radius) / B); i <= Math.floor((b.max[0] + radius) / B); i++)
      for (let j = Math.floor((b.min[2] - radius) / B); j <= Math.floor((b.max[2] + radius) / B); j++) {
        const key = `${i},${j}`;
        const l = buckets.get(key);
        if (l) l.push(k);
        else buckets.set(key, [k]);
      }
  });
  const r2 = radius * radius;
  const blocked = (x: number, y: number, z: number): boolean => {
    const l = buckets.get(`${Math.floor(x / B)},${Math.floor(z / B)}`);
    if (!l) return false;
    for (const k of l) {
      const b = blockers[k];
      if (b.max[1] <= y + BAND0 || b.min[1] >= y + BAND1) continue;
      const cx = Math.max(b.min[0], Math.min(x, b.max[0]));
      const cz = Math.max(b.min[2], Math.min(z, b.max[2]));
      if ((x - cx) ** 2 + (z - cz) ** 2 < r2) return true;
    }
    return false;
  };
  const surfaces: NavBake['surfaces'] = [];
  src.walkable.forEach((w, wi) => {
    // samples at cell centres of the global grid that fall inside the surface (kept a little
    // away from its outline: walls stand on the outline)
    const i0 = Math.ceil(w.min[0] / cell - 0.5);
    const j0 = Math.ceil(w.min[1] / cell - 0.5);
    const i1 = Math.floor(w.max[0] / cell - 0.5);
    const j1 = Math.floor(w.max[1] / cell - 0.5);
    const ni = Math.max(0, i1 - i0 + 1);
    const nj = Math.max(0, j1 - j0 + 1);
    const bits = new Uint8Array(Math.ceil((ni * nj) / 8));
    let any = false;
    for (let j = 0; j < nj; j++)
      for (let i = 0; i < ni; i++) {
        const x = (i0 + i + 0.5) * cell;
        const z = (j0 + j + 0.5) * cell;
        const y = surfaceHeight(w, x, z);
        if (blocked(x, y, z)) continue;
        const k = j * ni + i;
        bits[k >> 3] |= 1 << (k & 7);
        any = true;
      }
    if (any) surfaces.push({ w: wi, i0, j0, ni, nj, bits: toB64(bits) });
  });
  return { version: 1, cell, radius, surfaces };
}

// ------------------------------------------------------------------------------------- runtime
export interface NavPath {
  /** waypoints, world space (x, y, z), start excluded, goal included */
  points: { x: number; y: number; z: number; door: number }[];
  /** door indices crossed, in order */
  doors: number[];
}

export class NavGrid {
  readonly cell: number;
  readonly x: Float32Array;
  readonly y: Float32Array;
  readonly z: Float32Array;
  readonly ci: Int32Array;
  readonly cj: Int32Array;
  /** door index (into the source doors array) or -1 */
  readonly door: Int16Array;
  /** CSR adjacency */
  readonly adjStart: Int32Array;
  readonly adj: Int32Array;
  /** nodes per cell: "i,j" -> node indices */
  private cells = new Map<number, number[]>();
  /** temporary extra cost per node (crowd repath around a blockage) */
  readonly penalty: Float32Array;
  private gScore: Float32Array;
  private from: Int32Array;
  private stamp: Uint32Array;
  private closed: Uint32Array;
  private search = 0;

  constructor(bake: NavBake, src: NavSource) {
    this.cell = bake.cell;
    const xs: number[] = [];
    const ys: number[] = [];
    const zs: number[] = [];
    const is: number[] = [];
    const js: number[] = [];
    for (const s of bake.surfaces) {
      const w = src.walkable[s.w];
      const bits = fromB64(s.bits);
      for (let j = 0; j < s.nj; j++)
        for (let i = 0; i < s.ni; i++) {
          const k = j * s.ni + i;
          if (!(bits[k >> 3] & (1 << (k & 7)))) continue;
          const gi = s.i0 + i;
          const gj = s.j0 + j;
          const x = (gi + 0.5) * this.cell;
          const z = (gj + 0.5) * this.cell;
          const y = surfaceHeight(w, x, z);
          const key = cellKey(gi, gj);
          const list = this.cells.get(key);
          if (list?.some((n) => Math.abs(ys[n] - y) < 0.06)) continue; // same floor, another rectangle
          const n = xs.length;
          xs.push(x);
          ys.push(y);
          zs.push(z);
          is.push(gi);
          js.push(gj);
          if (list) list.push(n);
          else this.cells.set(key, [n]);
        }
    }
    const N = xs.length;
    this.x = Float32Array.from(xs);
    this.y = Float32Array.from(ys);
    this.z = Float32Array.from(zs);
    this.ci = Int32Array.from(is);
    this.cj = Int32Array.from(js);
    this.door = new Int16Array(N).fill(-1);
    src.doors.forEach((d, di) => {
      if (!npcDoor(d)) return;
      const b = src.colliders[d.collider];
      if (!b) return;
      const m = 0.12;
      for (let gi = Math.floor((b.min[0] - m) / this.cell); gi <= Math.floor((b.max[0] + m) / this.cell); gi++)
        for (let gj = Math.floor((b.min[2] - m) / this.cell); gj <= Math.floor((b.max[2] + m) / this.cell); gj++)
          for (const n of this.cells.get(cellKey(gi, gj)) ?? [])
            if (this.y[n] > b.min[1] - 0.3 && this.y[n] < b.max[1]) this.door[n] = di;
    });
    // adjacency: 8 neighbours, no corner cutting
    const start = new Int32Array(N + 1);
    const tmp: number[] = [];
    const D = [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [1, -1], [-1, 1], [-1, -1]];
    for (let n = 0; n < N; n++) {
      start[n] = tmp.length;
      const orth: number[] = [-1, -1, -1, -1];
      for (let d = 0; d < 8; d++) {
        const [di, dj] = D[d];
        if (d >= 4) {
          // diagonal only if both orthogonal steps exist
          const a = orth[di > 0 ? 0 : 1];
          const b = orth[dj > 0 ? 2 : 3];
          if (a < 0 || b < 0) continue;
        }
        const m = this.at(this.ci[n] + di, this.cj[n] + dj, this.y[n], d >= 4 ? STEP * SQ2 : STEP);
        if (m < 0) continue;
        if (d < 4) orth[d] = m;
        tmp.push(m);
      }
    }
    start[N] = tmp.length;
    this.adjStart = start;
    this.adj = Int32Array.from(tmp);
    this.penalty = new Float32Array(N);
    this.gScore = new Float32Array(N);
    this.from = new Int32Array(N);
    this.stamp = new Uint32Array(N);
    this.closed = new Uint32Array(N);
  }

  get size(): number {
    return this.x.length;
  }

  /** Node in cell (i, j) whose height is closest to y (within maxDy), or -1. */
  at(i: number, j: number, y: number, maxDy = STEP): number {
    const list = this.cells.get(cellKey(i, j));
    if (!list) return -1;
    let best = -1;
    let bd = maxDy;
    for (const n of list) {
      const d = Math.abs(this.y[n] - y);
      if (d <= bd) {
        bd = d;
        best = n;
      }
    }
    return best;
  }

  /** Node under a world position (the agent's feet), searching outward up to `reach` m. */
  nearest(x: number, y: number, z: number, reach = 1.2): number {
    const c = this.cell;
    const i0 = Math.floor(x / c);
    const j0 = Math.floor(z / c);
    const R = Math.ceil(reach / c);
    let best = -1;
    let bd = Infinity;
    for (let r = 0; r <= R; r++) {
      for (let i = i0 - r; i <= i0 + r; i++)
        for (let j = j0 - r; j <= j0 + r; j++) {
          if (Math.max(Math.abs(i - i0), Math.abs(j - j0)) !== r) continue;
          for (const n of this.cells.get(cellKey(i, j)) ?? []) {
            const dy = Math.abs(this.y[n] - y);
            if (dy > 0.6) continue;
            const d = (this.x[n] - x) ** 2 + (this.z[n] - z) ** 2 + dy * dy * 4;
            if (d < bd) {
              bd = d;
              best = n;
            }
          }
        }
      if (best >= 0 && r * c > Math.sqrt(bd) + c) break;
    }
    return best;
  }

  /** Is a world position standable (on the grid, height-consistent)? */
  walkable(x: number, y: number, z: number): boolean {
    return this.at(Math.floor(x / this.cell), Math.floor(z / this.cell), y, 0.45) >= 0;
  }

  /**
   * Shortest path between two nodes. `blockedDoor(i)` can veto doors (e.g. a locked door at
   * runtime). Returns null if unreachable.
   */
  path(a: number, b: number, blockedDoor?: (door: number) => boolean, maxExpand = 60000): NavPath | null {
    if (a < 0 || b < 0) return null;
    const s = ++this.search;
    const g = this.gScore;
    const heap = new MinHeap();
    const h = (n: number) => {
      const dx = Math.abs(this.ci[n] - this.ci[b]);
      const dz = Math.abs(this.cj[n] - this.cj[b]);
      return (Math.max(dx, dz) + (SQ2 - 1) * Math.min(dx, dz)) * this.cell + Math.abs(this.y[n] - this.y[b]);
    };
    this.stamp[a] = s;
    g[a] = 0;
    this.from[a] = -1;
    heap.push(a, h(a));
    let expanded = 0;
    while (heap.size) {
      const n = heap.pop();
      if (this.closed[n] === s) continue;
      this.closed[n] = s;
      if (n === b) break;
      if (++expanded > maxExpand) return null;
      for (let k = this.adjStart[n]; k < this.adjStart[n + 1]; k++) {
        const m = this.adj[k];
        if (this.closed[m] === s) continue;
        if (this.door[m] >= 0 && blockedDoor?.(this.door[m])) continue;
        const diag = this.ci[m] !== this.ci[n] && this.cj[m] !== this.cj[n];
        const cost = g[n] + (diag ? SQ2 : 1) * this.cell + Math.abs(this.y[m] - this.y[n]) + this.penalty[m];
        if (this.stamp[m] !== s || cost < g[m]) {
          this.stamp[m] = s;
          g[m] = cost;
          this.from[m] = n;
          heap.push(m, cost + h(m));
        }
      }
    }
    if (this.closed[b] !== s) return null;
    const nodes: number[] = [];
    for (let n = b; n >= 0; n = this.from[n]) nodes.push(n);
    nodes.reverse();
    return this.simplify(nodes);
  }

  /** Straight-line walkability between two nodes over the grid (same connected surface). */
  lineOfSight(a: number, b: number): boolean {
    const c = this.cell;
    const ax = this.x[a];
    const az = this.z[a];
    const dx = this.x[b] - ax;
    const dz = this.z[b] - az;
    const len = Math.hypot(dx, dz);
    const steps = Math.ceil(len / (c * 0.5));
    let prev = a;
    for (let k = 1; k <= steps; k++) {
      const t = k / steps;
      const x = ax + dx * t;
      const z = az + dz * t;
      const i = Math.floor(x / c);
      const j = Math.floor(z / c);
      if (i === this.ci[prev] && j === this.cj[prev]) continue;
      // must be an adjacent node of the previous one (keeps slopes and layers consistent)
      let next = -1;
      for (let q = this.adjStart[prev]; q < this.adjStart[prev + 1]; q++) {
        const m = this.adj[q];
        if (this.ci[m] === i && this.cj[m] === j) {
          next = m;
          break;
        }
      }
      if (next < 0) {
        // a diagonal jump between grid lines: allow only through an orthogonal neighbour
        const di = Math.sign(i - this.ci[prev]);
        const dj = Math.sign(j - this.cj[prev]);
        if (di !== 0 && dj !== 0) {
          const via = this.at(this.ci[prev] + di, this.cj[prev], this.y[prev]);
          const via2 = this.at(this.ci[prev], this.cj[prev] + dj, this.y[prev]);
          if (via < 0 || via2 < 0) return false;
          next = this.at(i, j, this.y[prev]);
        }
        if (next < 0) return false;
      }
      // door cells keep their own waypoint so agents can wait at doors
      if (this.door[next] !== this.door[a] && this.door[next] !== this.door[b]) return false;
      prev = next;
    }
    return true;
  }

  private simplify(nodes: number[]): NavPath {
    const pts: NavPath['points'] = [];
    const doors: number[] = [];
    // keep door crossings as their own waypoints, string-pull between them
    let i = 0;
    while (i < nodes.length - 1) {
      let j = nodes.length - 1;
      while (j > i + 1 && !this.lineOfSight(nodes[i], nodes[j])) j--;
      const n = nodes[j];
      pts.push({ x: this.x[n], y: this.y[n], z: this.z[n], door: this.door[n] });
      if (this.door[n] >= 0 && doors[doors.length - 1] !== this.door[n]) doors.push(this.door[n]);
      i = j;
    }
    return { points: pts, doors };
  }
}

function cellKey(i: number, j: number): number {
  return (i + 32768) * 65536 + (j + 32768);
}

class MinHeap {
  private n: number[] = [];
  private p: number[] = [];
  get size(): number {
    return this.n.length;
  }
  push(node: number, pri: number): void {
    const n = this.n;
    const p = this.p;
    let i = n.length;
    n.push(node);
    p.push(pri);
    while (i > 0) {
      const up = (i - 1) >> 1;
      if (p[up] <= pri) break;
      n[i] = n[up];
      p[i] = p[up];
      i = up;
    }
    n[i] = node;
    p[i] = pri;
  }
  pop(): number {
    const n = this.n;
    const p = this.p;
    const top = n[0];
    const ln = n.pop()!;
    const lp = p.pop()!;
    if (n.length) {
      let i = 0;
      for (;;) {
        const l = 2 * i + 1;
        if (l >= n.length) break;
        const r = l + 1;
        const c = r < n.length && p[r] < p[l] ? r : l;
        if (p[c] >= lp) break;
        n[i] = n[c];
        p[i] = p[c];
        i = c;
      }
      n[i] = ln;
      p[i] = lp;
    }
    return top;
  }
}

const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
function toB64(b: Uint8Array): string {
  let s = '';
  for (let i = 0; i < b.length; i += 3) {
    const n = (b[i] << 16) | ((b[i + 1] ?? 0) << 8) | (b[i + 2] ?? 0);
    s += B64[(n >> 18) & 63] + B64[(n >> 12) & 63] + (i + 1 < b.length ? B64[(n >> 6) & 63] : '=') + (i + 2 < b.length ? B64[n & 63] : '=');
  }
  return s;
}
function fromB64(s: string): Uint8Array {
  const clean = s.replace(/=+$/, '');
  const out = new Uint8Array(Math.floor((clean.length * 3) / 4));
  let o = 0;
  for (let i = 0; i < clean.length; i += 4) {
    const n = (B64.indexOf(clean[i]) << 18) | (B64.indexOf(clean[i + 1]) << 12) |
      ((B64.indexOf(clean[i + 2]) & 63) << 6) | (B64.indexOf(clean[i + 3]) & 63);
    if (o < out.length) out[o++] = (n >> 16) & 255;
    if (o < out.length) out[o++] = (n >> 8) & 255;
    if (o < out.length) out[o++] = n & 255;
  }
  return out;
}
