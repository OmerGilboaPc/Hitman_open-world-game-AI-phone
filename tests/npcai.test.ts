/** Milestone 3 NPC AI: schedules, reservations, clock, crowd steering, animation state machine. */
import { describe, expect, it } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import { GameClock, nextActivity, Reservations, type Plan, type Spot } from '../src/ai/Schedule';
import { steer, timeToCollision, type CrowdBody } from '../src/ai/Crowd';
import { NpcAnimator, SIT_TIME, type AnimTarget } from '../src/ai/NpcAnimator';
import { buildPopulation, WANDERERS, type PopNpc, type PopSeat } from '../src/ai/Population';

const spot = (id: string, pose: Spot['pose'] = 'sit_table', venue = 'bar'): Spot =>
  ({ id, x: 0, y: 0, z: 0, rotY: 0, zone: venue, pose, cap: 1, venue, public: true });
let s = 7;
const rnd = () => ((s = (s * 16807) % 2147483647) - 1) / 2147483646;

describe('schedules', () => {
  it('a seat holds one person', () => {
    const r = new Reservations();
    const a = spot('a');
    expect(r.claim(a, 'x')).toBe(true);
    expect(r.claim(a, 'y')).toBe(false);
    expect(r.claim(a, 'x')).toBe(true);
    r.release(a, 'x');
    expect(r.claim(a, 'y')).toBe(true);
  });

  it('wanderers never pick an occupied seat and leave their current spot', () => {
    const r = new Reservations();
    const spots = [spot('s1'), spot('s2'), spot('s3')];
    const home = { spot: spot('home', 'stand', 'lobby'), anims: ['idle'], duration: [1, 2] as [number, number] };
    const plans: Plan[] = [0, 1, 2, 3].map(() => ({ kind: 'wander', home: { ...home, spot: { ...home.spot } }, venues: ['bar'], homeWeight: 0 }));
    const clock = new GameClock();
    const got = plans.map((p, i) => nextActivity(p, `n${i}`, spots, r, clock, rnd));
    const seats = got.filter((a) => a.spot.venue === 'bar').map((a) => a.spot.id);
    expect(new Set(seats).size).toBe(seats.length);
    expect(seats.length).toBe(3);
    const again = nextActivity(plans[0], 'n0', spots, r, clock, rnd, undefined, got[0]);
    expect(again.spot.id).not.toBe(got[0].spot.id);
  });

  it('cycles staff rounds in order', () => {
    const steps = ['a', 'b', 'c'].map((id) => ({ spot: spot(id, 'stand'), anims: ['idle'], duration: [1, 1] as [number, number] }));
    const p: Plan = { kind: 'cycle', steps, index: 0, loop: true };
    const ids = [1, 2, 3, 4].map(() => nextActivity(p, 'w', [], new Reservations(), new GameClock(), rnd).spot.id);
    expect(ids).toEqual(['b', 'c', 'a', 'b']);
  });

  it('game clock starts in the evening and handles windows over midnight', () => {
    const c = new GameClock();
    expect(c.label()).toBe('19:30');
    c.update(90);
    expect(c.label()).toBe('21:00');
    expect(c.within([20 * 60, 2 * 60])).toBe(true);
    expect(c.within([6 * 60, 11 * 60])).toBe(false);
  });

  it('builds plans for every manifest NPC; diners sit at exported seats', () => {
    const m = JSON.parse(fs.readFileSync(path.join(path.dirname(new URL(import.meta.url).pathname), '..', 'public', 'assets', 'hotel', 'manifest.json'), 'utf8')) as { npcs: PopNpc[]; seats: PopSeat[] };
    const { plans, spots } = buildPopulation(m.npcs, m.seats);
    expect(plans.size).toBe(m.npcs.length);
    for (const id of WANDERERS) expect(plans.get(id)?.kind, id).toBe('wander');
    const diner = plans.get('diner_a')!;
    expect(diner.kind).toBe('fixed');
    if (diner.kind === 'fixed') expect(diner.home.spot.id.startsWith('restaurant:')).toBe(true);
    expect(spots.filter((x) => x.public && x.pose !== 'stand').length).toBeGreaterThan(20);
  });
});

