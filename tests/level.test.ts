/**
 * Checks on the shipped level manifest (public/assets/hotel/manifest.json), or on another one
 * given in LEVEL_MANIFEST (e.g. a fresh build/hotel/manifest.json before it is optimised):
 *
 * - every hinged leaf swings clear of walls, jambs and furniture (single doors one way, double-
 *   acting doors both ways)
 * - every NPC walking route runs over walkable floor and clear of solid and furniture colliders,
 *   and does not run through another NPC standing still
 * - standing NPCs are not inside furniture
 */
import { describe, expect, it } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';

interface Box { min: number[]; max: number[]; kind: string }
interface Walk { type: string; min: number[]; max: number[]; h?: number; h0?: number; h1?: number }
interface Leaf { node: string; hinge?: number[]; open?: number; dir?: number[]; width?: number; thick?: number; height?: number }
interface Door { id: string; kind: string; locked?: boolean; swing?: string; collider: number; leaves: Leaf[] }
interface RoutePoint { p: number[]; door?: string }
interface Npc { id: string; anim: string; position: number[]; behavior?: { type: string; points?: RoutePoint[] } }

const here = path.dirname(new URL(import.meta.url).pathname);
const file = process.env.LEVEL_MANIFEST ?? path.join(here, '..', 'public', 'assets', 'hotel', 'manifest.json');
const m = JSON.parse(fs.readFileSync(file, 'utf8')) as {
  colliders: Box[]; walkable: Walk[]; doors: Door[]; npcs: Npc[];
};
const NPC_R = 0.28;

const blocking = (b: Box) => b.kind === 'solid' || b.kind === 'prop';
const inBox = (b: Box, x: number, z: number, r: number) =>
  x > b.min[0] - r && x < b.max[0] + r && z > b.min[2] - r && z < b.max[2] + r;
const yOverlap = (b: Box, y0: number, y1: number) => b.max[1] > y0 && b.min[1] < y1;
const onWalkable = (x: number, z: number, y: number) =>
  m.walkable.some((w) => x >= w.min[0] - 0.01 && x <= w.max[0] + 0.01 && z >= w.min[1] - 0.01 && z <= w.max[1] + 0.01 &&
    Math.abs((w.h ?? Math.min(w.h0 ?? 0, w.h1 ?? 0)) - y) < 1.6);

describe('door leaves', () => {
  const hinged = m.doors.filter((d) => d.kind === 'swing' && !d.locked);
  it('carry hinge metadata (pivot, closed direction, size)', () => {
    for (const d of hinged) for (const l of d.leaves) {
      expect(l.dir, d.id).toBeDefined();
      expect(l.width, d.id).toBeGreaterThan(0.3);
      expect(Math.abs(l.open ?? 0), d.id).toBeLessThanOrEqual(Math.PI / 2 + 1e-3);
    }
  });
  it('swing clear of walls, jambs and furniture', () => {
    const hits: string[] = [];
    for (const d of hinged) {
      const signs = (d.swing ?? 'double') === 'double' ? [1, -1] : [1];
      d.leaves.forEach((l, li) => {
        if (!l.dir || !l.hinge) return;
        const [hx, hy, hz] = l.hinge;
        for (const sg of signs) {
          for (let k = 1; k <= 18; k++) {
            const a = (l.open ?? 0) * sg * k / 18;
            const tx = l.dir[0] * Math.cos(a) + l.dir[1] * Math.sin(a);
            const tz = -l.dir[0] * Math.sin(a) + l.dir[1] * Math.cos(a);
            for (let j = 1; j < 20; j++) {
              const u = 0.04 + ((l.width ?? 0) - 0.08) * j / 20;
              const px = hx + tx * u;
              const pz = hz + tz * u;
              m.colliders.forEach((b, ci) => {
                if (ci === d.collider || !blocking(b) || !yOverlap(b, hy + 0.15, hy + (l.height ?? 2) - 0.1)) return;
                if (inBox(b, px, pz, 0)) hits.push(`${d.id}/${li} @${Math.round((a * 180) / Math.PI)}deg -> collider ${ci}`);
              });
            }
          }
        }
      });
    }
    expect([...new Set(hits)]).toEqual([]);
  });
});

describe('NPC routes', () => {
  const routed = m.npcs.filter((n) => n.behavior?.type === 'route');
  const still = m.npcs.filter((n) => n.behavior?.type !== 'route');
  it('the hotel is populated with working staff and guests', () => {
    expect(m.npcs.length).toBeGreaterThanOrEqual(40);
    expect(routed.length).toBeGreaterThanOrEqual(10);
  });
  it('run over walkable floor, clear of walls, furniture and people standing still', () => {
    const bad: string[] = [];
    for (const n of routed) {
      const pts = n.behavior!.points!;
      for (let i = 0; i < pts.length; i++) {
        const a = pts[i].p;
        const b = pts[(i + 1) % pts.length].p;
        const len = Math.hypot(b[0] - a[0], b[2] - a[2]);
        const steps = Math.max(2, Math.ceil(len / 0.1));
        for (let s = 0; s <= steps; s++) {
          const x = a[0] + ((b[0] - a[0]) * s) / steps;
          const z = a[2] + ((b[2] - a[2]) * s) / steps;
          const y = a[1];
          if (!onWalkable(x, z, y)) bad.push(`${n.id} seg ${i}: off the floor at (${x.toFixed(2)}, ${z.toFixed(2)})`);
          m.colliders.forEach((c, ci) => {
            // a closed door's own collider is opened by the NPC on its way through
            if (!blocking(c) || !yOverlap(c, y + 0.2, y + 1.6)) return;
            if (inBox(c, x, z, NPC_R - 0.04)) bad.push(`${n.id} seg ${i}: collider ${ci} (${c.kind}) at (${x.toFixed(2)}, ${z.toFixed(2)})`);
          });
          for (const o of still) {
            if (Math.abs(o.position[1] - y) > 1) continue;
            if (Math.hypot(o.position[0] - x, o.position[2] - z) < NPC_R * 2 - 0.05) bad.push(`${n.id} seg ${i}: walks through ${o.id}`);
          }
        }
      }
    }
    expect([...new Set(bad.map((s) => s.replace(/ at \(.*\)$/, '')))]).toEqual([]);
  });
  it('standing NPCs are not inside furniture', () => {
    const bad: string[] = [];
    for (const n of still) {
      if (n.anim.startsWith('sit')) continue;
      const [x, y, z] = n.position;
      m.colliders.forEach((c, ci) => {
        if (blocking(c) && yOverlap(c, y + 0.2, y + 1.6) && inBox(c, x, z, 0.12)) bad.push(`${n.id} in collider ${ci}`);
      });
    }
    expect(bad).toEqual([]);
  });
});
