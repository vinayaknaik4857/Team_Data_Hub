import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiFetch } from "../api/client";
import { CountUp } from "../components/motion";
import { PageHeader, StateBox } from "../components/ui";

interface ProjectMetric {
  project_id: string;
  project_name: string;
  provider: string;
  team_name: string;
  total_items: number;
  unresolved_count: number;
  high_priority_unresolved: number;
  resolved_count: number;
}

interface TeamMetric {
  team_id: string;
  team_name: string;
  total_activities: number;
  commits: number;
  pull_requests: number;
  discussion_refs: number;
}

export const AnalyticsPage: React.FC = () => {
  const projQuery = useQuery<{ items: ProjectMetric[] }>({
    queryKey: ["analytics", "projects"],
    queryFn: () => apiFetch("/api/analytics/projects"),
  });
  const teamQuery = useQuery<{ items: TeamMetric[] }>({
    queryKey: ["analytics", "teams"],
    queryFn: () => apiFetch("/api/analytics/teams"),
  });

  const projects = projQuery.data?.items ?? [];
  const teams = teamQuery.data?.items ?? [];
  const totalItems = projects.reduce((s, p) => s + p.total_items, 0);
  const totalUnresolved = projects.reduce((s, p) => s + p.unresolved_count, 0);
  const totalResolved = projects.reduce((s, p) => s + p.resolved_count, 0);
  const totalActivities = teams.reduce((s, t) => s + t.total_activities, 0);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Intelligence"
        title="Analytics"
        subtitle="SQL-joined project backlog and cross-provider team delivery velocity."
      />

      <StateBox loading={projQuery.isLoading || teamQuery.isLoading} error={(projQuery.error || teamQuery.error) as Error | null}>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {[
            { label: "Tracked Items", val: totalItems, cls: "text-indigoquiet" },
            { label: "Unresolved", val: totalUnresolved, cls: "text-amberwarm" },
            { label: "Resolved", val: totalResolved, cls: "text-sage-deep" },
            { label: "Team Events", val: totalActivities, cls: "text-terracotta-deep" },
          ].map((k, idx) => (
            <div key={k.label} className={`warm-card p-4 animate-fade-up stagger-${idx + 1} hover:-translate-y-0.5 transition-all`}>
              <div className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-muted">{k.label}</div>
              <div className={`mt-2 text-3xl font-semibold ${k.cls}`}>
                <CountUp value={k.val} />
              </div>
            </div>
          ))}
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="warm-card p-6 animate-fade-up stagger-2">
            <h2 className="text-sm font-semibold text-ink mb-4">Project Backlog Status</h2>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={projects}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E3DACB" vertical={false} />
                  <XAxis dataKey="project_name" stroke="#8A8072" fontSize={11} tickLine={false} axisLine={false} />
                  <YAxis stroke="#8A8072" fontSize={11} tickLine={false} axisLine={false} />
                  <Tooltip contentStyle={{ background: "#FFFCF7", border: "1px solid #E3DACB", borderRadius: 12 }} />
                  <Legend />
                  <Bar dataKey="unresolved_count" name="Unresolved" fill="#C98A2E" radius={[6, 6, 0, 0]} />
                  <Bar dataKey="resolved_count" name="Resolved" fill="#4D7C6B" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="warm-card p-6 animate-fade-up stagger-3">
            <h2 className="text-sm font-semibold text-ink mb-4">Team Activity Breakdown</h2>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={teams}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E3DACB" vertical={false} />
                  <XAxis dataKey="team_name" stroke="#8A8072" fontSize={11} tickLine={false} axisLine={false} />
                  <YAxis stroke="#8A8072" fontSize={11} tickLine={false} axisLine={false} />
                  <Tooltip contentStyle={{ background: "#FFFCF7", border: "1px solid #E3DACB", borderRadius: 12 }} />
                  <Legend />
                  <Bar dataKey="commits" name="Commits" fill="#596094" radius={[6, 6, 0, 0]} />
                  <Bar dataKey="pull_requests" name="PRs" fill="#C26A4A" radius={[6, 6, 0, 0]} />
                  <Bar dataKey="discussion_refs" name="Slack Refs" fill="#4D7C6B" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </div>

        {projects.length > 0 && (
          <div className="warm-card p-6 animate-fade-up stagger-4 space-y-3">
            <h2 className="text-sm font-semibold text-ink">Resolution Progress by Project</h2>
            <div className="space-y-3">
              {projects.map((p) => {
                const pct = p.total_items > 0 ? Math.round((p.resolved_count / p.total_items) * 100) : 0;
                return (
                  <div key={p.project_id} className="space-y-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-ink">
                        {p.project_name} <span className="text-ink-muted font-mono">· {p.team_name}</span>
                      </span>
                      <span className="font-mono text-ink-soft">
                        {p.resolved_count}/{p.total_items} resolved ({pct}%)
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-surface-elevated overflow-hidden">
                      <div className="h-full rounded-full bg-sage animate-bar-grow" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </StateBox>
    </div>
  );
};
