import { describe, expect, it } from 'vitest';
import * as THREE from 'three';
import { CollisionWorld, type AABB } from '../src/world/Collision';
import { ceilingAt, visibleZones, zoneAt, type PortalDef, type ZoneDef } from '../src/world/Zones';
import { DoorSystem, swingSignAwayFrom, type DoorDef } from '../src/world/Doors';
import { ElevatorSystem, type ElevatorDef } from '../src/world/Elevators';

const zone = (boxes: [number[], number[]][]): ZoneDef => ({
  label: '',
  file: '',
  level: 0,
  boxes: boxes.map(([min, max]) => ({ min, max })),
  probe: { file: '', position: [0, 0, 0], box: { min: [0, 0, 0], max: [1, 1, 1] } },
});

const zones: Record<string, ZoneDef> = {
  lobby: zone([[[-10, 0, -10], [10, 8, 10]]]),
  bar: zone([[[-20, 0, -5], [-10, 4, 5]]]),
  // an alcove nested inside the lobby volume
  booth: zone([[[8, 0, 8], [10, 3, 10]]]),
  upper: zone([[[-10, 4, 10], [10, 7, 14]]]),
};

describe('zoneAt', () => {
  it('finds the zone containing a point', () => {
    expect(zoneAt(zones, 0, 1, 0)).toBe('lobby');
    expect(zoneAt(zones, -15, 1, 0)).toBe('bar');
    expect(zoneAt(zones, 0, 5, 12)).toBe('upper');
  });
  it('returns null outside every zone', () => {
    expect(zoneAt(zones, 50, 1, 0)).toBeNull();
  });
  it('prefers the smallest of nested boxes', () => {
    expect(zoneAt(zones, 9, 1, 9)).toBe('booth');
  });
  it('keeps the previous zone on a shared boundary', () => {
    expect(zoneAt(zones, -10, 1, 0, 'bar')).toBe('bar');
    expect(zoneAt(zones, -10, 1, 0, 'lobby')).toBe('lobby');
  });
});

describe('visibleZones (portal culling)', () => {
  const portals: PortalDef[] = [
    { a: 'lobby', b: 'bar', door: 'bar_door', min: [-10, 0, -1], max: [-10, 2.5, 1] },
    { a: 'bar', b: 'kitchen', door: null, min: [-20, 0, 4], max: [-19, 2.5, 5] },
    { a: 'kitchen', b: 'store', door: null, min: [-25, 0, 4], max: [-24, 2.5, 5] },
    { a: 'store', b: 'yard', door: null, min: [-30, 0, 4], max: [-29, 2.5, 5] },
  ];
  const all = () => true;
  it('stops at closed doors', () => {
    const v = visibleZones(['lobby'], portals, () => false, all);
    expect([...v]).toEqual(['lobby']);
  });
  it('walks through open doors up to maxDepth', () => {
    const v = visibleZones(['lobby'], portals, () => true, all, 3);
    expect(v.has('bar')).toBe(true);
    expect(v.has('store')).toBe(true);
    expect(v.has('yard')).toBe(false);
  });
  it('skips portals outside the view', () => {
    const v = visibleZones(['lobby'], portals, () => true, (p) => p.b !== 'bar');
    expect([...v]).toEqual(['lobby']);
  });
});

describe('ceilingAt', () => {
  const regions = [
    { min: [-10, -10] as [number, number], max: [10, 10] as [number, number], y0: -1, y1: 3, h: 7 },
    { min: [-10, -10] as [number, number], max: [-5, -5] as [number, number], y0: -1, y1: 3, h: 3.35 },
    { min: [-10, -10] as [number, number], max: [10, 10] as [number, number], y0: 3, y1: 8, h: 7 },
  ];
  it('returns the lowest ceiling over the point at that height', () => {
    expect(ceilingAt(regions, 0, 0, 0)).toBe(7);
    expect(ceilingAt(regions, -7, 0, -7)).toBe(3.35);
    expect(ceilingAt(regions, -7, 4, -7)).toBe(7);
  });
  it('falls back outside all regions', () => {
    expect(ceilingAt(regions, 40, 0, 0, 9)).toBe(9);
  });
});

