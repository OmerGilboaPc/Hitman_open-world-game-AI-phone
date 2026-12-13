/**
 * Unified input state. Keyboard/mouse (desktop) and the touch controls both write into this,
 * gameplay code only reads it.
 */
export class InputState {
  /** Movement intent, x = right, y = forward, length <= 1. */
  move = { x: 0, y: 0 };
  /** Accumulated look delta in radians since last consume(). */
  look = { x: 0, y: 0 };
  run = false;
  crouchToggled = false;
  jumpPressed = false;
  interactPressed = false;
  pausePressed = false;

  private keys = new Set<string>();
  private runToggle = false;
  private pointerLocked = false;
  private dragging = false;
  sensitivity = 1;
  invertY = false;
  enabled = true;

  constructor(private canvas: HTMLCanvasElement) {
    addEventListener('keydown', this.onKeyDown);
    addEventListener('keyup', this.onKeyUp);
    addEventListener('blur', () => this.keys.clear());
    canvas.addEventListener('mousedown', this.onMouseDown);
    addEventListener('mouseup', () => (this.dragging = false));
    addEventListener('mousemove', this.onMouseMove);
    document.addEventListener('pointerlockchange', () => {
      const was = this.pointerLocked;
      this.pointerLocked = document.pointerLockElement === this.canvas;
      // Browsers swallow the Escape keydown that ends pointer lock, so treat losing the lock as
      // a pause request (the standard desktop behaviour).
      if (was && !this.pointerLocked && this.enabled) this.pausePressed = true;
    });
  }

  private onKeyDown = (e: KeyboardEvent) => {
    if (!this.enabled && e.code !== 'Escape') return;
    if (e.code === 'Space') e.preventDefault();
    if (e.repeat) return;
    this.keys.add(e.code);
    if (e.code === 'KeyC' || e.code === 'ControlLeft') this.crouchToggled = true;
    if (e.code === 'Space') this.jumpPressed = true;
    if (e.code === 'KeyE' || e.code === 'KeyF') this.interactPressed = true;
    if (e.code === 'Escape' || e.code === 'KeyP') this.pausePressed = true;
    if (e.code === 'CapsLock') this.runToggle = !this.runToggle;
  };

  private onKeyUp = (e: KeyboardEvent) => {
    this.keys.delete(e.code);
  };

  private onMouseDown = (e: MouseEvent) => {
    if (!this.enabled || e.button !== 0) return;
    this.dragging = true;
    if (!this.pointerLocked && this.canvas.requestPointerLock) {
      // Pointer lock gives the classic third-person mouse look on desktop. If the browser
      // refuses it, click-and-drag still rotates the camera.
      try {
        const r = this.canvas.requestPointerLock() as unknown;
        if (r instanceof Promise) r.catch(() => undefined);
      } catch {
        /* ignore */
      }
    }
  };

  private onMouseMove = (e: MouseEvent) => {
    if (!this.enabled) return;
    if (this.pointerLocked || this.dragging) this.addLook(e.movementX * 0.0025, e.movementY * 0.0025);
  };

  releasePointer(): void {
    if (document.pointerLockElement) document.exitPointerLock();
  }

  addLook(dx: number, dy: number): void {
    this.look.x += dx * this.sensitivity;
    this.look.y += dy * this.sensitivity * (this.invertY ? -1 : 1);
  }

  /** Touch controls set this every frame they are active. */
  touchMove: { x: number; y: number } | null = null;
  touchRun = false;

  update(): void {
    let x = 0;
    let y = 0;
    const k = this.keys;
    if (k.has('KeyW') || k.has('ArrowUp')) y += 1;
    if (k.has('KeyS') || k.has('ArrowDown')) y -= 1;
    if (k.has('KeyD') || k.has('ArrowRight')) x += 1;
    if (k.has('KeyA') || k.has('ArrowLeft')) x -= 1;
    const len = Math.hypot(x, y);
    if (len > 1) {
      x /= len;
      y /= len;
    }
    if (this.touchMove && (Math.abs(this.touchMove.x) > 0.01 || Math.abs(this.touchMove.y) > 0.01)) {
      x = this.touchMove.x;
      y = this.touchMove.y;
    }
    if (!this.enabled) x = y = 0;
    this.move.x = x;
    this.move.y = y;
    this.run = this.enabled && (k.has('ShiftLeft') || k.has('ShiftRight') || this.runToggle || this.touchRun);
  }

  consumeLook(): { x: number; y: number } {
    const l = { x: this.look.x, y: this.look.y };
    this.look.x = this.look.y = 0;
    return l;
  }

  consumeCrouch(): boolean {
    const v = this.crouchToggled;
    this.crouchToggled = false;
    return v;
  }

  consumeJump(): boolean {
    const v = this.jumpPressed;
    this.jumpPressed = false;
    return v;
  }

  consumeInteract(): boolean {
    const v = this.interactPressed;
    this.interactPressed = false;
    return v;
  }

  consumePause(): boolean {
    const v = this.pausePressed;
    this.pausePressed = false;
    return v;
  }
}
