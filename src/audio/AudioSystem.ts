import * as THREE from 'three';

/**
 * Hotel ambience and sound effects, synthesised at start-up with the Web Audio API (no audio
 * downloads; every sound is generated once into an AudioBuffer when audio is unlocked).
 *
 * - Ambience beds per area, cross-faded as the player moves: room tone (air handling), distant
 *   conversation "walla" (formant-filtered voiced pulses, many voices, smeared by a room
 *   response) in the lobby, the restaurant and the bar, an extractor fan and sizzle in the kitchen.
 * - Sparse positional one-shots scheduled at random: cutlery and china in the restaurant, glasses
 *   in the bar, pans and utensils in the kitchen.
 * - Footsteps per floor surface (marble, carpet, wood, tile), jump and landing.
 * - Doors (latch click, swing, soft close), elevator chime and sliding doors.
 *
 * Everything is quiet by design (it is a stealth game in a calm hotel). Browsers only start audio
 * after a user gesture: `unlock()` is called from the "Free Roam" button.
 */

type Surface = 'marble' | 'carpet' | 'wood' | 'tile';
type Bed = 'lobby' | 'restaurant' | 'bar' | 'kitchen' | 'quiet' | 'room';

const RATE = 22050;

/** Zone -> ambience bed. */
const ZONE_BED: Record<string, Bed> = {
  lobby: 'lobby',
  elevators: 'lobby',
  restaurant: 'restaurant',
  bar: 'bar',
  kitchen: 'kitchen',
  service: 'quiet',
  housekeeping: 'quiet',
  upper: 'quiet',
  room101: 'room',
  room102: 'room',
  suite: 'room',
};

/** Random one-shot clatter per area: buffer set, mean interval (s), area box (game XZ), level. */
interface Clatter {
  bed: Bed;
  kind: 'cutlery' | 'glass' | 'pan';
  every: number;
  box: [number, number, number, number];
  y: number;
  gain: number;
}
const CLATTER: Clatter[] = [
  { bed: 'restaurant', kind: 'cutlery', every: 2.6, box: [21, 33, -8, 9], y: 0.8, gain: 0.22 },
  { bed: 'restaurant', kind: 'glass', every: 9, box: [21, 33, -8, 9], y: 0.9, gain: 0.12 },
  { bed: 'bar', kind: 'glass', every: 4.5, box: [-26, -16, 1, 9], y: 1.0, gain: 0.16 },
  { bed: 'kitchen', kind: 'pan', every: 3.2, box: [20, 30, 10, 19], y: 0.9, gain: 0.2 },
  { bed: 'kitchen', kind: 'cutlery', every: 5, box: [20, 30, 10, 19], y: 0.9, gain: 0.16 },
  { bed: 'lobby', kind: 'cutlery', every: 14, box: [-10, 10, -6, 6], y: 0.8, gain: 0.05 },
];

let rs = 12345;
const rnd = () => {
  rs = (rs * 16807) % 2147483647;
  return (rs - 1) / 2147483646;
};
const noise = () => rnd() * 2 - 1;

/** One biquad section (RBJ cookbook) with persistent state, so it can be retuned block by block. */
class Biquad {
  private b0 = 1; private b1 = 0; private b2 = 0; private a1 = 0; private a2 = 0;
  private x1 = 0; private x2 = 0; private y1 = 0; private y2 = 0;
  set(type: 'lp' | 'hp' | 'bp', f: number, q: number): this {
    const w = (2 * Math.PI * Math.min(f, RATE * 0.45)) / RATE;
    const cw = Math.cos(w);
    const a = Math.sin(w) / (2 * q);
    let b0: number, b1: number, b2: number;
    if (type === 'lp') [b0, b1, b2] = [(1 - cw) / 2, 1 - cw, (1 - cw) / 2];
    else if (type === 'hp') [b0, b1, b2] = [(1 + cw) / 2, -(1 + cw), (1 + cw) / 2];
    else [b0, b1, b2] = [a, 0, -a];
    const a0 = 1 + a;
    this.b0 = b0 / a0; this.b1 = b1 / a0; this.b2 = b2 / a0; this.a1 = (-2 * cw) / a0; this.a2 = (1 - a) / a0;
    return this;
  }
  run(x: Float32Array, i0 = 0, i1 = x.length): void {
    for (let i = i0; i < i1; i++) {
      const xi = x[i];
      const y = this.b0 * xi + this.b1 * this.x1 + this.b2 * this.x2 - this.a1 * this.y1 - this.a2 * this.y2;
      this.x2 = this.x1; this.x1 = xi; this.y2 = this.y1; this.y1 = y;
      x[i] = y;
    }
  }
}

