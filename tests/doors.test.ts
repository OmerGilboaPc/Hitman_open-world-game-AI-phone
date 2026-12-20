import { describe, expect, it } from 'vitest';
import * as THREE from 'three';
import { CollisionWorld, type AABB } from '../src/world/Collision';
import { DoorSystem, leafSegment, type DoorDef } from '../src/world/Doors';

/** A 1 m single door in a wall along z (x = 0), hinged at z = -0.5, swinging toward +x. */
function world(extra: Partial<DoorDef> = {}) {
  const colliders: AABB[] = [{ min: [-0.15, 0, -0.5], max: [0.15, 2.4, 0.5], kind: 'door' }];
  const collision = new CollisionWorld(colliders, [{ type: 'flat', min: [-10, -10], max: [10, 10], h: 0 }]);
  const def: DoorDef = {
    id: 'd', zones: ['a', 'b'], kind: 'swing', label: 'Door', center: [0, 0, 0], radius: 1.8, collider: 0,
    swing: 'single',
    leaves: [{ node: 'leaf', hinge: [0.13, 0, -0.5], open: Math.PI / 2, dir: [0, 1], width: 1, thick: 0.05, height: 2.2 }],
    ...extra,
  };
  const doors = new DoorSystem([def], collision);
  const leaf = new THREE.Object3D();
  doors.bind((n) => (n === 'leaf' ? leaf : undefined));
  doors.loadedZones.add('a');
  doors.loadedZones.add('b');
  return { doors, collision, leaf, def };
}
const run = (doors: DoorSystem, at: THREE.Vector3, seconds: number) => {
  for (let t = 0; t < seconds; t += 1 / 60) doors.update(1 / 60, [{ x: at.x, y: at.y, z: at.z, r: 0.3 }]);
};

describe('single-swing doors', () => {
  it('open toward their authored side whichever side you come from', () => {
    for (const x of [-1.3, 1.6]) {
      const { doors, leaf } = world();
      run(doors, new THREE.Vector3(x, 0, 0), 2);
      const d = doors.doors.get('d')!;
      expect(d.t).toBe(1);
      expect(d.sign).toBe(1);
      expect(leaf.rotation.y).toBeCloseTo(Math.PI / 2, 3);
    }
  });
  it('the open leaf lies on the swing side, clear of the opening', () => {
    const { def } = world();
    const [ax, , bx] = leafSegment(def.leaves[0], def.center, Math.PI / 2);
    expect(Math.min(ax, bx)).toBeGreaterThan(0.1);
  });
  it('stops against someone standing in its sweep instead of passing through them', () => {
    const { doors } = world();
    // on the swing side, 0.6 m from the hinge at 45 degrees
    run(doors, new THREE.Vector3(0.13 + 0.42, 0, -0.5 + 0.42), 3);
    const d = doors.doors.get('d')!;
    expect(d.t).toBeGreaterThan(0.05);
    expect(d.t).toBeLessThan(0.75);
    expect(d.blocked).toBe(true);
  });
  it('is solid while open: the player is pushed out of the leaf', () => {
    const { doors, collision } = world();
    run(doors, new THREE.Vector3(-1.3, 0, 0), 2);
    // the open leaf runs from the hinge (0.13, -0.5) to (1.13, -0.5)
    const p = { x: 0.7, y: 0, z: -0.6 };
    collision.resolveCylinder(p, 0.3, 1.8, 0.35);
    expect(p.z).toBeLessThan(-0.8);
  });
  it('does not swing open into someone walking past or standing with their back to it on its swing side', () => {
    // fx/fz: facing; standing with the back to the door (facing +x, away from it)
    const at = (x: number, z: number, vx: number, vz: number, fx = 1, fz = 0) => ({ x, y: 0, z, r: 0.3, vx, vz, fx, fz });
    const still = world();
    for (let t = 0; t < 2; t += 1 / 60) still.doors.update(1 / 60, [at(1.2, 0, 0, 0)]);
    expect(still.doors.doors.get('d')!.t).toBe(0);
    // standing facing the door: it opens for them
    const facing = world();
    for (let t = 0; t < 2; t += 1 / 60) facing.doors.update(1 / 60, [at(2.2, 0, 0, 0, -1, 0)]);
    expect(facing.doors.doors.get('d')!.t).toBe(1);
    const passing = world();
    for (let t = 0; t < 2; t += 1 / 60) passing.doors.update(1 / 60, [at(1.2, 0, 0, 1.4)]);
    expect(passing.doors.doors.get('d')!.t).toBe(0);
    // heading into the doorway: the door opens (early, so the leaf is out of the way in time)
    const heading = world();
    for (let t = 0; t < 2; t += 1 / 60) heading.doors.update(1 / 60, [at(2.2, 0, -1.4, 0)]);
    expect(heading.doors.doors.get('d')!.t).toBe(1);
    // from the push side it opens for anyone close by, as before
    const push = world();
    for (let t = 0; t < 2; t += 1 / 60) push.doors.update(1 / 60, [at(-1.2, 0, 0, 0)]);
    expect(push.doors.doors.get('d')!.t).toBe(1);
  });
  it('holds back someone stepping into the part of the sweep the leaf has yet to cover', () => {
    const { doors } = world();
    // pushed open from the far side, then sampled mid-swing
    for (let t = 0; t < 0.2; t += 1 / 60) doors.update(1 / 60, [{ x: -1.3, y: 0, z: 0, r: 0.3 }]);
    const d = doors.doors.get('d')!;
    expect(d.t).toBeGreaterThan(0.05);
    expect(d.t).toBeLessThan(0.5);
    const at = (k: number) => ({ x: 0.13 + 0.707 * k, y: 0, z: -0.5 + 0.707 * k }); // 45 degrees, k m from the hinge
    const inward = at(0.9);
    expect(doors.keepClear(at(1.1).x, at(1.1).z, inward, 0.3, 1 / 60)).toBe(true);
    expect(inward.x).toBeCloseTo(at(1.1).x, 6);
    const outward = at(1.1);
    expect(doors.keepClear(at(0.9).x, at(0.9).z, outward, 0.3, 1 / 60)).toBe(false);
    // once the leaf has swung past (fully open), nobody is held
    for (let t = 0; t < 2; t += 1 / 60) doors.update(1 / 60, [{ x: -1.3, y: 0, z: 0, r: 0.3 }]);
    expect(doors.keepClear(at(1.1).x, at(1.1).z, at(0.9), 0.3, 1 / 60)).toBe(false);
  });
  it('frees the doorway while open and closes (blocking it again) once everyone has left', () => {
    const { doors, collision } = world();
    run(doors, new THREE.Vector3(-1.3, 0, 0), 2);
    expect(collision.enabled[0]).toBe(0);
    run(doors, new THREE.Vector3(-6, 0, 0), 4);
    expect(doors.doors.get('d')!.t).toBe(0);
    expect(collision.enabled[0]).toBe(1);
  });
});

describe('double-acting doors', () => {
  it('open away from whoever pushes them', () => {
    for (const [x, sign] of [[-1.3, 1], [1.3, -1]] as const) {
      const { doors } = world({ swing: 'double' });
      run(doors, new THREE.Vector3(x, 0, 0), 2);
      expect(doors.doors.get('d')!.sign).toBe(sign);
    }
  });
});
