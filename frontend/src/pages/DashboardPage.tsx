import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, GitBranch, Plug, ShieldCheck } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiFetch } from "../api/client";
import { CountUp, KnowledgeJourney, LivePulse, TrustRing } from "../components/motion";
import { OrbitalHub3D } from "../components/OrbitalHub3D";
import { Tilt3DCard } from "../components/Tilt3DCard";
import { PageHeader, StateBox, StatusBadge } from "../components/ui";

interface OverviewResponse {
  kpis: {
    projects: number;
    total_tasks: number;
    unresolved_tasks: number;
    pull_requests: number;
    activities: number;
    graph_relationships: number;
    connected_providers: number;
    trust_score: number | null;
  };
  activity_by_provider: Array<{ provider: string; count: number }>;
  recent_jobs: Array<{
    id: string;
    status: string;
    trigger_type: string;
    records_fetched: number;
    completed_at: string | null;
  }>;
}

const PROVIDER_COLORS: Record<string, string> = {
  github: "#596094",
  jira: "#C26A4A",
  slack: "#4D7C6B",
};

export const DashboardPage: React.FC = () => {
  const { data, isLoading, error } = useQuery<OverviewResponse>({
    queryKey: ["analytics", "overview"],
    queryFn: () => apiFetch<OverviewResponse>("/api/analytics/overview"),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Workspace Overview"
        title="Organisation Dashboard"
        subtitle="Live intelligence unified from PostgreSQL across GitHub, Jira, and Slack."
        actions={
          <div className="inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3 py-1.5 text-xs font-mono text-sage-deep shadow-sm">
            <LivePulse />
            <span>RLS Active</span>
          </div>
        }
      />

      <KnowledgeJourney />

      <StateBox loading={isLoading} error={error as Error | null}>
        {data && (
          <>
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="warm-card p-5 animate-fade-up stagger-1 hover:-translate-y-0.5 hover:shadow-float transition-all">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                    Connected Providers
                  </span>
                  <span className="p-1.5 rounded-lg bg-indigoquiet-soft text-indigoquiet">
                    <Plug className="h-4 w-4" />
                  </span>
                </div>
                <div className="mt-3 text-3xl font-semibold text-indigoquiet">
                  <CountUp value={data.kpis.connected_providers} />
                </div>
                <div className="mt-1 text-xs text-ink-muted">{data.kpis.projects} unified projects</div>
              </div>

              <div className="warm-card p-5 animate-fade-up stagger-2 hover:-translate-y-0.5 hover:shadow-float transition-all">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                    Unresolved Tasks
                  </span>
                  <span className="p-1.5 rounded-lg bg-amberwarm-soft text-amberwarm">
                    <Activity className="h-4 w-4" />
                  </span>
                </div>
                <div className="mt-3 text-3xl font-semibold text-amberwarm">
                  <CountUp value={data.kpis.unresolved_tasks} />
                </div>
                <div className="mt-1 text-xs text-ink-muted">of {data.kpis.total_tasks} tracked items</div>
              </div>

              <div className="warm-card p-5 animate-fade-up stagger-3 hover:-translate-y-0.5 hover:shadow-float transition-all">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                    ContextGraph Links
                  </span>
                  <span className="p-1.5 rounded-lg bg-terracotta-soft text-terracotta-deep">
                    <GitBranch className="h-4 w-4" />
                  </span>
                </div>
                <div className="mt-3 text-3xl font-semibold text-terracotta-deep">
                  <CountUp value={data.kpis.graph_relationships} />
                </div>
                <div className="mt-1 text-xs text-ink-muted">Evidence-backed edges</div>
              </div>

              <div className="warm-card p-5 animate-fade-up stagger-4 hover:-translate-y-0.5 hover:shadow-float transition-all">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-muted">
                    Total Activities
                  </span>
                  <span className="p-1.5 rounded-lg bg-sage-soft text-sage-deep">
                    <ShieldCheck className="h-4 w-4" />
                  </span>
                </div>
                <div className="mt-3 text-3xl font-semibold text-sage-deep">
                  <CountUp value={data.kpis.activities} />
                </div>
                <div className="mt-1 text-xs text-ink-muted">{data.kpis.pull_requests} pull requests</div>
              </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
              <Tilt3DCard className="lg:col-span-4 rounded-2xl">
                <div className="warm-card p-6 h-full animate-fade-up stagger-3 flex flex-col items-center justify-center text-center">
                  <div className="text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-muted mb-3">
                    Composite Data Trust
                  </div>
                  <TrustRing score={data.kpis.trust_score} size={146} label="Trust" />
                  <p className="text-[11px] font-mono text-ink-muted mt-3">
                    0.30F + 0.25C + 0.25V + 0.20U
                  </p>
                </div>
              </Tilt3DCard>

              <Tilt3DCard className="lg:col-span-4 rounded-2xl">
                <div className="warm-card p-5 h-full animate-fade-up stagger-4 flex flex-col items-center justify-center">
                  <div className="text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-muted mb-1">
                    3D Signal Topology
                  </div>
                  <OrbitalHub3D compact />
                </div>
              </Tilt3DCard>

              <div className="lg:col-span-4 warm-card p-6 animate-fade-up stagger-5">
                <div className="flex items-center justify-between mb-4">
                  <h2 className="text-sm font-semibold text-ink">Activity by Provider</h2>
                  <span className="text-[11px] font-mono text-ink-muted">Live SQL</span>
                </div>
                <div className="h-52">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.activity_by_provider}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E3DACB" vertical={false} />
                      <XAxis dataKey="provider" stroke="#8A8072" fontSize={12} tickLine={false} axisLine={false} />
                      <YAxis stroke="#8A8072" fontSize={12} tickLine={false} axisLine={false} />
                      <Tooltip
                        contentStyle={{
                          background: "#FFFCF7",
                          border: "1px solid #E3DACB",
                          borderRadius: 12,
                          color: "#221F1A",
                        }}
                      />
                      <Bar dataKey="count" radius={[8, 8, 0, 0]} maxBarSize={52}>
                        {data.activity_by_provider.map((entry) => (
                          <Cell
                            key={entry.provider}
                            fill={PROVIDER_COLORS[entry.provider.toLowerCase()] ?? "#C26A4A"}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>

            <div className="warm-card p-6 animate-fade-up stagger-5">
              <h2 className="text-sm font-semibold text-ink mb-4">Recent Synchronisation Jobs</h2>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
                {data.recent_jobs.length === 0 ? (
                  <div className="text-xs text-ink-muted">No sync jobs executed yet.</div>
                ) : (
                  data.recent_jobs.map((j) => (
                    <div
                      key={j.id}
                      className="flex items-center justify-between text-xs border border-border rounded-xl px-3.5 py-2.5 bg-surface-elevated/55"
                    >
                      <div>
                        <div className="font-mono font-medium text-ink">{j.trigger_type}</div>
                        <div className="text-[11px] text-ink-muted">{j.records_fetched} fetched</div>
                      </div>
                      <StatusBadge status={j.status} />
                    </div>
                  ))
                )}
              </div>
            </div>
          </>
        )}
      </StateBox>
    </div>
  );
};
