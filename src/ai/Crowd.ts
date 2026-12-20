/**
 * Crowd steering (Milestone 3): local avoidance between people walking the nav grid.
 *
 * Predictive (time-to-collision) avoidance, in the spirit of RVO / Karamouzas et al.: for each
 * neighbour on a collision course within the horizon, the agent turns away from the predicted
 * contact point (always passing on its right when head-on, so two people agree on a side) and
 * slows down in proportion to how soon contact would be. Standing people are static obstacles.
 * The result is then constrained to the nav grid by the caller (slide along walls).
 *
 * Pure 2-D maths on plain numbers; no three.js.
 */

export interface CrowdBody {
  x: number;
  z: number;
  vx: number;
  vz: number;
  r: number;
  /** same storey check */
  y: number;
}

export const HORIZON = 2.2;
const SEP = 0.08;

/** Time until two discs touch moving at constant relative velocity, or Infinity. */
export function timeToCollision(px: number, pz: number, vx: number, vz: number, R: number): number {
  // relative position p (other - self), relative velocity v (self - other)
  const a = vx * vx + vz * vz;
  const b = px * vx + pz * vz;
  const c = px * px + pz * pz - R * R;
  if (c < 0) return 0; // already overlapping
  if (a < 1e-8 || b <= 0) return Infinity;
  const disc = b * b - a * c;
  if (disc <= 0) return Infinity;
  return (b - Math.sqrt(disc)) / a;
}

/**
 * Steered velocity for `self` wanting `pref` (vx, vz), given neighbours. Writes into out.
 * Returns the smallest time to collision seen (for animation: hesitate when tiny).
 */
export function steer(
  self: CrowdBody,
  prefX: number,
  prefZ: number,
  others: readonly CrowdBody[],
  out: { vx: number; vz: number },
): number {
  const speed = Math.hypot(prefX, prefZ);
  let fx = 0;
  let fz = 0;
  let slow = 1;
  let minT = Infinity;
  for (const o of others) {
    if (o === self || Math.abs(o.y - self.y) > 1.2) continue;
    const px = o.x - self.x;
    const pz = o.z - self.z;
    const d = Math.hypot(px, pz);
    if (d > HORIZON + speed * HORIZON) continue;
    const R = self.r + o.r + SEP;
    if (d < R) {
      // overlapping: separate firmly
      const k = (R - d) / R + 0.5;
      fx -= (px / (d || 1)) * k * 2;
      fz -= (pz / (d || 1)) * k * 2;
      slow = Math.min(slow, 0.4);
      minT = 0;
      continue;
    }
    const rvx = prefX - o.vx;
    const rvz = prefZ - o.vz;
    const t = timeToCollision(px, pz, rvx, rvz, R);
    if (t > HORIZON) continue;
    minT = Math.min(minT, t);
    // predicted relative offset at contact, push away from it
    let cx = px - rvx * t;
    let cz = pz - rvz * t;
    let cl = Math.hypot(cx, cz);
    if (cl < 1e-3) {
      // dead centre (head-on): pass on the right of our heading
      cx = prefZ;
      cz = -prefX;
      cl = Math.hypot(cx, cz) || 1;
    }
    const w = (HORIZON - t) / (t + 0.25);
    // push sideways only (perpendicular to where we want to go), so avoidance turns rather
    // than reverses; a contact dead ahead passes on our right
    const ux = speed > 1e-3 ? prefX / speed : 0;
    const uz = speed > 1e-3 ? prefZ / speed : 0;
    let side = -(cx * -uz + cz * ux) / cl; // >0: push to the left normal (-uz, ux)
    if (Math.abs(side) < 0.15) side = -0.6;
    fx += -uz * side * w;
    fz += ux * side * w;
    // somebody standing right in front: slow to let the sidestep work
    slow = Math.min(slow, 0.35 + 0.65 * Math.min(1, t / HORIZON));
  }
  let vx = prefX * slow + fx * 0.6;
  let vz = prefZ * slow + fz * 0.6;
  const v = Math.hypot(vx, vz);
  const cap = Math.max(speed, 0.6);
  if (v > cap) {
    vx *= cap / v;
    vz *= cap / v;
  }
  out.vx = vx;
  out.vz = vz;
  return minT;
}
