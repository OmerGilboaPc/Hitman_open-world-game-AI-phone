/**
 * Persistent player settings and rendering quality profiles (LocalStorage).
 */

export type QualityId = 'high' | 'mobile' | 'auto';

export interface QualityProfile {
  id: Exclude<QualityId, 'auto'>;
  label: string;
  /** Upper bound of the device pixel ratio used for rendering. */
  maxPixelRatio: number;
  /** Lower bound the adaptive resolution controller may drop to. */
  minPixelRatio: number;
  /** Initial pixel ratio before adaptation kicks in. */
  startPixelRatio: number;
  msaa: number;
  fxaa: boolean;
  bloom: boolean;
  /** Real-time shadow map for characters (otherwise blob contact shadows only). */
  shadows: boolean;
  shadowMapSize: number;
  anisotropy: number;
  /** Maximum texture edge used for furniture / architecture textures. */
  maxTextureSize: number;
  /** Ambient NPC animation update rate divisor at distance. */
  farAnimStep: number;
  /** NPCs farther than this from the player are not drawn or animated (m). */
  npcDrawDistance: number;
}

export const PROFILES: Record<Exclude<QualityId, 'auto'>, QualityProfile> = {
  high: {
    id: 'high',
    label: 'High quality',
    maxPixelRatio: 2,
    minPixelRatio: 1,
    startPixelRatio: 1.75,
    msaa: 4,
    fxaa: false,
    bloom: true,
    shadows: true,
    shadowMapSize: 2048,
    anisotropy: 8,
    maxTextureSize: 2048,
    farAnimStep: 1,
    npcDrawDistance: 60,
  },
  mobile: {
    id: 'mobile',
    label: 'Mobile optimized',
    maxPixelRatio: 1.6,
    minPixelRatio: 0.75,
    startPixelRatio: 1.25,
    msaa: 0,
    fxaa: true,
    bloom: true,
    shadows: false,
    shadowMapSize: 1024,
    anisotropy: 4,
    maxTextureSize: 1024,
    farAnimStep: 2,
    npcDrawDistance: 30,
  },
};

export interface Settings {
  quality: QualityId;
  adaptiveResolution: boolean;
  lookSensitivity: number;
  invertY: boolean;
  showStats: boolean;
  exposure: number;
}

const KEY = 'aurelian.settings.v1';

const DEFAULTS: Settings = {
  quality: 'auto',
  adaptiveResolution: true,
  lookSensitivity: 1,
  invertY: false,
  showStats: false,
  exposure: 1,
};

export function isTouchDevice(): boolean {
  return matchMedia('(pointer: coarse)').matches || navigator.maxTouchPoints > 0;
}

export function isIOS(): boolean {
  return /iP(hone|ad|od)/.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
}

export function resolveProfile(q: QualityId): QualityProfile {
  if (q === 'auto') return isTouchDevice() ? PROFILES.mobile : PROFILES.high;
  return PROFILES[q];
}

export function loadSettings(): Settings {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return { ...DEFAULTS };
    return { ...DEFAULTS, ...(JSON.parse(raw) as Partial<Settings>) };
  } catch {
    return { ...DEFAULTS };
  }
}

export function saveSettings(s: Settings): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(s));
  } catch {
    /* private mode / quota: settings stay in memory */
  }
}
