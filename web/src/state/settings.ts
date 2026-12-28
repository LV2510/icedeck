export interface Settings {
  deviceName: string;
  warm: number;
  hot: number;
  volumeStep: number;
}

export const VOLUME_STEPS = [1, 2, 5, 10] as const;
export const WARM_MIN = 45;
export const HOT_MAX = 100;
export const MIN_GAP = 5;

export const defaultSettings: Settings = { deviceName: 'iPad', warm: 65, hot: 80, volumeStep: 5 };

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** Makes any stored or edited value usable. Warm always stays below hot. */
export function cleanSettings(raw: unknown): Settings {
  const r = (typeof raw === 'object' && raw !== null ? raw : {}) as Record<string, unknown>;
  const int = (v: unknown, fallback: number) => (typeof v === 'number' && Number.isFinite(v) ? Math.round(v) : fallback);
  const warm = clamp(int(r.warm, defaultSettings.warm), WARM_MIN, HOT_MAX - MIN_GAP);
  return {
    deviceName: typeof r.deviceName === 'string' ? r.deviceName.slice(0, 40) : defaultSettings.deviceName,
    warm,
    hot: clamp(int(r.hot, defaultSettings.hot), warm + MIN_GAP, HOT_MAX),
    volumeStep: VOLUME_STEPS.find((s) => s === r.volumeStep) ?? defaultSettings.volumeStep,
  };
}

/** localStorage that never throws (it can be blocked or full). */
export const storage = {
  get(key: string): string | null {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  },
  set(key: string, value: string | null): void {
    try {
      if (value === null) localStorage.removeItem(key);
      else localStorage.setItem(key, value);
    } catch {
      // Nothing to do: the value lives on in memory only.
    }
  },
};

export function loadSettings(key: string): Settings {
  try {
    return cleanSettings(JSON.parse(storage.get(key) ?? '{}'));
  } catch {
    return defaultSettings;
  }
}