/** Filter a whole buffer in place. */
function biquad(x: Float32Array, type: 'lp' | 'hp' | 'bp', f: number, q: number): Float32Array {
  new Biquad().set(type, f, q).run(x);
  return x;
}

function normalise(x: Float32Array, peak = 0.9): Float32Array {
  let m = 0;
  for (let i = 0; i < x.length; i++) m = Math.max(m, Math.abs(x[i]));
  if (m > 0) for (let i = 0; i < x.length; i++) x[i] *= peak / m;
  return x;
}

/** Crossfade the end of a buffer into its start so it loops without a click. */
function makeLoop(x: Float32Array, fade = Math.floor(RATE * 0.4)): Float32Array {
  const n = x.length - fade;
  const out = new Float32Array(n);
  out.set(x.subarray(0, n));
  for (let i = 0; i < fade; i++) {
    const t = i / fade;
    out[i] = x[i] * t + x[n + i] * (1 - t);
  }
  return out;
}

/** Cheap room response: a few decaying, diffused echoes (applied offline to beds). */
function roomSmear(x: Float32Array, seconds: number, wet: number): Float32Array {
  const out = new Float32Array(x.length);
  out.set(x);
  const taps = 14;
  for (let k = 1; k <= taps; k++) {
    const d = Math.floor(RATE * seconds * (k / taps) * (0.7 + rnd() * 0.6));
    const g = wet * Math.exp((-3 * k) / taps) * (rnd() < 0.5 ? -1 : 1) * 0.5;
    for (let i = d; i < x.length; i++) out[i] += x[i - d] * g;
  }
  return out;
}

/** Brown-ish room tone with a slow drift. */
function roomTone(seconds: number, cutoff: number): Float32Array {
  const n = Math.floor(RATE * seconds);
  const x = new Float32Array(n);
  let b = 0;
  for (let i = 0; i < n; i++) {
    b = b * 0.985 + noise() * 0.15;
    x[i] = b;
  }
  biquad(x, 'lp', cutoff, 0.7);
  biquad(x, 'hp', 40, 0.7);
  return normalise(x, 0.6);
}

/**
 * Distant conversation: `voices` speakers, each a glottal pulse train with jittered pitch through
 * vowel formants that change per syllable, with syllable / phrase envelopes and pauses.
 */
function walla(seconds: number, voices: number, smear: number): Float32Array {
  const n = Math.floor(RATE * seconds);
  const mix = new Float32Array(n);
  const VOWELS: [number, number][] = [[730, 1090], [530, 1840], [270, 2290], [570, 840], [300, 870], [440, 1020], [660, 1700]];
  for (let v = 0; v < voices; v++) {
    const f0 = 95 + rnd() * 120;
    const src = new Float32Array(n);
    let ph = 0;
    let env = 0;
    let target = 0;
    let syl = 0;
    let phraseLeft = 1 + rnd() * 3;
    let pause = rnd() * 2;
    let vow = VOWELS[Math.floor(rnd() * VOWELS.length)];
    const f1 = new Float32Array(n);
    const f2 = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      const t = i / RATE;
      if (pause > 0) {
        pause -= 1 / RATE;
        target = 0;
      } else {
        syl -= 1 / RATE;
        if (syl <= 0) {
          syl = 0.09 + rnd() * 0.18;
          vow = VOWELS[Math.floor(rnd() * VOWELS.length)];
          target = 0.4 + rnd() * 0.6;
          phraseLeft -= syl;
          if (phraseLeft <= 0) {
            pause = 0.3 + rnd() * 1.6;
            phraseLeft = 0.8 + rnd() * 3;
          }
        }
      }
      env += (target * (syl > 0.04 ? 1 : 0.3) - env) * 0.004;
      const f = f0 * (1 + 0.08 * Math.sin(t * 2.1 + v) + 0.02 * noise());
      ph += f / RATE;
      if (ph >= 1) ph -= 1;
      // glottal-ish pulse + breath
      src[i] = ((1 - ph) * (1 - ph) - 0.33 + noise() * 0.15) * env;
      f1[i] = vow[0];
      f2[i] = vow[1];
    }
    // formants (block-wise retuned bandpasses)
    const out = new Float32Array(n);
    const block = 256;
    for (const [band, gain] of [[f1, 1], [f2, 0.55]] as const) {
      const tmp = new Float32Array(n);
      tmp.set(src);
      const bq = new Biquad();
      // formants glide between syllables: retune every block, keeping the filter state
      let f = band[0];
      for (let s = 0; s < n; s += block) {
        f += (band[s] - f) * 0.5;
        bq.set('bp', f, 5).run(tmp, s, Math.min(n, s + block));
      }
      for (let i = 0; i < n; i++) out[i] += tmp[i] * gain;
    }
    const pan = 0.5 + rnd() * 0.5;
    for (let i = 0; i < n; i++) mix[i] += out[i] * pan;
  }
  biquad(mix, 'lp', 2400, 0.7);
  biquad(mix, 'hp', 120, 0.7);
  return normalise(roomSmear(mix, smear, 0.8), 0.7);
}

