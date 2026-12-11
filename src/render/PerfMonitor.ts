import type * as THREE from 'three';

/**
 * Frame-time statistics and adaptive resolution.
 *
 * Adaptive resolution watches a smoothed frame time and steps the render pixel ratio down when the
 * device cannot hold the target, and back up (slowly, with hysteresis) when there is headroom.
 * Resolution is the cheapest big lever on mobile GPUs, which are almost always fill-rate bound.
 */
export class PerfMonitor {
  fps = 60;
  frameMs = 16.7;
  private acc = 0;
  private frames = 0;
  private smoothMs = 16.7;
  private sinceChange = 0;
  private worstMs = 0;
  targetMs = 1000 / 58;

  constructor(
    private gl: THREE.WebGLRenderer,
    private getRatio: () => number,
    private setRatio: (r: number) => void,
    public minRatio: number,
    public maxRatio: number,
    public adaptive: boolean,
  ) {}

  update(dtMs: number): void {
    // ignore hitches from tab switches / loading
    const ms = Math.min(dtMs, 100);
    this.acc += ms;
    this.frames++;
    this.worstMs = Math.max(this.worstMs, ms);
    this.smoothMs += (ms - this.smoothMs) * 0.05;
    this.sinceChange += ms;
    if (this.acc >= 500) {
      this.fps = (this.frames * 1000) / this.acc;
      this.frameMs = this.acc / this.frames;
      this.acc = 0;
      this.frames = 0;
    }
    if (!this.adaptive || this.sinceChange < 1500) return;
    const r = this.getRatio();
    if (this.smoothMs > this.targetMs * 1.18 && r > this.minRatio + 0.01) {
      this.setRatio(Math.max(this.minRatio, r * 0.88));
      this.sinceChange = 0;
    } else if (this.smoothMs < this.targetMs * 0.8 && r < this.maxRatio - 0.01 && this.sinceChange > 4000) {
      this.setRatio(Math.min(this.maxRatio, r * 1.07));
      this.sinceChange = 0;
    }
  }

  report(extra: string): string {
    const i = this.gl.info;
    const s = `${this.fps.toFixed(0)} fps  ${this.frameMs.toFixed(1)} ms (worst ${this.worstMs.toFixed(0)})\n` +
      `draws ${i.render.calls}  tris ${(i.render.triangles / 1000).toFixed(0)}k\n` +
      `tex ${i.memory.textures}  geo ${i.memory.geometries}  prg ${i.programs?.length ?? 0}\n` +
      `res x${this.getRatio().toFixed(2)}  ${extra}`;
    this.worstMs = 0;
    return s;
  }
}
