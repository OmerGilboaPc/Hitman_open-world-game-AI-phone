/**
 * Zone graph for the hotel: which zone a point is in, and which zones are potentially visible
 * from the camera (portal culling through doorways and openings).
 *
 * Pure logic (no three.js scene access) so it can be unit tested; the frustum test is injected.
 */

export interface Box3Like {
  min: number[];
  max: number[];
}

export interface ZoneDef {
  label: string;
  file: string;
  boxes: Box3Like[];
  level: number;
  probe: { file: string; position: [number, number, number]; box: Box3Like };
  /** exposure grade for this zone's baked light and reflections (1 = as baked) */
  gain?: number;
}

export interface PortalDef {
  a: string;
  b: string;
  door: string | null;
  min: number[];
  max: number[];
}

export function inBox(b: Box3Like, x: number, y: number, z: number, pad = 0): boolean {
  return (
    x >= b.min[0] - pad && x <= b.max[0] + pad &&
    y >= b.min[1] - pad && y <= b.max[1] + pad &&
    z >= b.min[2] - pad && z <= b.max[2] + pad
  );
}

/**
 * Zone containing the point. `prev` wins ties (keeps the answer stable inside door reveals where
 * two zones' boxes touch); returns null when the point is in no zone (e.g. inside a wall).
 */
export function zoneAt(
  zones: Record<string, ZoneDef>, x: number, y: number, z: number, prev: string | null = null,
): string | null {
  if (prev && zones[prev] && zones[prev].boxes.some((b) => inBox(b, x, y, z))) return prev;
  let best: string | null = null;
  let bestVol = Infinity;
  for (const [id, zd] of Object.entries(zones)) {
    for (const b of zd.boxes) {
      if (!inBox(b, x, y, z)) continue;
      // nested boxes (an elevator car inside a hall): prefer the smallest
      const vol = (b.max[0] - b.min[0]) * (b.max[1] - b.min[1]) * (b.max[2] - b.min[2]);
      if (vol < bestVol) {
        bestVol = vol;
        best = id;
      }
    }
  }
  return best;
}

/**
 * Breadth-first search through portals. A portal is traversed when its door is open (or it has
 * no door) and its opening is inside the view (inView). `maxDepth` bounds the chain of rooms.
 */
export function visibleZones(
  start: string[],
  portals: PortalDef[],
  isOpen: (door: string) => boolean,
  inView: (p: PortalDef) => boolean,
  maxDepth = 3,
): Set<string> {
  const seen = new Set<string>(start);
  let frontier = [...start];
  for (let depth = 0; depth < maxDepth && frontier.length; depth++) {
    const next: string[] = [];
    for (const z of frontier) {
      for (const p of portals) {
        let other: string | null = null;
        if (p.a === z) other = p.b;
        else if (p.b === z) other = p.a;
        if (!other || seen.has(other)) continue;
        if (p.door && !isOpen(p.door)) continue;
        if (!inView(p)) continue;
        seen.add(other);
        next.push(other);
      }
    }
    frontier = next;
  }
  return seen;
}

export interface CeilingRegion {
  min: [number, number];
  max: [number, number];
  y0: number;
  y1: number;
  h: number;
}

/** Lowest ceiling over (x, z) for a character standing at height y (camera clamp). */
export function ceilingAt(regions: CeilingRegion[], x: number, y: number, z: number, fallback = 7.0): number {
  let best = Infinity;
  for (const r of regions) {
    if (x < r.min[0] || x > r.max[0] || z < r.min[1] || z > r.max[1]) continue;
    if (y < r.y0 || y > r.y1) continue;
    if (r.h < best) best = r.h;
  }
  return best === Infinity ? fallback : best;
}