/** Extractor fan: low broadband rush with a faint motor tone. */
function fan(seconds: number): Float32Array {
  const n = Math.floor(RATE * seconds);
  const x = new Float32Array(n);
  for (let i = 0; i < n; i++) x[i] = noise();
  biquad(x, 'lp', 700, 0.6);
  biquad(x, 'hp', 60, 0.6);
  for (let i = 0; i < n; i++) x[i] = x[i] * 0.8 + 0.08 * Math.sin((2 * Math.PI * 100 * i) / RATE) + 0.04 * Math.sin((2 * Math.PI * 200 * i) / RATE);
  // sizzle: sparse crackle
  for (let i = 0; i < n; i++) if (rnd() < 0.004) x[i] += noise() * 0.9;
  return normalise(x, 0.6);
}

/** Struck metal / glass: inharmonic decaying partials. */
function strike(kind: 'cutlery' | 'glass' | 'pan' | 'chime' | 'latch'): Float32Array {
  const spec: Record<string, { f: number; ratios: number[]; decay: number; len: number; click: number }> = {
    cutlery: { f: 2600 + rnd() * 1800, ratios: [1, 1.48, 2.31, 3.1], decay: 0.06, len: 0.25, click: 0.6 },
    glass: { f: 2900 + rnd() * 900, ratios: [1, 2.32, 4.25], decay: 0.35, len: 0.9, click: 0.2 },
    pan: { f: 300 + rnd() * 250, ratios: [1, 1.59, 2.14, 2.83, 3.9], decay: 0.4, len: 1.2, click: 0.5 },
    chime: { f: 1046.5, ratios: [1, 2.0, 2.76, 5.4], decay: 1.6, len: 2.6, click: 0.0 },
    latch: { f: 1800 + rnd() * 600, ratios: [1, 1.7, 2.9], decay: 0.018, len: 0.08, click: 1.0 },
  };
  const s = spec[kind];
  const n = Math.floor(RATE * s.len);
  const x = new Float32Array(n);
  s.ratios.forEach((r, k) => {
    const amp = 1 / (k + 1);
    const d = s.decay / (1 + k * 0.6);
    const ph = rnd() * 6.28;
    for (let i = 0; i < n; i++) {
      const t = i / RATE;
      x[i] += Math.sin(2 * Math.PI * s.f * r * t + ph) * amp * Math.exp(-t / d);
    }
  });
  const cl = Math.floor(RATE * 0.004);
  for (let i = 0; i < cl; i++) x[i] += noise() * s.click * (1 - i / cl);
  return normalise(x, 0.8);
}

