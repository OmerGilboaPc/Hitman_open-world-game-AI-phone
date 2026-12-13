import * as THREE from 'three';
import type { DoorSystem } from './Doors';

/**
 * Elevator cars between the lobby and the first floor.
 *
 * Call: stand at a landing and interact -> the car arrives (if it is at the other floor) and the
 * landing doors open. Ride: inside the car, interact -> doors close, the screen fades, car and
 * player move to the other floor together, doors open on the other side.
 * Cars never move while any of their doors are open, so the shaft is never visible.
 */

export interface ElevatorDef {
  id: string;
  car: string;
  floors: { y: number; door: string; label: string }[];
  /** car interior at floors[0] (game space) */
  box: { min: [number, number, number]; max: [number, number, number] };
  start: number;
}

type Phase = 'idle' | 'arriving' | 'open' | 'closing' | 'travel';

interface ElevatorState {
  def: ElevatorDef;
  car: THREE.Object3D | null;
  carBase: THREE.Vector3;
  floor: number;
  phase: Phase;
  timer: number;
  dest: number;
  /** door centres per floor (game space) */
  landings: THREE.Vector3[];
}

export interface ElevatorPrompt {
  id: string;
  label: string;
  action: 'call' | 'ride';
}

const OPEN_TIME = 6.0;
const ARRIVE_TIME = 1.6;

export class ElevatorSystem {
  readonly cars: ElevatorState[] = [];
  /** called mid-fade to move the player by dy; the game handles the fade itself */
  onTravel: (dy: number, done: () => void) => void = (_dy, done) => done();
  /** A car has arrived at a landing and its doors are opening (for the chime). */
  onChime: (at: THREE.Vector3) => void = () => undefined;

  constructor(defs: ElevatorDef[], private doors: DoorSystem) {
    for (const def of defs) {
      this.cars.push({
        def,
        car: null,
        carBase: new THREE.Vector3(),
        floor: def.start ?? 0,
        phase: 'idle',
        timer: 0,
        dest: def.start ?? 0,
        landings: def.floors.map((f) => {
          const c = doors.doors.get(f.door)?.def.center;
          return c ? new THREE.Vector3(c[0], c[1], c[2]) : new THREE.Vector3();
        }),
      });
    }
  }

  bind(lookup: (name: string) => THREE.Object3D | undefined): void {
    for (const e of this.cars) {
      if (e.car) continue;
      const o = lookup(e.def.car);
      if (!o) continue;
      e.car = o;
      e.carBase.copy(o.position);
      o.matrixAutoUpdate = true;
      this.placeCar(e);
    }
  }

  get ready(): boolean {
    return this.cars.every((e) => e.car);
  }

  private placeCar(e: ElevatorState): void {
    if (!e.car) return;
    e.car.position.y = e.carBase.y + (e.def.floors[e.floor].y - e.def.floors[0].y);
  }

  /** Is p inside car e at its current floor? */
  private inside(e: ElevatorState, p: THREE.Vector3): boolean {
    const b = e.def.box;
    const dy = e.def.floors[e.floor].y - e.def.floors[0].y;
    return (
      p.x >= b.min[0] - 0.05 && p.x <= b.max[0] + 0.05 && p.z >= b.min[2] && p.z <= b.max[2] &&
      p.y >= b.min[1] + dy - 0.5 && p.y <= b.min[1] + dy + 1.5
    );
  }

  /** Nearest landing (floor index) within reach of p. */
  private landingNear(e: ElevatorState, p: THREE.Vector3): number {
    for (let i = 0; i < e.landings.length; i++) {
      const l = e.landings[i];
      if (Math.abs(p.y - l.y) < 1.2 && Math.hypot(p.x - l.x, p.z - l.z) < 1.7) return i;
    }
    return -1;
  }

  /** Something to offer the player right now (inside a car, or at a landing). */
  prompt(p: THREE.Vector3): ElevatorPrompt | null {
    if (!this.ready) return null;
    for (const e of this.cars) {
      if (this.inside(e, p) && (e.phase === 'open' || e.phase === 'idle')) {
        const other = e.floor === 0 ? 1 : 0;
        return { id: e.def.id, label: `Go to ${e.def.floors[other].label}`, action: 'ride' };
      }
    }
    let best: ElevatorPrompt | null = null;
    let bd = Infinity;
    for (const e of this.cars) {
      const i = this.landingNear(e, p);
      if (i < 0) continue;
      if (e.phase === 'open' && e.floor === i) continue;
      if (e.phase !== 'idle') continue;
      const d = p.distanceTo(e.landings[i]);
      if (d < bd) {
        bd = d;
        best = { id: e.def.id, label: 'Call elevator', action: 'call' };
      }
    }
    return best;
  }

  interact(p: THREE.Vector3): boolean {
    const pr = this.prompt(p);
    if (!pr) return false;
    const e = this.cars.find((c) => c.def.id === pr.id)!;
    if (pr.action === 'ride') {
      e.dest = e.floor === 0 ? 1 : 0;
      e.phase = 'closing';
      this.doors.setHeld(e.def.floors[e.floor].door, false);
      e.timer = 0;
      return true;
    }
    const i = this.landingNear(e, p);
    if (i === e.floor) {
      e.phase = 'open';
      e.timer = OPEN_TIME;
      this.doors.setHeld(e.def.floors[i].door, true);
    } else {
      e.phase = 'arriving';
      e.timer = ARRIVE_TIME;
      e.dest = i;
    }
    return true;
  }

  update(dt: number, player: THREE.Vector3): void {
    for (const e of this.cars) {
      switch (e.phase) {
        case 'arriving':
          e.timer -= dt;
          if (e.timer <= 0) {
            e.floor = e.dest;
            this.placeCar(e);
            e.phase = 'open';
            e.timer = OPEN_TIME;
            this.doors.setHeld(e.def.floors[e.floor].door, true);
            this.onChime(e.landings[e.floor]);
          }
          break;
        case 'open': {
          const inCar = this.inside(e, player);
          const atDoor = this.landingNear(e, player) === e.floor &&
            player.distanceTo(e.landings[e.floor]) < 0.9;
          if (!inCar && !atDoor) e.timer -= dt;
          if (e.timer <= 0) {
            this.doors.setHeld(e.def.floors[e.floor].door, false);
            e.phase = 'closing';
            e.dest = e.floor;
          }
          break;
        }
        case 'closing':
          if (this.doors.isFullyClosed(e.def.floors[e.floor].door)) {
            if (e.dest === e.floor) {
              e.phase = 'idle';
            } else if (this.inside(e, player)) {
              e.phase = 'travel';
              const dy = e.def.floors[e.dest].y - e.def.floors[e.floor].y;
              this.onTravel(dy, () => {
                e.floor = e.dest;
                this.placeCar(e);
                e.phase = 'open';
                e.timer = OPEN_TIME;
                this.doors.setHeld(e.def.floors[e.floor].door, true);
                this.onChime(e.landings[e.floor]);
              });
            } else {
              // player stepped out while the doors were closing: just send the car
              e.floor = e.dest;
              this.placeCar(e);
              e.phase = 'idle';
            }
          }
          break;
        default:
          break;
      }
    }
  }

  /** Car positions moved during travel: the game moves the player with them. */
  floorOf(id: string): number {
    return this.cars.find((c) => c.def.id === id)?.floor ?? 0;
  }
}
