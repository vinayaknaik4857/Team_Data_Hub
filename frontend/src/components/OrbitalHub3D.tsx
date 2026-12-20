import React, { useState } from "react";
import { Layers } from "lucide-react";

const SATELLITES = [
  {
    id: "github",
    label: "GitHub",
    detail: "Repos · PRs · Commits",
    color: "bg-indigoquiet-soft text-indigoquiet border-indigoquiet/35",
    orbitDuration: "18s",
    radiusX: 118,
    radiusY: 42,
    startAngle: "0deg",
  },
  {
    id: "jira",
    label: "Jira",
    detail: "Projects · Issues · Priorities",
    color: "bg-terracotta-soft text-terracotta-deep border-terracotta/35",
    orbitDuration: "22s",
    radiusX: 118,
    radiusY: 42,
    startAngle: "120deg",
  },
  {
    id: "slack",
    label: "Slack",
    detail: "Channels · Issue Refs",
    color: "bg-sage-soft text-sage-deep border-sage/35",
    orbitDuration: "20s",
    radiusX: 118,
    radiusY: 42,
    startAngle: "240deg",
  },
];

/** Lightweight CSS 3D orbital visualization of NEXUS unifying GitHub, Jira & Slack. */
export const OrbitalHub3D: React.FC<{ compact?: boolean }> = ({ compact = false }) => {
  const [active, setActive] = useState<string>("github");
  const selected = SATELLITES.find((s) => s.id === active) ?? SATELLITES[0];
  const scale = compact ? 0.82 : 1;

  return (
    <div className="flex flex-col items-center justify-center select-none">
      <div
        className="relative flex items-center justify-center"
        style={{
          width: 280 * scale,
          height: 190 * scale,
          perspective: "850px",
        }}
      >
        {/* Tilted 3D orbital planes */}
        <div
          className="absolute rounded-full border border-terracotta/25"
          style={{
            width: 238 * scale,
            height: 238 * scale,
            transform: "rotateX(72deg) rotateZ(-8deg)",
            boxShadow: "0 0 36px rgba(194, 106, 74, 0.14)",
          }}
        />
        <div
          className="absolute rounded-full border border-sage/25"
          style={{
            width: 192 * scale,
            height: 192 * scale,
            transform: "rotateX(68deg) rotateY(22deg)",
          }}
        />

        {/* Core 3D nucleus */}
        <div className="relative z-10 flex flex-col items-center justify-center animate-float-slow">
          <div className="absolute h-20 w-20 rounded-full bg-terracotta/15 blur-xl" />
          <div
            className="relative h-14 w-14 rounded-2xl bg-gradient-to-br from-terracotta via-[#D07F56] to-amberwarm flex items-center justify-center text-white shadow-float border border-white/40"
            style={{ transform: "rotate(-6deg)" }}
          >
            <Layers className="h-6 w-6" />
          </div>
          <span className="mt-1.5 text-[10px] font-mono uppercase tracking-[0.2em] text-ink-soft">
            NEXUS Core
          </span>
        </div>

        {/* Orbiting provider pills */}
        {SATELLITES.map((sat, idx) => {
          const isActive = sat.id === active;
          const positions = [
            { top: "14%", left: "4%" },
            { top: "14%", right: "4%" },
            { bottom: "6%", left: "50%", transform: "translateX(-50%)" },
          ];
          return (
            <button
              key={sat.id}
              type="button"
              onClick={() => setActive(sat.id)}
              onMouseEnter={() => setActive(sat.id)}
              style={{
                ...positions[idx],
                animationDelay: `${idx * -1.4}s`,
              }}
              className={`absolute z-20 rounded-xl border px-3 py-1.5 text-xs font-semibold shadow-soft backdrop-blur-sm animate-float-slow transition-all duration-200 ${
                sat.color
              } ${isActive ? "scale-110 ring-2 ring-terracotta/25 shadow-float" : "opacity-85 hover:opacity-100"}`}
            >
              {sat.label}
            </button>
          );
        })}
      </div>

      {/* Live readout of focused provider */}
      <div className="mt-1 rounded-full border border-border bg-surface/90 px-3.5 py-1 text-[11px] font-mono text-ink-soft shadow-sm">
        <span className="font-semibold text-ink">{selected.label}:</span> {selected.detail}
      </div>
    </div>
  );
};
