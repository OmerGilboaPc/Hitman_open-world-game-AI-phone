import type { QualityId, Settings } from '../core/Settings';

/**
 * DOM user interface: loading screen, title menu, pause/settings menu, HUD, stats overlay and the
 * "rotate your device" hint. Plain DOM keeps it crisp at any resolution and cheap on mobile.
 */
export class UI {
  readonly root: HTMLElement;
  private loading: HTMLDivElement;
  private loadBar: HTMLDivElement;
  private loadLabel: HTMLDivElement;
  private title: HTMLDivElement;
  private pause: HTMLDivElement;
  private hud: HTMLDivElement;
  private stats: HTMLDivElement;
  private toastEl: HTMLDivElement;
  private inventory: HTMLDivElement;
  private toastTimer = 0;
  onStart: () => void = () => undefined;
  onResume: () => void = () => undefined;
  onSettings: (s: Settings) => void = () => undefined;
  onQuitToTitle: () => void = () => undefined;

  constructor(root: HTMLElement, private settings: Settings) {
    this.root = root;
    root.insertAdjacentHTML(
      'beforeend',
      `
      <div class="screen loading-screen">
        <div class="brand"><div class="brand-mark"><span>A</span></div><div class="brand-name">AURELIAN</div>
        <div class="brand-sub">A contract in the Grand Hotel</div></div>
        <div class="load-wrap"><div class="load-bar"><div></div></div><div class="load-label">Preparing…</div></div>
      </div>
      <div class="screen title-screen hidden">
        <div class="title-bg"></div>
        <div class="title-panel">
          <div class="brand-mark small"><span>A</span></div>
          <h1>AURELIAN</h1>
          <p class="tagline">Hotel Aurelian, est. 1931. One guest will not check out.</p>
          <nav class="menu">
            <button class="mbtn primary" data-a="start"><span>Free Roam</span><small>Grand Lobby — explore the vertical slice</small></button>
            <button class="mbtn" disabled><span>Contracts</span><small>Locked — arrives with the mission milestone</small></button>
            <button class="mbtn" data-a="settings"><span>Settings</span><small>Graphics, controls</small></button>
          </nav>
          <p class="build-note">Milestone 1 · Visual vertical slice</p>
        </div>
      </div>
      <div class="screen pause-screen hidden">
        <div class="pause-panel">
          <h2 class="pause-title">Paused</h2>
          <nav class="menu pause-menu">
            <button class="mbtn primary" data-a="resume"><span>Resume</span></button>
            <button class="mbtn" data-a="settings"><span>Settings</span></button>
            <button class="mbtn" data-a="title"><span>Quit to title</span></button>
          </nav>
          <div class="settings hidden">
            <label>Graphics quality
              <select data-s="quality">
                <option value="auto">Auto</option>
                <option value="high">High</option>
                <option value="mobile">Mobile optimized</option>
              </select></label>
            <label class="row"><input type="checkbox" data-s="adaptiveResolution"> Adaptive resolution</label>
            <label>Brightness <input type="range" min="0.6" max="1.6" step="0.05" data-s="exposure"></label>
            <label>Camera sensitivity <input type="range" min="0.4" max="2" step="0.05" data-s="lookSensitivity"></label>
            <label class="row"><input type="checkbox" data-s="invertY"> Invert camera Y</label>
            <label class="row"><input type="checkbox" data-s="showStats"> Performance overlay</label>
            <button class="mbtn" data-a="back"><span>Back</span></button>
          </div>
          <div class="controls-help">
            <div><b>Desktop</b> WASD move · Mouse look · Shift run · Space jump · C crouch · E interact · Esc pause</div>
            <div><b>Touch</b> Left thumb move (double-tap to lock run) · Right thumb look</div>
          </div>
        </div>
      </div>
      <div class="hud hidden">
        <div class="hud-location"><span class="loc-name">Grand Lobby</span><span class="loc-sub">Hotel Aurelian</span></div>
        <div class="hud-stance"></div>
        <div class="hud-hint"></div>
      </div>
      <div class="inventory hidden"><div class="inv-panel"><h3>Inventory</h3>
        <p>Your pockets are empty. Items, disguises and tools arrive with the interaction milestone.</p>
        <button class="mbtn" data-a="inv-close"><span>Close</span></button></div></div>
      <div class="toast"></div>
      <div class="fade"></div>
      <pre class="stats hidden"></pre>
      <div class="rotate-hint"><div class="rot-icon"></div><p>Rotate your phone to landscape</p></div>
      <div class="screen error-screen hidden"><div class="pause-panel"><h2>Something went wrong</h2>
        <p class="err-msg"></p><button class="mbtn primary" data-a="reload"><span>Retry</span></button></div></div>
      `,
    );
    const q = <T extends Element>(s: string) => root.querySelector(s) as unknown as T;
    this.loading = q('.loading-screen');
    this.loadBar = q('.load-bar > div');
    this.loadLabel = q('.load-label');
    this.title = q('.title-screen');
    this.pause = q('.pause-screen');
    this.hud = q('.hud');
    this.stats = q('.stats');
    this.toastEl = q('.toast');
    this.inventory = q('.inventory');

    root.addEventListener('click', (e) => {
      const b = (e.target as HTMLElement).closest('[data-a]') as HTMLElement | null;
      if (!b) return;
      const a = b.dataset.a;
      if (a === 'start') this.onStart();
      else if (a === 'resume') this.onResume();
      else if (a === 'settings') this.openSettings(b.closest('.title-screen') !== null);
      else if (a === 'back') this.closeSettings();
      else if (a === 'title') this.onQuitToTitle();
      else if (a === 'inv-close') this.showInventory(false);
      else if (a === 'reload') location.reload();
    });
    this.bindSettings();
  }

