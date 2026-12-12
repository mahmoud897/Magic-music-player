import { useState } from "react";

interface VoltSliderProps {
  min: number;
  max: number;
  step?: number;
  value: number;
  onChange: (val: number) => void;
  onCommit?: () => void;
  active?: boolean;
  loading?: boolean;
  boostThreshold?: number;
  title?: string;
  ariaLabel?: string;
  className?: string;
  compact?: boolean;
}

/**
 * Minimalist Voltra electric slider:
 * - Crisp accent filled rail with subtle electric current sheen when active
 * - High-voltage gliding pulse beam when loading/resolving
 * - Tactile node thumb with subtle accent ring & electric hover glow
 */
export function VoltSlider({
  min,
  max,
  step = 1,
  value,
  onChange,
  onCommit,
  active = false,
  loading = false,
  boostThreshold,
  title,
  ariaLabel,
  className = "flex-1",
  compact = false,
}: VoltSliderProps) {
  const [dragging, setDragging] = useState(false);

  const safeMax = max > min ? max : min + 1;
  const clamped = Math.min(safeMax, Math.max(min, value));
  const pct = ((clamped - min) / (safeMax - min)) * 100;
  const isBoosted = boostThreshold !== undefined && clamped > boostThreshold;

  return (
    <div
      className={`group relative flex items-center select-none ${compact ? "h-4" : "h-5"} ${className}`}
      title={title}
    >
      {/* Background Rail */}
      <div
        className={`relative w-full overflow-hidden rounded-full bg-white/12 transition-[height] duration-150 ${
          compact
            ? "h-[3px] group-hover:h-[4px]"
            : dragging
            ? "h-[5px]"
            : "h-[4px] group-hover:h-[5px]"
        }`}
      >
        {loading ? (
          <div className="volt-loading-beam" />
        ) : (
          <div
            className={`h-full rounded-full transition-[background-color] duration-150 ${
              active ? "volt-current-sheen" : ""
            }`}
            style={{
              width: `${pct}%`,
              backgroundColor: isBoosted ? "var(--warning)" : "var(--accent)",
              boxShadow:
                active || dragging
                  ? `0 0 8px ${isBoosted ? "rgba(240,178,50,0.45)" : "color-mix(in srgb, var(--accent) 55%, transparent)"}`
                  : "none",
            }}
          />
        )}
      </div>

      {/* Subtle Electric Arc Hairline when loading */}
      {loading ? (
        <svg
          viewBox="0 0 120 10"
          preserveAspectRatio="none"
          className="pointer-events-none absolute inset-x-0 h-2.5 w-full opacity-75"
          aria-hidden="true"
        >
          <polyline
            points="0,5 16,5 21,2 25,8 30,5 54,5 59,1.8 63,8.2 68,5 94,5 99,2.5 103,7.5 108,5 120,5"
            fill="none"
            stroke="var(--accent)"
            strokeWidth="1.25"
            strokeLinecap="round"
            strokeLinejoin="round"
            className="volt-arc-path"
          />
        </svg>
      ) : null}

      {/* Minimalist Electric Node Thumb */}
      {!loading ? (
        <span
          aria-hidden="true"
          className={`pointer-events-none absolute top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-[var(--text-primary)] transition-transform duration-120 ${
            compact ? "h-2.5 w-2.5" : "h-3 w-3"
          } ${
            dragging
              ? "scale-125 ring-2 ring-[var(--accent)]"
              : "scale-95 group-hover:scale-115 group-hover:ring-2 group-hover:ring-[var(--accent)]/80"
          } ${active && !dragging ? "volt-ring-pulse" : ""}`}
          style={{
            left: `${pct}%`,
            boxShadow: dragging
              ? `0 0 10px ${isBoosted ? "var(--warning)" : "var(--accent)"}`
              : "0 1px 4px rgba(0, 0, 0, 0.55)",
          }}
        />
      ) : null}

      {/* Native Accessible Range Input Hit Area */}
      <input
        type="range"
        min={min}
        max={safeMax}
        step={step}
        value={clamped}
        aria-label={ariaLabel || title}
        onPointerDown={() => setDragging(true)}
        onChange={(e) => onChange(Number(e.target.value))}
        onPointerUp={() => {
          setDragging(false);
          onCommit?.();
        }}
        onKeyUp={() => onCommit?.()}
        onBlur={() => {
          setDragging(false);
          onCommit?.();
        }}
        className="absolute inset-0 z-10 h-full w-full cursor-pointer opacity-0"
      />
    </div>
  );
}