describe('swingSignAwayFrom', () => {
  // door in the x = 0 plane, hinge at z = -0.5, centre at z = 0; open +90deg swings the tip to -x
  const hinge: [number, number] = [0, -0.5];
  const center: [number, number] = [0, 0];
  const open = Math.PI / 2;
  it('opens away from a person on either side', () => {
    const fromPlusX = swingSignAwayFrom(hinge, center, open, 1, 0);
    const fromMinusX = swingSignAwayFrom(hinge, center, open, -1, 0);
    expect(Math.abs(fromPlusX)).toBe(1);
    expect(fromMinusX).toBe(-fromPlusX);
  });
  it('the chosen sign moves the leaf tip to the far side', () => {
    for (const px of [1, -1]) {
      const sgn = swingSignAwayFrom(hinge, center, open, px, 0);
      const a = open * sgn;
      // leaf vector hinge->centre (0, 0.5) rotated about +Y by a (three.js: x' = x c + z s, z' = -x s + z c)
      const tipX = 0.5 * Math.sin(a);
      expect(Math.sign(tipX)).toBe(-Math.sign(px));
    }
  });
});

function makeDoorWorld(extra: Partial<DoorDef> = {}) {
  const colliders: AABB[] = [{ min: [-0.1, 0, -1], max: [0.1, 2.4, 1], kind: 'door' }];
  const collision = new CollisionWorld(colliders, [{ type: 'flat', min: [-10, -10], max: [10, 10], h: 0 }]);
  const def: DoorDef = {
    id: 'd1',
    zones: ['a', 'b'],
    kind: 'swing',
    label: 'Door',
    leaves: [{ node: 'leaf', hinge: [0, 0, -1], open: Math.PI / 2 }],
    center: [0, 0, 0],
    radius: 1.8,
    collider: 0,
    auto: true,
    ...extra,
  };
  const doors = new DoorSystem([def], collision);
  const leaf = new THREE.Object3D();
  doors.bind((n) => (n === 'leaf' ? leaf : undefined));
  doors.loadedZones.add('a');
  doors.loadedZones.add('b');
  return { doors, collision, leaf };
}

describe('DoorSystem', () => {
  it('opens for a nearby player and disables its collider', () => {
    const { doors, collision, leaf } = makeDoorWorld();
    const p = new THREE.Vector3(1, 0, 0);
    expect(collision.enabled[0]).toBe(1);
    for (let i = 0; i < 60; i++) doors.update(1 / 60, p);
    expect(doors.isFullyOpen('d1')).toBe(true);
    expect(collision.enabled[0]).toBe(0);
    expect(Math.abs(leaf.rotation.y)).toBeCloseTo(Math.PI / 2, 3);
  });
  it('closes after the player leaves and blocks again', () => {
    const { doors, collision } = makeDoorWorld();
    const near = new THREE.Vector3(1, 0, 0);
    const far = new THREE.Vector3(6, 0, 0);
    for (let i = 0; i < 60; i++) doors.update(1 / 60, near);
    for (let i = 0; i < 180; i++) doors.update(1 / 60, far);
    expect(doors.isFullyClosed('d1')).toBe(true);
    expect(collision.enabled[0]).toBe(1);
  });
  it('never closes onto a player standing in the doorway', () => {
    const { doors } = makeDoorWorld({ radius: 0.5 });
    for (let i = 0; i < 60; i++) doors.update(1 / 60, new THREE.Vector3(0.4, 0, 0));
    // step into the leaf's swept collider box but outside the auto radius
    for (let i = 0; i < 120; i++) doors.update(1 / 60, new THREE.Vector3(0, 0, 0.8));
    expect(doors.isFullyClosed('d1')).toBe(false);
  });
  it('locked doors stay shut', () => {
    const { doors, collision } = makeDoorWorld({ locked: true });
    for (let i = 0; i < 60; i++) doors.update(1 / 60, new THREE.Vector3(0.5, 0, 0));
    expect(doors.isFullyClosed('d1')).toBe(true);
    expect(collision.enabled[0]).toBe(1);
  });
  it('doors into zones that have not loaded stay shut', () => {
    const { doors } = makeDoorWorld();
    doors.loadedZones.delete('b');
    for (let i = 0; i < 60; i++) doors.update(1 / 60, new THREE.Vector3(0.5, 0, 0));
    expect(doors.isFullyClosed('d1')).toBe(true);
  });
});

