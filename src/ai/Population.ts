/**
 * Builds the evening's schedules from the level manifest (Milestone 3):
 * spots (seats, NPC home poses, route stops) and a plan per NPC.
 *
 * - Staff on rounds (waiters, guards, porter, housekeeping, chefs): a cycle of their authored
 *   stops, walked with the nav grid now instead of straight lines.
 * - Guests marked as wanderers move between venues (lobby, bar, restaurant): they leave their
 *   table, walk over, take a free seat or a standing spot, and later move on or return.
 * - Everyone else holds their post with performance variations.
 */
import type { Activity, Plan, Spot } from './Schedule';
import { SEAT_ANIMS } from './Schedule';
import { family } from './NpcAnimator';

export interface PopNpc {
  id: string;
  anim: string;
  position: [number, number, number];
  rotY: number;
  zone: string;
  behavior?:
    | { type: 'idle'; anims?: string[]; hold?: [number, number] }
    | {
        type: 'route';
        points: { p: [number, number, number]; wait?: [number, number]; anims?: string[]; face?: number; door?: string }[];
        loop?: boolean;
        start?: number;
      };
}
export interface PopSeat {
  id: string;
  pose: string;
  position: [number, number, number];
  rotY: number;
  zone: string;
}

export const WANDER_VENUES = ['lobby', 'bar', 'restaurant'];
/** Guests that move between venues during the evening. */
export const WANDERERS = new Set([
  'guest_queue', 'guest_window', 'guest_armchair', 'bar_guest_a', 'bar_guest_d', 'bar_guest_g',
  'diner_d', 'diner_i', 'diner_j',
]);

export const IDLE_SETS: Record<string, string[]> = {
  idle: ['idle', 'idle_b', 'idle_look', 'idle_c'],
  idle_b: ['idle_b', 'idle', 'idle_look_b'],
  idle_look: ['idle_look', 'idle', 'idle_look_b', 'idle_b'],
  wait: ['wait', 'wait_b', 'idle_look'],
  talk: ['talk', 'idle_b', 'talk_b', 'idle', 'talk_relaxed'],
  talk_b: ['talk_b', 'talk', 'idle_b', 'talk_relaxed'],
  phone: ['phone', 'text', 'idle_look'],
  sit_table: SEAT_ANIMS.sit_table,
  sit_idle: SEAT_ANIMS.sit_idle,
  sit_relaxed: ['sit_relaxed', 'sit_idle', 'sit_look'],
  drink: ['drink', 'drinking', 'drink', 'idle_look'],
  documents: ['documents', 'clipboard', 'documents', 'idle_b'],
  newspaper: ['newspaper'],
};

const PUBLIC_SEAT_ZONES = new Set(['restaurant', 'bar', 'lobby']);

function poseOf(anim: string): Spot['pose'] {
  const f = family(anim);
  return f === 'sit_table' ? 'sit_table' : f === 'sit' ? 'sit_idle' : 'stand';
}

export function buildPopulation(npcs: PopNpc[], seats: PopSeat[]): { spots: Spot[]; plans: Map<string, Plan> } {
  const spots: Spot[] = seats.map((s) => ({
    id: s.id,
    x: s.position[0],
    y: s.position[1],
    z: s.position[2],
    rotY: s.rotY,
    zone: s.zone,
    pose: s.pose === 'sit_table' ? 'sit_table' : 'sit_idle',
    cap: 1,
    venue: s.zone,
    public: PUBLIC_SEAT_ZONES.has(s.zone),
  }));
  const plans = new Map<string, Plan>();
  for (const n of npcs) {
    const b = n.behavior;
    if (b?.type === 'route' && b.points.length) {
      const steps: Activity[] = b.points.map((pt, i) => ({
        spot: {
          id: `${n.id}#${i}`, x: pt.p[0], y: pt.p[1], z: pt.p[2],
          rotY: pt.face ?? NaN, zone: n.zone, pose: 'stand', cap: 1, venue: n.zone, public: false,
        },
        anims: pt.anims?.length ? pt.anims : ['idle'],
        duration: pt.wait ?? [2, 5],
        door: pt.door,
      }));
      plans.set(n.id, { kind: 'cycle', steps, index: (b.start ?? 0) % steps.length, loop: b.loop !== false });
      continue;
    }
    const pose = poseOf(n.anim);
    // seated at an exported seat? then home is that seat
    let spot = pose === 'stand' ? undefined : spots.find((s) => Math.hypot(s.x - n.position[0], s.z - n.position[2]) < 0.15);
    if (!spot) {
      spot = {
        id: `home:${n.id}`, x: n.position[0], y: n.position[1], z: n.position[2], rotY: n.rotY,
        zone: n.zone, pose, cap: 1, venue: n.zone, public: WANDERERS.has(n.id) && WANDER_VENUES.includes(n.zone),
      };
      spots.push(spot);
    } else if (pose !== spot.pose) spot.pose = pose;
    const anims = b?.type === 'idle' && b.anims?.length ? b.anims : IDLE_SETS[n.anim] ?? [n.anim];
    const home: Activity = { spot, anims: anims.filter((a) => family(a) === family(n.anim)), duration: [60, 160] };
    if (!home.anims.length) home.anims = [n.anim];
    plans.set(n.id, WANDERERS.has(n.id)
      ? { kind: 'wander', home, venues: WANDER_VENUES, homeWeight: 0.35 }
      : { kind: 'fixed', home });
  }
  return { spots, plans };
}