describe('crowd steering', () => {
  it('time to collision', () => {
    expect(timeToCollision(2, 0, 1, 0, 0.5)).toBeCloseTo(1.5);
    expect(timeToCollision(2, 0, -1, 0, 0.5)).toBe(Infinity);
    expect(timeToCollision(0.2, 0, 0, 0, 0.5)).toBe(0);
  });

  it('two people walking head-on pass without touching, on opposite sides', () => {
    const a: CrowdBody = { x: -4, z: 0, vx: 0, vz: 0, r: 0.28, y: 0 };
    const b: CrowdBody = { x: 4, z: 0.02, vx: 0, vz: 0, r: 0.28, y: 0 };
    const out = { vx: 0, vz: 0 };
    let minD = Infinity;
    const dt = 1 / 30;
    for (let i = 0; i < 400; i++) {
      for (const [me, gx] of [[a, 5], [b, -5]] as const) {
        const dx = gx - me.x;
        const pref = Math.sign(dx) * 1.3;
        steer(me, pref, -me.z * 0.5, [a, b], out);
        me.vx = out.vx;
        me.vz = out.vz;
      }
      for (const me of [a, b]) {
        me.x += me.vx * dt;
        me.z += me.vz * dt;
      }
      minD = Math.min(minD, Math.hypot(a.x - b.x, a.z - b.z));
    }
    expect(minD).toBeGreaterThan(0.56);
    expect(a.x).toBeGreaterThan(3.5);
    expect(b.x).toBeLessThan(-3.5);
  });

  it('walks around somebody standing in the way', () => {
    const a: CrowdBody = { x: -3, z: 0, vx: 0, vz: 0, r: 0.28, y: 0 };
    const st: CrowdBody = { x: 0, z: 0, vx: 0, vz: 0, r: 0.3, y: 0 };
    const out = { vx: 0, vz: 0 };
    let minD = Infinity;
    for (let i = 0; i < 300; i++) {
      steer(a, 1.3, -a.z * 0.4, [a, st], out);
      a.x += out.vx / 30;
      a.z += out.vz / 30;
      minD = Math.min(minD, Math.hypot(a.x, a.z));
    }
    expect(minD).toBeGreaterThan(0.55);
    expect(a.x).toBeGreaterThan(2);
  });

  it('ignores people on another storey', () => {
    const a: CrowdBody = { x: 0, z: 0, vx: 0, vz: 0, r: 0.28, y: 0 };
    const up: CrowdBody = { x: 0.8, z: 0, vx: 0, vz: 0, r: 0.28, y: 4 };
    const out = { vx: 0, vz: 0 };
    steer(a, 1.3, 0, [a, up], out);
    expect(out.vx).toBeCloseTo(1.3);
    expect(out.vz).toBeCloseTo(0);
  });
});

describe('npc animator', () => {
  const fake = (): AnimTarget & { log: string[]; scale: number } => {
    const clips = new Set(['idle', 'idle_b', 'idle_look', 'walk', 'walk_slow', 'sit_table', 'sit_table_look', 'talk']);
    const t = {
      log: [] as string[],
      scale: 1,
      clipSpeed: new Map([['walk', 1.3], ['walk_slow', 0.8]]),
      has: (n: string) => clips.has(n),
      play: (n: string, _f?: number, k = 1) => {
        t.log.push(n);
        t.scale = k;
      },
      setTimeScale: (k: number) => (t.scale = k),
    };
    return t;
  };

  it('walk picks the clip by speed and matches its rate', () => {
    const f = fake();
    const a = new NpcAnimator(f, rnd);
    a.walk(1.3);
    expect(f.log.at(-1)).toBe('walk');
    expect(f.scale).toBeCloseTo(1);
    a.walk(0.6);
    expect(f.log.at(-1)).toBe('walk_slow');
    expect(f.scale).toBeCloseTo(0.75);
    a.walk(3);
    expect(f.scale).toBeLessThanOrEqual(1.3);
  });

  it('sit down -> seated variations stay seated -> stand up -> idle', () => {
    const f = fake();
    const a = new NpcAnimator(f, rnd);
    a.sitDown(['sit_table', 'sit_table_look', 'missing']);
    expect(a.state).toBe('sitDown');
    expect(a.busy).toBe(true);
    a.update(SIT_TIME + 0.01);
    expect(a.state).toBe('seated');
    for (let i = 0; i < 200; i++) a.update(0.5);
    expect(f.log.slice(1).every((c) => c.startsWith('sit_table'))).toBe(true);
    a.standUp();
    a.update(SIT_TIME + 0.01);
    expect(a.state).toBe('idle');
    expect(f.log.at(-1)).toBe('idle');
  });

  it('falls back to idle for clips a character lacks', () => {
    const f = fake();
    const a = new NpcAnimator(f, rnd);
    a.perform(['newspaper']);
    expect(f.log.at(-1)).toBe('idle');
    a.hesitate();
    expect(a.state).toBe('hesitate');
  });
});
