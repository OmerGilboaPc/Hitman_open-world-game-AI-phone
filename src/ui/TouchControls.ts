import type { InputState } from '../core/Input';

/**
 * Mobile controls.
 * - Left half: dynamic virtual joystick (appears where the thumb lands, follows when dragged far).
 * - Right half: drag to look. Each touch is tracked by identifier so both thumbs work at once.
 * - Buttons: Run (hold or double-tap stick to lock), Jump, Crouch (toggle), Interact (contextual),
 *   Action, Inventory, Pause. Jump sits on the arc of the right-thumb cluster, between Run and
 *   Action, so it is reachable without leaving the look zone's thumb position for long.
 * The whole layer uses pointer events with touch-action: none, so iOS Safari does not scroll,
 * zoom, or select text while playing.
 */
export class TouchControls {
  readonly el: HTMLDivElement;
  private stickBase: HTMLDivElement;
  private stickKnob: HTMLDivElement;
  private stickId: number | null = null;
  private stickOrigin = { x: 0, y: 0 };
  private lookId: number | null = null;
  private lookLast = { x: 0, y: 0 };
  private runLocked = false;
  private runHeld = false;
  private lastStickDown = 0;
  private buttons = new Map<string, HTMLButtonElement>();
  private readonly radius = 56;
  onPause: () => void = () => undefined;
  onInventory: () => void = () => undefined;
  onAction: () => void = () => undefined;
  visible = false;

  constructor(parent: HTMLElement, private input: InputState) {
    const el = document.createElement('div');
    el.className = 'touch-layer';
    el.innerHTML = `
      <div class="touch-zone touch-left"></div>
      <div class="touch-zone touch-right"></div>
      <div class="stick-base"><div class="stick-knob"></div></div>
      <div class="touch-buttons">
        <button class="tbtn tbtn-pause" data-b="pause" aria-label="Pause">${ICON.pause}</button>
        <button class="tbtn tbtn-inv" data-b="inventory" aria-label="Inventory">${ICON.bag}<span>Items</span></button>
        <button class="tbtn tbtn-interact" data-b="interact" aria-label="Interact">${ICON.hand}<span>Interact</span></button>
        <button class="tbtn tbtn-action" data-b="action" aria-label="Action">${ICON.action}<span>Action</span></button>
        <button class="tbtn tbtn-crouch" data-b="crouch" aria-label="Crouch">${ICON.crouch}<span>Crouch</span></button>
        <button class="tbtn tbtn-jump" data-b="jump" aria-label="Jump">${ICON.jump}<span>Jump</span></button>
        <button class="tbtn tbtn-run" data-b="run" aria-label="Run">${ICON.run}<span>Run</span></button>
      </div>`;
    parent.appendChild(el);
    this.el = el;
    this.stickBase = el.querySelector('.stick-base') as HTMLDivElement;
    this.stickKnob = el.querySelector('.stick-knob') as HTMLDivElement;
    el.querySelectorAll<HTMLButtonElement>('.tbtn').forEach((b) => this.buttons.set(b.dataset.b!, b));

    const left = el.querySelector('.touch-left') as HTMLDivElement;
    const right = el.querySelector('.touch-right') as HTMLDivElement;
    left.addEventListener('pointerdown', this.stickDown);
    right.addEventListener('pointerdown', this.lookDown);
    addEventListener('pointermove', this.move, { passive: false });
    addEventListener('pointerup', this.up);
    addEventListener('pointercancel', this.up);

    for (const [name, b] of this.buttons) {
      b.addEventListener('pointerdown', (e) => {
        e.preventDefault();
        e.stopPropagation();
        b.classList.add('down');
        this.press(name, true);
      });
      const release = (e: Event) => {
        e.preventDefault();
        b.classList.remove('down');
        this.press(name, false);
      };
      b.addEventListener('pointerup', release);
      b.addEventListener('pointercancel', release);
      b.addEventListener('pointerleave', release);
      b.addEventListener('contextmenu', (e) => e.preventDefault());
    }
    this.setInteractVisible(false);
    this.buttons.get('action')!.classList.add('disabled');
  }

  show(v: boolean): void {
    this.visible = v;
    this.el.style.display = v ? '' : 'none';
    if (!v) this.reset();
  }

  setInteractVisible(v: boolean, label = 'Interact'): void {
    const b = this.buttons.get('interact')!;
    b.classList.toggle('hidden', !v);
    const s = b.querySelector('span');
    if (s) s.textContent = label;
  }

  setCrouched(c: boolean): void {
    this.buttons.get('crouch')!.classList.toggle('active', c);
  }

  private press(name: string, down: boolean): void {
    switch (name) {
      case 'run':
        this.runHeld = down;
        if (down && this.runLocked) this.runLocked = false;
        this.syncRun();
        break;
      case 'crouch':
        if (down) this.input.crouchToggled = true;
        break;
      case 'interact':
        if (down) this.input.interactPressed = true;
        break;
      case 'jump':
        if (down) this.input.jumpPressed = true;
        break;
      case 'pause':
        if (down) this.onPause();
        break;
      case 'inventory':
        if (down) this.onInventory();
        break;
      case 'action':
        if (down) this.onAction();
        break;
    }
  }

