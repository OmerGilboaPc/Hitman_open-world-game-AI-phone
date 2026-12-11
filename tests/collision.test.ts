import { describe, expect, it } from 'vitest';
import { CollisionWorld } from '../src/world/Collision';

const wall = { min: [-1, 0, -5] as [number, number, number], max: [0, 3, 5] as [number, number, number], kind: 'solid' };
const step = { min: [2, 0, -1] as [number, number, number], max: [3, 0.3, 1] as [number, number, number], kind: 'prop' };

const world = new CollisionWorld(
  [wall, step],
  [
    { type: 'flat', min: [-10, -10], max: [10, 10], h: 0 },
    { type: 'flat', min: [5, -2], max: [8, 2], h: 4 },
    { type: 'ramp', min: [4, -2], max: [5, 2], axis: 'x', h0: 0, h1: 4 },
  ],
);

describe('CollisionWorld.resolveCylinder', () => {
  it('pushes a character out of a wall', () => {
    const p = { x: 0.1, y: 0, z: 0 };
    expect(world.resolveCylinder(p, 0.3, 1.8, 0.4)).toBe(true);
    expect(p.x).toBeCloseTo(0.3, 5);
  });

  it('ignores obstacles lower than the step height', () => {
    const p = { x: 2.5, y: 0, z: 0 };
    expect(world.resolveCylinder(p, 0.3, 1.8, 0.4)).toBe(false);
    expect(p.x).toBe(2.5);
  });

  it('handles a centre inside the box', () => {
    const p = { x: -0.9, y: 0, z: 0 };
    world.resolveCylinder(p, 0.3, 1.8, 0.4);
    expect(p.x).toBeCloseTo(-1.3, 5);
  });
});

describe('CollisionWorld.groundHeight', () => {
  it('returns the floor', () => {
    expect(world.groundHeight(0, 0, 0)).toBe(0);
  });

  it('follows a ramp', () => {
    expect(world.groundHeight(4.5, 0, 1.8)).toBeCloseTo(2, 5);
  });

  it('does not snap up to a high platform', () => {
    expect(world.groundHeight(6, 0, 0)).toBe(0);
    expect(world.groundHeight(6, 0, 4)).toBe(4);
  });

  it('returns null outside every walkable surface', () => {
    expect(world.groundHeight(20, 20, 0)).toBeNull();
  });
});

describe('CollisionWorld.raycast', () => {
  it('hits the nearest box face', () => {
    const t = world.raycast(3, 1, 0, -1, 0, 0, 10);
    expect(t).toBeCloseTo(3, 5);
  });

  it('respects the filter', () => {
    const t = world.raycast(5, 0.1, 0, -1, 0, 0, 10, (b) => b.kind !== 'prop');
    expect(t).toBeCloseTo(5, 5);
  });

  it('misses when out of range', () => {
    expect(world.raycast(3, 1, 0, -1, 0, 0, 2)).toBeNull();
  });
});
