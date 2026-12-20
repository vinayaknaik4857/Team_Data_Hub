import React, { useEffect, useState } from "react";
import { ArrowRight, Database, GitBranch, Layers, ShieldCheck, Sparkles } from "lucide-react";

/** Smooth eased numeric count-up for executive KPIs. */
export const CountUp: React.FC<{
  value: number;
  decimals?: number;
  suffix?: string;
  durationMs?: number;
}> = ({ value, decimals = 0, suffix = "", durationMs = 750 }) => {
  const [display, setDisplay] = useState(0);

  useEffect(() => {
    let raf = 0;
    const start = performance.now();
    const target = Number.isFinite(value) ? value : 0;

    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / durationMs);
      // easeOutQuart
      const eased = 1 - Math.pow(1 - t, 4);
      setDisplay(target * eased);
      if (t < 1) {
        raf = requestAnimationFrame(tick);
      }
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, durationMs]);

  return (
    <span className="tabular-nums">
      {display.toFixed(decimals)}
      {suffix}
    </span>
  );
};

/** Subtle living status pulse dot. */
export const LivePulse: React.FC<{ colorClass?: string }> = ({ colorClass = "bg-sage" }) => (
  <span className="relative inline-flex h-2.5 w-2.5 shrink-0">
    <span className={`absolute inline-flex h-full w-full rounded-full ${colorClass} animate-pulse-ring`} />
    <span className={`relative inline-flex h-2.5 w-2.5 rounded-full ${colorClass}`} />
  </span>
);

/** Animated SVG radial Data Trust gauge. */
export const TrustRing: React.FC<{
  score: number | null;
  size?: number;
  label?: string;
}> = ({ score, size = 128, label = "Trust Score" }) => {
  const safe = score === null ? 0 : Math.max(0, Math.min(100, score));
  const stroke = 10;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const [offset, setOffset] = useState(circumference);

  useEffect(() => {
    const timer = requestAnimationFrame(() => {
      setOffset(circumference - (safe / 100) * circumference);
    });
    return () => cancelAnimationFrame(timer);
  }, [safe, circumference]);

  const color =
    score === null ? "#CFC3B0" : safe >= 85 ? "#4D7C6B" : safe >= 60 ? "#C98A2E" : "#B85450";

  return (
    <div className="relative inline-flex items-center justify-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="#EAE2D4"
          strokeWidth={stroke}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={color}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          style={{ transition: "stroke-dashoffset 950ms cubic-bezier(0.22, 1, 0.36, 1)" }}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
        <span className="font-serif text-3xl leading-none text-ink">
          {score === null ? "—" : <CountUp value={safe} decimals={1} />}
        </span>
        <span className="text-[10px] uppercase tracking-[0.14em] text-ink-muted mt-1">{label}</span>
      </div>
    </div>
  );
};

/** Creative horizontal storytelling strip illustrating NEXUS's live data architecture. */
export const KnowledgeJourney: React.FC = () => {
  const stages = [
    { icon: Layers, title: "Ingest", desc: "GitHub · Jira · Slack", tone: "bg-indigoquiet-soft text-indigoquiet" },
    { icon: Database, title: "Raw JSONB", desc: "Immutable & versioned", tone: "bg-surface-elevated text-ink-soft" },
    { icon: GitBranch, title: "ContextGraph", desc: "Evidence-backed edges", tone: "bg-terracotta-soft text-terracotta-deep" },
    { icon: ShieldCheck, title: "Data Trust", desc: "0.30F·0.25C·0.25V·0.20U", tone: "bg-sage-soft text-sage-deep" },
    { icon: Sparkles, title: "AI Insights", desc: "Read-only RLS views", tone: "bg-amberwarm-soft text-[#8C5B12]" },
  ];

  return (
    <div className="warm-card p-4 lg:p-5 animate-fade-up">
      <div className="flex flex-col lg:flex-row lg:items-center gap-3 lg:gap-2">
        {stages.map((stage, idx) => {
          const Icon = stage.icon;
          return (
            <React.Fragment key={stage.title}>
              <div className="flex-1 flex items-center gap-3 rounded-xl border border-border/80 bg-surface-elevated/45 px-3 py-2.5 hover:bg-surface transition-colors">
                <div className={`h-8 w-8 rounded-lg flex items-center justify-center shrink-0 ${stage.tone}`}>
                  <Icon className="h-4 w-4" />
                </div>
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-ink truncate">{stage.title}</div>
                  <div className="text-[11px] text-ink-muted truncate">{stage.desc}</div>
                </div>
              </div>
              {idx < stages.length - 1 && (
                <div className="hidden lg:flex items-center px-0.5 shrink-0">
                  <div className="w-5 h-[2px] animate-flow-line rounded-full" />
                  <ArrowRight className="h-3 w-3 text-terracotta/70 -ml-1" />
                </div>
              )}
            </React.Fragment>
          );
        })}
      </div>
    </div>
  );
};