/** Footstep on a surface: heel/toe transients shaped by the floor. */
function step(surface: Surface): Float32Array {
  const n = Math.floor(RATE * 0.16);
  const x = new Float32Array(n);
  const hit = (at: number, g: number) => {
    const s0 = Math.floor(RATE * at);
    for (let i = s0; i < n; i++) {
      const t = (i - s0) / RATE;
      x[i] += noise() * g * Math.exp(-t / (surface === 'carpet' ? 0.03 : 0.012));
    }
  };
  hit(0, 1);
  hit(0.035 + rnd() * 0.02, 0.45);
  const p = { marble: [3200, 1.2], tile: [2600, 1.4], wood: [900, 2.5], carpet: [380, 0.7] }[surface];
  biquad(x, surface === 'carpet' ? 'lp' : 'bp', p[0] * (0.85 + rnd() * 0.3), p[1]);
  // body thump
  for (let i = 0; i < n; i++) x[i] += Math.sin((2 * Math.PI * 85 * i) / RATE) * Math.exp(-i / (RATE * 0.025)) * 0.5;
  return normalise(x, 0.8);
}

/** Door leaf swing: a soft filtered whoosh with a faint hinge creak. */
function swing(): Float32Array {
  const n = Math.floor(RATE * 0.7);
  const x = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const t = i / n;
    x[i] = noise() * Math.sin(Math.PI * t) * 0.6;
  }
  biquad(x, 'bp', 500, 0.8);
  const f = 340 + rnd() * 120;
  for (let i = 0; i < n; i++) {
    const t = i / RATE;
    x[i] += Math.sin(2 * Math.PI * f * t * (1 + 0.2 * Math.sin(t * 9))) * 0.05 * Math.sin((Math.PI * i) / n);
  }
  return normalise(x, 0.6);
}

/** Door closing against its stop: a dull thud. */
function thud(): Float32Array {
  const n = Math.floor(RATE * 0.25);
  const x = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const t = i / RATE;
    x[i] = (noise() * 0.6 + Math.sin(2 * Math.PI * 110 * t)) * Math.exp(-t / 0.04);
  }
  biquad(x, 'lp', 600, 0.7);
  return normalise(x, 0.8);
}

/** Sliding elevator doors: a low rolling rumble. */
function slide(): Float32Array {
  const n = Math.floor(RATE * 1.3);
  const x = new Float32Array(n);
  for (let i = 0; i < n; i++) x[i] = noise() * Math.sin((Math.PI * i) / n) ** 0.5;
  biquad(x, 'lp', 260, 0.9);
  return normalise(x, 0.6);
}

/** Ambience beds: layers (sample data, level) and bed level. Two or three layers of different
 * lengths, so the loops never line up audibly. */
const tone = (c: number) => makeLoop(roomTone(9.3, c));
const BED_DEFS: Record<Bed, () => { layers: [Float32Array, number][]; gain: number }> = {
  lobby: () => ({ layers: [[tone(500), 0.35], [makeLoop(walla(13.7, 7, 1.6)), 0.22]], gain: 0.5 }),
  restaurant: () => ({ layers: [[tone(450), 0.25], [makeLoop(walla(12.1, 10, 1.1)), 0.5], [makeLoop(walla(7.9, 5, 1.1)), 0.25]], gain: 0.55 }),
  bar: () => ({ layers: [[tone(380), 0.3], [makeLoop(walla(11.3, 6, 0.9)), 0.38]], gain: 0.5 }),
  kitchen: () => ({ layers: [[makeLoop(fan(8.7)), 0.55], [tone(800), 0.25]], gain: 0.45 }),
  quiet: () => ({ layers: [[tone(320), 0.4]], gain: 0.35 }),
  room: () => ({ layers: [[tone(260), 0.35]], gain: 0.3 }),
};

export class AudioSystem {
  private ctx: AudioContext | null = null;
  private master!: GainNode;
  private sfx!: GainNode;
  private beds = new Map<Bed, { gain: GainNode; layers: AudioBufferSourceNode[] }>();
  private buf = new Map<string, AudioBuffer[]>();
  private bed: Bed | null = null;
  private listenerPos = new THREE.Vector3();
  private clatterT = new Map<Clatter, number>();
  private timer = 0;
  private paused = false;
  private bedMs = 0;
  enabled = true;
  /** Overall level (0..1). */
  volume = 0.8;

