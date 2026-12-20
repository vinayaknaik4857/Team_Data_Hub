import React from "react";

export const PageHeader: React.FC<{
  eyebrow?: string;
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}> = ({ eyebrow, title, subtitle, actions }) => (
  <div className="flex flex-wrap items-end justify-between gap-4 pb-1">
    <div className="space-y-1">
      {eyebrow && (
        <div className="text-[11px] font-semibold uppercase tracking-[0.16em] text-terracotta">
          {eyebrow}
        </div>
      )}
      <h1 className="text-3xl font-serif tracking-tight text-ink leading-none">{title}</h1>
      {subtitle && <p className="text-sm text-ink-soft pt-1 max-w-2xl">{subtitle}</p>}
    </div>
    {actions && <div className="flex items-center gap-2.5">{actions}</div>}
  </div>
);

export const MetricCard: React.FC<{
  label: string;
  value: string | number;
  hint?: string;
  accent?: "terracotta" | "sage" | "amber" | "indigo";
  icon?: React.ReactNode;
}> = ({ label, value, hint, accent = "terracotta", icon }) => {
  const accentStyles = {
    terracotta: {
      text: "text-terracotta-deep",
      chip: "bg-terracotta-soft text-terracotta-deep",
      bar: "from-terracotta/80 to-amberwarm/60",
    },
    sage: {
      text: "text-sage-deep",
      chip: "bg-sage-soft text-sage-deep",
      bar: "from-sage/80 to-sage/40",
    },
    amber: {
      text: "text-amberwarm",
      chip: "bg-amberwarm-soft text-amberwarm",
      bar: "from-amberwarm/80 to-terracotta/40",
    },
    indigo: {
      text: "text-indigoquiet",
      chip: "bg-indigoquiet-soft text-indigoquiet",
      bar: "from-indigoquiet/80 to-indigoquiet/40",
    },
  }[accent];

  return (
    <div className="warm-card p-5 relative overflow-hidden group hover:-translate-y-0.5 hover:shadow-float transition-all duration-200">
      <div className={`absolute inset-x-0 top-0 h-[3px] bg-gradient-to-r ${accentStyles.bar} opacity-75`} />
      <div className="flex items-start justify-between gap-2">
        <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-muted">
          {label}
        </span>
        {icon && <span className={`p-1.5 rounded-lg ${accentStyles.chip}`}>{icon}</span>}
      </div>
      <div className={`mt-3 text-3xl font-semibold tracking-tight tabular-nums ${accentStyles.text}`}>
        {value}
      </div>
      {hint && <div className="mt-1.5 text-xs text-ink-muted">{hint}</div>}
    </div>
  );
};

export const StatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const s = (status || "").toUpperCase();
  const cls =
    ["CONNECTED", "SUCCEEDED", "VALID", "HEALTHY", "ACTIVE", "DONE", "ALLOW", "OK"].includes(s)
      ? "bg-sage-soft text-sage-deep border-sage/25"
      : ["PARTIAL", "DEGRADED", "WARNING", "IN_PROGRESS", "IN_REVIEW", "PENDING", "RUNNING"].includes(s)
        ? "bg-amberwarm-soft text-[#8C5B12] border-amberwarm/30"
        : ["FAILED", "ERROR", "CRITICAL", "INVALID", "DENY", "NEEDS_REAUTH"].includes(s)
          ? "bg-clay-soft text-clay border-clay/30"
          : "bg-surface-elevated text-ink-soft border-border";
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full border text-[11px] font-medium font-mono ${cls}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current opacity-80" />
      {status}
    </span>
  );
};

export const StateBox: React.FC<{
  loading?: boolean;
  error?: Error | null;
  empty?: boolean;
  emptyMessage?: string;
  children: React.ReactNode;
}> = ({ loading, error, empty, emptyMessage = "No records found yet.", children }) => {
  if (loading) {
    return (
      <div className="warm-card p-10 flex flex-col items-center justify-center gap-3 text-sm text-ink-muted">
        <div className="h-6 w-6 rounded-full border-2 border-border border-t-terracotta animate-spin" />
        <span>Fetching live workspace data...</span>
      </div>
    );
  }
  if (error) {
    return (
      <div className="rounded-2xl border border-clay/30 bg-clay-soft p-6 text-sm text-clay">
        Unable to load data: {error.message}
      </div>
    );
  }
  if (empty) {
    return (
      <div className="warm-card p-10 text-center text-sm text-ink-muted border-dashed">
        {emptyMessage}
      </div>
    );
  }
  return <>{children}</>;
};
