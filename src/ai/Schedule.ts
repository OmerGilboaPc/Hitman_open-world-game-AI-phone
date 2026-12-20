/**
 * NPC schedules (Milestone 3): where people spend their evening.
 *
 * - `Spot`: a place an activity happens (a seat, a spot at the bar, a post at the desk, a stop on
 *   a round). Spots come from the level manifest: seats, NPC home poses and route stops.
 * - `Activity`: a spot, a performance set and a duration; optional opening window (game time).
 * - `Plan`: what an NPC picks from next: a fixed cycle (staff rounds) or weighted choices (guests
 *   moving between venues), always able to fall back to their home spot.
 * - `Reservations`: one person per seat; a seat is claimed before walking to it.
 * - `GameClock`: evening time, starting at 19:30, one game minute per real second by default.
 *
 * Pure logic, no three.js, so it is unit tested directly.
 */

export interface Spot {
  id: string;
  x: number;
  y: number;
  z: number;
  /** manifest rotY convention */
  rotY: number;
  zone: string;
  /** seated (sit_table / sit_idle) or standing */
  pose: 'stand' | 'sit_table' | 'sit_idle';
  /** max occupants (seats: 1) */
  cap: number;
  /** venue tag, e.g. 'restaurant', 'bar', 'lobby' */
  venue: string;
  /** public spots any guest may use */
  public: boolean;
}

export interface Activity {
  spot: Spot;
  anims: string[];
  /** seconds (real time) */
  duration: [number, number];
  /** game-time window in minutes after midnight [open, close) */
  window?: [number, number];
  /** a door to pass on the way (staff rounds authored through a door) */
  door?: string;
}

export type Plan =
  | { kind: 'fixed'; home: Activity }
  | { kind: 'cycle'; steps: Activity[]; index: number; loop: boolean }
  | { kind: 'wander'; home: Activity; venues: string[]; homeWeight: number };

export class Reservations {
  private by = new Map<string, Set<string>>();
  claim(spot: Spot, who: string): boolean {
    let s = this.by.get(spot.id);
    if (!s) this.by.set(spot.id, (s = new Set()));
    if (s.has(who)) return true;
    if (s.size >= spot.cap) return false;
    s.add(who);
    return true;
  }
  release(spot: Spot | null | undefined, who: string): void {
    if (spot) this.by.get(spot.id)?.delete(who);
  }
  free(spot: Spot, who?: string): boolean {
    const s = this.by.get(spot.id);
    return !s || s.size < spot.cap || (!!who && s.has(who));
  }
  occupants(spot: Spot): number {
    return this.by.get(spot.id)?.size ?? 0;
  }
}

export class GameClock {
  /** minutes after midnight */
  minutes: number;
  constructor(start = 19 * 60 + 30, /** game minutes per real second */ readonly rate = 1) {
    this.minutes = start;
  }
  update(dt: number): void {
    this.minutes = (this.minutes + dt * this.rate) % 1440;
  }
  label(): string {
    const h = Math.floor(this.minutes / 60);
    const m = Math.floor(this.minutes % 60);
    return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
  }
  within(w?: [number, number]): boolean {
    if (!w) return true;
    const t = this.minutes;
    return w[0] <= w[1] ? t >= w[0] && t < w[1] : t >= w[0] || t < w[1];
  }
}

export type Rng = () => number;

export const SEAT_ANIMS: Record<string, string[]> = {
  sit_table: ['sit_table', 'sit_table_look', 'sit_table', 'sit_table_think'],
  sit_idle: ['sit_idle', 'sit_look', 'sit_relaxed'],
};
const STAND_PUBLIC: string[][] = [
  ['idle_look', 'idle', 'idle_look_b'],
  ['phone', 'text', 'idle_look'],
  ['drink', 'drinking', 'idle_look'],
  ['wait', 'wait_b', 'idle_look'],
];

/**
 * Pick the next activity for a plan. Seats are claimed here; `prev` (the activity being left)
 * is released by the caller once they stand up.
 */
export function nextActivity(
  plan: Plan,
  who: string,
  spots: Spot[],
  res: Reservations,
  clock: GameClock,
  rnd: Rng,
  usable: (s: Spot) => boolean = () => true,
  prev?: Activity | null,
): Activity {
  if (plan.kind === 'fixed') return plan.home;
  if (plan.kind === 'cycle') {
    const n = plan.steps.length;
    if (!plan.loop && plan.index >= n - 1) return plan.steps[n - 1];
    plan.index = (plan.index + 1) % n;
    return plan.steps[plan.index];
  }
  // wander: home, or a free public spot in one of the venues (not where they are now)
  const homeFree = res.free(plan.home.spot, who);
  if (homeFree && prev?.spot.id !== plan.home.spot.id && rnd() < plan.homeWeight && clock.within(plan.home.window)) {
    res.claim(plan.home.spot, who);
    return plan.home;
  }
  const options = spots.filter(
    (s) => s.public && plan.venues.includes(s.venue) && s.id !== prev?.spot.id && res.free(s, who) && usable(s),
  );
  if (options.length) {
    const s = options[Math.floor(rnd() * options.length)];
    if (res.claim(s, who)) {
      const anims = s.pose === 'stand' ? STAND_PUBLIC[Math.floor(rnd() * STAND_PUBLIC.length)] : SEAT_ANIMS[s.pose];
      return { spot: s, anims, duration: s.pose === 'stand' ? [25, 60] : [50, 140] };
    }
  }
  res.claim(plan.home.spot, who);
  return plan.home;
}