  private syncRun(): void {
    this.input.touchRun = this.runHeld || this.runLocked;
    this.buttons.get('run')!.classList.toggle('active', this.input.touchRun);
  }

  private stickDown = (e: PointerEvent) => {
    if (this.stickId !== null) return;
    e.preventDefault();
    this.stickId = e.pointerId;
    this.stickOrigin = { x: e.clientX, y: e.clientY };
    const now = performance.now();
    // double-tap the stick to lock running (like a sprint toggle); tap again to release
    if (now - this.lastStickDown < 300) {
      this.runLocked = !this.runLocked;
      this.syncRun();
    }
    this.lastStickDown = now;
    this.stickBase.style.transform = `translate(${e.clientX - this.radius}px, ${e.clientY - this.radius}px)`;
    this.stickBase.classList.add('on');
    this.setKnob(0, 0);
    this.input.touchMove = { x: 0, y: 0 };
  };

  private lookDown = (e: PointerEvent) => {
    if (this.lookId !== null) return;
    e.preventDefault();
    this.lookId = e.pointerId;
    this.lookLast = { x: e.clientX, y: e.clientY };
  };

  private move = (e: PointerEvent) => {
    if (e.pointerId === this.stickId) {
      e.preventDefault();
      let dx = e.clientX - this.stickOrigin.x;
      let dy = e.clientY - this.stickOrigin.y;
      const d = Math.hypot(dx, dy);
      const r = this.radius;
      if (d > r * 1.6) {
        // drag the base along so the stick never "runs out"
        const k = (d - r * 1.6) / d;
        this.stickOrigin.x += dx * k;
        this.stickOrigin.y += dy * k;
        this.stickBase.style.transform = `translate(${this.stickOrigin.x - r}px, ${this.stickOrigin.y - r}px)`;
        dx = e.clientX - this.stickOrigin.x;
        dy = e.clientY - this.stickOrigin.y;
      }
      const len = Math.min(1, Math.hypot(dx, dy) / r);
      const ang = Math.atan2(dy, dx);
      // small dead zone, then a smooth response curve
      const dz = 0.12;
      const v = len < dz ? 0 : (len - dz) / (1 - dz);
      const x = Math.cos(ang) * v;
      const y = -Math.sin(ang) * v;
      this.setKnob(Math.cos(ang) * len * r, Math.sin(ang) * len * r);
      this.input.touchMove = { x, y };
    } else if (e.pointerId === this.lookId) {
      e.preventDefault();
      const dx = e.clientX - this.lookLast.x;
      const dy = e.clientY - this.lookLast.y;
      this.lookLast = { x: e.clientX, y: e.clientY };
      // normalise by screen size so sensitivity feels the same on every phone
      const scale = 4.2 / Math.max(innerWidth, innerHeight);
      this.input.addLook(dx * scale, dy * scale);
    }
  };

  private up = (e: PointerEvent) => {
    if (e.pointerId === this.stickId) {
      this.stickId = null;
      this.stickBase.classList.remove('on');
      this.setKnob(0, 0);
      this.input.touchMove = null;
    } else if (e.pointerId === this.lookId) {
      this.lookId = null;
    }
  };

  private setKnob(x: number, y: number): void {
    this.stickKnob.style.transform = `translate(${x}px, ${y}px)`;
  }

  reset(): void {
    this.stickId = this.lookId = null;
    this.input.touchMove = null;
    this.runHeld = this.runLocked = false;
    this.syncRun();
    this.stickBase.classList.remove('on');
    this.buttons.forEach((b) => b.classList.remove('down'));
  }
}

const svg = (p: string) =>
  `<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${p}</svg>`;

const ICON = {
  pause: svg('<path d="M9 6v12M15 6v12"/>'),
  bag: svg('<path d="M6 8h12l-1 12H7L6 8z"/><path d="M9 8V6a3 3 0 0 1 6 0v2"/>'),
  hand: svg('<path d="M8 13V6.5a1.5 1.5 0 0 1 3 0V12M11 11V5a1.5 1.5 0 0 1 3 0v6M14 11V6.5a1.5 1.5 0 0 1 3 0V14a6 6 0 0 1-6 6h-.5A5.5 5.5 0 0 1 6 17.5L4.5 14a1.5 1.5 0 0 1 2.6-1.4L8 14"/>'),
  action: svg('<circle cx="12" cy="12" r="7"/><path d="M12 3v4M12 17v4M3 12h4M17 12h4"/>'),
  crouch: svg('<circle cx="12" cy="5" r="2"/><path d="M10 9l-2 5 4 1 1 5M12 15l4-2-2-4h-4"/>'),
  jump: svg('<circle cx="12" cy="4.5" r="2"/><path d="M12 8v6M8 10l4-2 4 2M9 20l3-6 3 6M5 22h14"/>'),
  run: svg('<circle cx="14" cy="4.5" r="2"/><path d="M8 21l3-6 3 2v5M6 11l3-3h4l3 4 3 1M11 15l1-5"/>'),
};