  /** Create the context and synthesise every sound. Must run inside a user gesture. */
  unlock(): void {
    if (this.ctx) {
      void this.ctx.resume();
      return;
    }
    const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AC || new URLSearchParams(location.search).has('mute')) return;
    try {
      this.ctx = new AC();
    } catch {
      return;
    }
    const ctx = this.ctx;
    this.master = ctx.createGain();
    this.master.gain.value = this.volume;
    this.master.connect(ctx.destination);
    this.sfx = ctx.createGain();
    this.sfx.gain.value = 0.9;
    this.sfx.connect(this.master);
    void ctx.resume();
    // synthesis takes a moment: start the beds right after the first frames
    window.setTimeout(() => this.build(), 50);
  }

  private toBuffer(x: Float32Array): AudioBuffer {
    const b = this.ctx!.createBuffer(1, x.length, RATE);
    b.copyToChannel(x as Float32Array<ArrayBuffer>, 0);
    return b;
  }

  private add(key: string, gen: () => Float32Array, variants = 1): void {
    const list: AudioBuffer[] = [];
    for (let i = 0; i < variants; i++) list.push(this.toBuffer(gen()));
    this.buf.set(key, list);
  }

  private build(): void {
    if (!this.ctx) return;
    const t0 = performance.now();
    for (const s of ['marble', 'carpet', 'wood', 'tile'] as Surface[]) this.add(`step_${s}`, () => step(s), 4);
    for (const k of ['cutlery', 'glass', 'pan', 'latch'] as const) this.add(k, () => strike(k), 4);
    this.add('chime', () => strike('chime'));
    this.add('swing', swing, 3);
    this.add('thud', thud, 2);
    this.add('slide', slide);
    console.info(`audio: effects synthesised in ${(performance.now() - t0).toFixed(0)} ms`);
    // ambience beds: one per task (each takes tens of ms to synthesise), the current area first,
    // so unlocking never stalls a frame for long
    const order = (Object.keys(BED_DEFS) as Bed[]).sort((a, b) => (a === this.bed ? -1 : b === this.bed ? 1 : 0));
    const next = () => {
      const bed = order.shift();
      if (!bed || !this.ctx) return;
      this.buildBed(bed);
      window.setTimeout(next, 40);
    };
    window.setTimeout(next, 0);
  }

  private buildBed(bed: Bed): void {
    const ctx = this.ctx!;
    const t0 = performance.now();
    const def = BED_DEFS[bed]();
    const g = ctx.createGain();
    g.gain.value = 0;
    g.connect(this.master);
    const layers: AudioBufferSourceNode[] = [];
    for (const [data, lg] of def.layers) {
      const src = ctx.createBufferSource();
      src.buffer = this.toBuffer(data);
      src.loop = true;
      const lgain = ctx.createGain();
      lgain.gain.value = lg * def.gain;
      src.connect(lgain).connect(g);
      src.start(ctx.currentTime + 0.05, rnd() * (data.length / RATE));
      layers.push(src);
    }
    this.beds.set(bed, { gain: g, layers });
    if (bed === this.bed) g.gain.setTargetAtTime(1, ctx.currentTime, 0.6);
    this.bedMs += performance.now() - t0;
  }

  setPaused(p: boolean): void {
    this.paused = p;
    if (!this.ctx) return;
    this.master.gain.setTargetAtTime(p ? 0 : this.volume, this.ctx.currentTime, 0.15);
  }

  private setBed(b: Bed): void {
    if (!this.ctx || b === this.bed) return;
    this.bed = b;
    // beds not synthesised yet fade in when they are ready (buildBed)
    const now = this.ctx.currentTime;
    for (const [k, v] of this.beds) v.gain.gain.setTargetAtTime(k === b ? 1 : 0, now, 0.6);
  }

  /** Called every frame with the camera (listener) and the player's zone. */
  setListener(cam: THREE.Camera, zone: string | null): void {
    if (!this.ctx || this.paused) return;
    const want = ZONE_BED[zone ?? 'lobby'] ?? 'quiet';
    if (this.buf.size) this.setBed(want);
    else this.bed = want;
    cam.getWorldPosition(this.listenerPos);
    const L = this.ctx.listener;
    const f = new THREE.Vector3(0, 0, -1).applyQuaternion(cam.quaternion);
    if (L.positionX) {
      const t = this.ctx.currentTime;
      L.positionX.setValueAtTime(this.listenerPos.x, t);
      L.positionY.setValueAtTime(this.listenerPos.y, t);
      L.positionZ.setValueAtTime(this.listenerPos.z, t);
      L.forwardX.setValueAtTime(f.x, t);
      L.forwardY.setValueAtTime(f.y, t);
      L.forwardZ.setValueAtTime(f.z, t);
      L.upX.setValueAtTime(0, t);
      L.upY.setValueAtTime(1, t);
      L.upZ.setValueAtTime(0, t);
    } else {
      L.setPosition(this.listenerPos.x, this.listenerPos.y, this.listenerPos.z);
      L.setOrientation(f.x, f.y, f.z, 0, 1, 0);
    }
    this.scheduleClatter();
  }

  private scheduleClatter(): void {
    const now = this.ctx!.currentTime;
    if (now - this.timer < 0.1) return;
    const dt = now - this.timer;
    this.timer = now;
    for (const c of CLATTER) {
      if (c.bed !== this.bed) continue;
      // Poisson process with the given mean interval
      if (rnd() > dt / c.every) continue;
      const x = c.box[0] + rnd() * (c.box[1] - c.box[0]);
      const z = c.box[2] + rnd() * (c.box[3] - c.box[2]);
      this.play(c.kind, new THREE.Vector3(x, c.y, z), c.gain * (0.5 + rnd() * 0.6), 0.85 + rnd() * 0.3);
      this.clatterT.set(c, now);
    }
  }

  /** Play a buffer, optionally positioned in the world. */
  private play(key: string, at: THREE.Vector3 | null, gain: number, rate = 1): void {
    const ctx = this.ctx;
    const list = this.buf.get(key);
    if (!ctx || !list || this.paused || !this.enabled) return;
    const src = ctx.createBufferSource();
    src.buffer = list[Math.floor(rnd() * list.length)];
    src.playbackRate.value = rate;
    const g = ctx.createGain();
    g.gain.value = gain;
    if (at) {
      const p = ctx.createPanner();
      p.panningModel = 'equalpower';
      p.distanceModel = 'inverse';
      p.refDistance = 1.5;
      p.rolloffFactor = 1.2;
      p.maxDistance = 40;
      if (p.positionX) {
        p.positionX.value = at.x;
        p.positionY.value = at.y;
        p.positionZ.value = at.z;
      } else p.setPosition(at.x, at.y, at.z);
      src.connect(g).connect(p).connect(this.sfx);
    } else {
      src.connect(g).connect(this.sfx);
    }
    src.start();
  }

  playerEvent(e: 'jump' | 'land' | 'step', k: number, surface: Surface): void {
    if (e === 'step') this.play(`step_${surface}`, null, 0.05 + 0.1 * k, 0.9 + rnd() * 0.2);
    else if (e === 'jump') this.play(`step_${surface}`, null, 0.1, 0.8);
    else this.play(`step_${surface}`, null, 0.12 + 0.25 * k, 0.7);
  }

  doorEvent(e: 'open' | 'close' | 'latch', center: [number, number, number], glass: boolean): void {
    const at = new THREE.Vector3(center[0], center[1] + 1.1, center[2]);
    if (e === 'open') {
      this.play('latch', at, glass ? 0.08 : 0.14, glass ? 1.3 : 1);
      this.play('swing', at, 0.09, 0.9 + rnd() * 0.2);
    } else if (e === 'close') {
      this.play('swing', at, 0.06, 0.8 + rnd() * 0.2);
    } else {
      this.play('thud', at, glass ? 0.08 : 0.16);
      this.play('latch', at, 0.12, 0.9);
    }
  }

  slideEvent(at: THREE.Vector3): void {
    this.play('slide', at, 0.18);
  }

  chime(at: THREE.Vector3): void {
    this.play('chime', at.clone().setY(at.y + 2.4), 0.22);
  }

  /** Footsteps of a walking NPC (only called for NPCs near the listener). */
  npcStep(at: THREE.Vector3, surface: Surface): void {
    this.play(`step_${surface}`, at, 0.05, 0.9 + rnd() * 0.2);
  }

  debug() {
    return {
      state: this.ctx?.state ?? 'none',
      bed: this.bed,
      buffers: [...this.buf.keys()].length,
      beds: this.beds.size,
      bedSynthMs: Math.round(this.bedMs),
    };
  }
}
