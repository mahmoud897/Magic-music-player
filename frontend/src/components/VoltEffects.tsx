interface VoltBoltLoaderProps {
  className?: string;
}

/** Minimalist electric bolt that pulses while resolving/loading a track. */
export function VoltBoltLoader({ className = "h-4 w-4" }: VoltBoltLoaderProps) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      className={`${className} volt-bolt-pulse`}
      aria-hidden="true"
    >
      <path
        d="M13.5 2L5.5 13.2H11.5L10.3 22L18.5 10.8H12.5L13.5 2Z"
        fill="currentColor"
      />
    </svg>
  );
}

interface VoltWaveProps {
  active?: boolean;
  className?: string;
}

/** Crisp 4-bar minimalist electric pulse visualizer for active playback. */
export function VoltWave({ active = true, className = "h-3.5" }: VoltWaveProps) {
  return (
    <span className={`inline-flex items-end gap-[2px] ${className}`} aria-hidden="true">
      <span
        className={`w-[2px] h-full rounded-full bg-[var(--accent)] ${
          active ? "eq-bar" : "h-1.5 opacity-50"
        }`}
      />
      <span
        className={`w-[2px] h-full rounded-full bg-[var(--accent)] ${
          active ? "eq-bar eq-bar-2" : "h-2.5 opacity-50"
        }`}
      />
      <span
        className={`w-[2px] h-full rounded-full bg-[var(--accent)] ${
          active ? "eq-bar eq-bar-3" : "h-1.5 opacity-50"
        }`}
      />
      <span
        className={`w-[2px] h-full rounded-full bg-[var(--accent)] ${
          active ? "eq-bar eq-bar-4" : "h-2 opacity-50"
        }`}
      />
    </span>
  );
}