  private settingsFromTitle = false;

  private bindSettings(): void {
    const s = this.settings;
    this.root.querySelectorAll<HTMLInputElement | HTMLSelectElement>('[data-s]').forEach((el) => {
      const key = el.dataset.s as keyof Settings;
      const v = s[key];
      if (el instanceof HTMLInputElement && el.type === 'checkbox') el.checked = !!v;
      else el.value = String(v);
      el.addEventListener('input', () => {
        const rec = s as unknown as Record<string, unknown>;
        if (el instanceof HTMLInputElement && el.type === 'checkbox') rec[key] = el.checked;
        else if (el instanceof HTMLInputElement) rec[key] = parseFloat(el.value);
        else rec[key] = el.value as QualityId;
        this.onSettings(s);
      });
    });
  }

  private openSettings(fromTitle: boolean): void {
    this.settingsFromTitle = fromTitle;
    if (fromTitle) {
      this.title.classList.add('hidden');
      this.pause.classList.remove('hidden');
    }
    this.pause.querySelector('.pause-menu')!.classList.add('hidden');
    this.pause.querySelector('.pause-title')!.textContent = 'Settings';
    this.pause.querySelector('.settings')!.classList.remove('hidden');
  }

  private closeSettings(): void {
    this.pause.querySelector('.pause-menu')!.classList.remove('hidden');
    this.pause.querySelector('.pause-title')!.textContent = 'Paused';
    this.pause.querySelector('.settings')!.classList.add('hidden');
    if (this.settingsFromTitle) {
      this.pause.classList.add('hidden');
      this.title.classList.remove('hidden');
    }
  }

  setProgress(p: number, label: string): void {
    this.loadBar.style.transform = `scaleX(${Math.max(0.02, Math.min(1, p))})`;
    this.loadLabel.textContent = label;
  }

  showLoading(v: boolean): void {
    this.loading.classList.toggle('hidden', !v);
  }

  showTitle(v: boolean): void {
    this.title.classList.toggle('hidden', !v);
  }

  showPause(v: boolean): void {
    this.pause.classList.toggle('hidden', !v);
    if (!v) this.closeSettings();
  }

  showHUD(v: boolean): void {
    this.hud.classList.toggle('hidden', !v);
  }

  showInventory(v: boolean): void {
    this.inventory.classList.toggle('hidden', !v);
  }

  get inventoryOpen(): boolean {
    return !this.inventory.classList.contains('hidden');
  }

  setStance(text: string): void {
    const el = this.hud.querySelector('.hud-stance')!;
    if (el.textContent !== text) el.textContent = text;
  }

  setLocation(name: string, sub: string): void {
    this.hud.querySelector('.loc-name')!.textContent = name;
    this.hud.querySelector('.loc-sub')!.textContent = sub;
  }

  setHint(text: string): void {
    const el = this.hud.querySelector('.hud-hint')!;
    if (el.textContent !== text) el.textContent = text;
  }

  setStats(text: string | null): void {
    this.stats.classList.toggle('hidden', text === null);
    if (text !== null) this.stats.textContent = text;
  }

  /** Full-screen black fade (elevator rides); resolves when the transition has finished. */
  fade(on: boolean, ms = 350): Promise<void> {
    const el = this.root.querySelector('.fade') as HTMLDivElement;
    el.style.transitionDuration = `${ms}ms`;
    el.classList.toggle('on', on);
    return new Promise((r) => window.setTimeout(r, ms));
  }

  toast(msg: string, ms = 2600): void {
    this.toastEl.textContent = msg;
    this.toastEl.classList.add('show');
    clearTimeout(this.toastTimer);
    this.toastTimer = window.setTimeout(() => this.toastEl.classList.remove('show'), ms);
  }

  showError(msg: string): void {
    this.showLoading(false);
    const el = this.root.querySelector('.error-screen')!;
    el.classList.remove('hidden');
    el.querySelector('.err-msg')!.textContent = msg;
  }
}
