/** Milestone 3 NPC navigation grid, on the shipped manifest and baked nav.json. */
import { describe, expect, it } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import { bakeNav, NavGrid, npcDoor, type NavSource } from '../src/ai/NavGrid';

const dir = path.join(path.dirname(new URL(import.meta.url).pathname), '..', 'public', 'assets', 'hotel');
const m = JSON.parse(fs.readFileSync(path.join(dir, 'manifest.json'), 'utf8')) as NavSource & {
  spawn: { position: number[] };
  npcs: { id: string; position: number[] }[];
  doors: (NavSource['doors'][number] & { center: number[] })[];
};
type Door = (typeof m.doors)[number];
const g = new NavGrid(JSON.parse(fs.readFileSync(path.join(dir, 'nav.json'), 'utf8')), m);
const start = g.nearest(m.spawn.position[0], 0, m.spawn.position[2]);

describe('nav grid', () => {
  it('baked file is up to date with the manifest', () => {
    const fresh = bakeNav(m);
    const shipped = JSON.parse(fs.readFileSync(path.join(dir, 'nav.json'), 'utf8'));
    expect(JSON.stringify(fresh)).toBe(JSON.stringify(shipped));
  });

  it('every NPC stands on the grid and can reach the spawn', () => {
    for (const p of m.npcs) {
      const n = g.nearest(p.position[0], p.position[1], p.position[2], 1.0);
      expect(n, p.id).toBeGreaterThanOrEqual(0);
      expect(g.path(n, start), p.id).not.toBeNull();
    }
  });

  it('crosses storeys by the stairs and through unlocked doors', () => {
    const d = m.doors.find((x) => x.id === 'r101') as Door;
    const goal = g.nearest(d.center[0], d.center[1], d.center[2] - 1.2, 0.6);
    const p = g.path(start, goal)!;
    expect(p).not.toBeNull();
    expect(p.points[p.points.length - 1].y).toBeCloseTo(4, 1);
    const ids = p.doors.map((i) => m.doors[i].id);
    expect(ids).toContain('r101');
    for (const i of p.doors) expect(npcDoor(m.doors[i])).toBe(true);
  });

  it('never steps inside a locked or lift door', () => {
    for (const d of m.doors.filter((x) => !npcDoor(x))) {
      const b = m.colliders[d.collider];
      for (let n = 0; n < g.size; n++) {
        const inside = g.x[n] > b.min[0] && g.x[n] < b.max[0] && g.z[n] > b.min[2] && g.z[n] < b.max[2] &&
          g.y[n] > b.min[1] - 0.3 && g.y[n] < b.max[1];
        expect(inside, `${d.id} node ${n}`).toBe(false);
      }
    }
  });

  it('a vetoed door forces a detour or no path', () => {
    const d = m.doors.find((x) => x.id === 'r101') as Door;
    const di = m.doors.indexOf(d);
    const goal = g.nearest(d.center[0], d.center[1], d.center[2] - 1.2, 0.6);
    const p = g.path(start, goal, (i) => i === di);
    expect(p === null || !p.doors.includes(di)).toBe(true);
  });

  it('string-pulled waypoints are few and paths are fast', () => {
    const t = performance.now();
    let pts = 0;
    for (const p of m.npcs) {
      const n = g.nearest(p.position[0], p.position[1], p.position[2], 1.0);
      pts += g.path(start, n)!.points.length;
    }
    expect((performance.now() - t) / m.npcs.length).toBeLessThan(20);
    expect(pts / m.npcs.length).toBeLessThan(12);
  });
});