describe('CollisionWorld.setEnabled', () => {
  it('disabled boxes neither block nor hit rays', () => {
    const { collision } = makeDoorWorld();
    const p = { x: 0.05, y: 0, z: 0 };
    collision.setEnabled(0, false);
    expect(collision.resolveCylinder(p, 0.3, 1.8, 0.4)).toBe(false);
    collision.setEnabled(0, true);
    expect(collision.resolveCylinder({ ...p }, 0.3, 1.8, 0.4)).toBe(true);
  });
});

describe('ElevatorSystem', () => {
  function setup() {
    const colliders: AABB[] = [
      { min: [-1.1, 0, -1], max: [-1, 2.4, 1], kind: 'door' },
      { min: [-1.1, 4, -1], max: [-1, 6.4, 1], kind: 'door' },
    ];
    const collision = new CollisionWorld(colliders, [{ type: 'flat', min: [-10, -10], max: [10, 10], h: 0 }]);
    const doorDef = (id: string, y: number, collider: number): DoorDef => ({
      id,
      zones: ['lobby', 'lobby'],
      kind: 'slide',
      label: 'Elevator',
      leaves: [{ node: `${id}_L`, slide: [0, 0, -0.8] }],
      center: [-1.05, y, 0],
      radius: 1.2,
      collider,
      auto: false,
    });
    const doors = new DoorSystem([doorDef('g', 0, 0), doorDef('u', 4, 1)], collision);
    doors.loadedZones.add('lobby');
    const nodes: Record<string, THREE.Object3D> = { g_L: new THREE.Object3D(), u_L: new THREE.Object3D(), car: new THREE.Object3D() };
    doors.bind((n) => nodes[n]);
    const def: ElevatorDef = {
      id: 'e1',
      car: 'car',
      floors: [
        { y: 0, door: 'g', label: 'Lobby' },
        { y: 4, door: 'u', label: 'First floor' },
      ],
      box: { min: [-3, 0, -1], max: [-1.1, 2.6, 1] },
      start: 1,
    };
    const elev = new ElevatorSystem([def], doors);
    elev.bind((n) => nodes[n]);
    return { elev, doors, nodes };
  }
  const step = (elev: ElevatorSystem, doors: DoorSystem, p: THREE.Vector3, secs: number) => {
    for (let i = 0; i < secs * 60; i++) {
      doors.update(1 / 60, p);
      elev.update(1 / 60, p);
    }
  };

  it('calls the car to the player floor and opens the doors', () => {
    const { elev, doors, nodes } = setup();
    const p = new THREE.Vector3(-0.3, 0, 0); // at the lobby landing
    expect(nodes.car.position.y).toBe(4);
    expect(elev.prompt(p)?.action).toBe('call');
    elev.interact(p);
    step(elev, doors, p, 3);
    expect(nodes.car.position.y).toBe(0);
    expect(doors.isFullyOpen('g')).toBe(true);
    expect(doors.isFullyClosed('u')).toBe(true);
  });

  it('rides to the other floor through onTravel and opens there', () => {
    const { elev, doors } = setup();
    const p = new THREE.Vector3(-0.3, 0, 0);
    elev.interact(p);
    step(elev, doors, p, 3);
    p.set(-2, 0, 0); // step into the car
    const pr = elev.prompt(p);
    expect(pr?.action).toBe('ride');
    expect(pr?.label).toBe('Go to First floor');
    let moved = 0;
    elev.onTravel = (dy, done) => {
      moved = dy;
      p.y += dy;
      done();
    };
    elev.interact(p);
    step(elev, doors, p, 3);
    expect(moved).toBe(4);
    expect(doors.isFullyOpen('u')).toBe(true);
    expect(doors.isFullyClosed('g')).toBe(true);
  });
});
