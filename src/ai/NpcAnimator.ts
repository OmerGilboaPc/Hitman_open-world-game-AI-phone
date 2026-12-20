/**
 * NPC animation state machine (Milestone 3).
 *
 *   idle ──walk──▶ walk ──arrive──▶ turn ──▶ idle / talk / use
 *     ▲                │                 └──▶ sitDown ─▶ seated ─▶ standUp ─▶ idle
 *     └──── hesitate ◀─┘ (blocked by somebody)
 *
 * - idle / talk / use / seated cycle through a performance set at random intervals so
 *   neighbours never loop in sync; variations only switch within a pose family (seated clips
 *   among seated clips).
 * - walk picks walk_slow / walk / walk_stroll by speed and matches the clip rate to the ground
 *   speed (no foot sliding beyond ±30 %).
 * - The library has no sit-down / stand-up clips, so sitDown / standUp are timed crossfades
 *   (0.7 s) while the agent slides between the approach point and the seat.
 */

export interface AnimTarget {
  has(name: string): boolean;
  play(name: string, fade?: number, timeScale?: number, once?: boolean, offset?: number): void;
  setTimeScale(s: number): void;
  clipSpeed: Map<string, number>;
}

export type AnimState = 'idle' | 'walk' | 'hesitate' | 'sitDown' | 'seated' | 'standUp' | 'perform';

export const SIT_TIME = 0.7;

export function family(a: string): 'sit_table' | 'sit' | 'stand' {
  if (a.startsWith('sit_table')) return 'sit_table';
  if (a.startsWith('sit')) return 'sit';
  return 'stand';
}

export class NpcAnimator {
  state: AnimState = 'idle';
  /** time in the current state */
  t = 0;
  clip = '';
  private set: string[] = ['idle'];
  private idx = 0;
  private nextSwitch = 8;

  constructor(private ch: AnimTarget, private rnd: () => number) {}

  private play(name: string, fade: number, scale = 1, offset = 0): void {
    if (!this.ch.has(name)) name = this.ch.has('idle') ? 'idle' : name;
    this.clip = name;
    this.ch.play(name, fade, scale, false, offset);
  }

  private enter(s: AnimState): void {
    this.state = s;
    this.t = 0;
  }

  /** Stand / sit / talk / use performance set (keeps the current clip if it is in the set). */
  perform(anims: string[], fade = 0.6, randomPhase = false): void {
    const usable = anims.filter((a) => this.ch.has(a));
    this.set = usable.length ? usable : ['idle'];
    const seated = family(this.set[0]) !== 'stand';
    this.idx = randomPhase ? Math.floor(this.rnd() * this.set.length) : 0;
    this.enter(seated ? 'seated' : 'perform');
    this.nextSwitch = 6 + this.rnd() * 10;
    if (this.clip !== this.set[this.idx]) this.play(this.set[this.idx], fade, 1, randomPhase ? this.rnd() * 20 : 0);
  }

  /** Walking at a ground speed (m/s). */
  walk(speed: number, preferred = 'walk'): void {
    if (this.state !== 'walk') this.enter('walk');
    let clip = preferred;
    if (preferred === 'walk' && speed < 0.75 && this.ch.has('walk_slow')) clip = 'walk_slow';
    const natural = this.ch.clipSpeed.get(clip) ?? 1.3;
    const k = Math.min(1.3, Math.max(0.7, speed / natural));
    if (this.clip !== clip) this.play(clip, 0.3, k, this.rnd());
    this.ch.setTimeScale(k);
  }

  /** Stopped by somebody in the way while walking. */
  hesitate(): void {
    if (this.state === 'hesitate') return;
    this.enter('hesitate');
    this.play('idle_look', 0.35);
  }

  sitDown(anims: string[]): void {
    const usable = anims.filter((a) => this.ch.has(a));
    this.set = usable.length ? usable : ['sit_idle'];
    this.idx = 0;
    this.enter('sitDown');
    this.play(this.set[0], SIT_TIME);
  }

  standUp(): void {
    this.enter('standUp');
    this.play('idle', SIT_TIME);
  }

  get busy(): boolean {
    return (this.state === 'sitDown' || this.state === 'standUp') && this.t < SIT_TIME;
  }

  update(dt: number): void {
    this.t += dt;
    if (this.state === 'sitDown' && this.t >= SIT_TIME) {
      this.enter('seated');
      this.nextSwitch = 6 + this.rnd() * 10;
    }
    if (this.state === 'standUp' && this.t >= SIT_TIME) this.enter('idle');
    if ((this.state === 'perform' || this.state === 'seated') && this.set.length > 1 && this.t > this.nextSwitch) {
      this.t = 0;
      this.nextSwitch = 7 + this.rnd() * 11;
      this.idx = (this.idx + 1 + Math.floor(this.rnd() * (this.set.length - 1))) % this.set.length;
      this.play(this.set[this.idx], 0.8);
    }
  }
}
