import React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RotateCcw } from "lucide-react";
import { apiFetch } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { CountUp } from "../components/motion";
import { PageHeader, StateBox, StatusBadge } from "../components/ui";

interface JobItem {
  id: string;
  provider: string;
  connection_name: string;
  trigger_type: string;
  status: string;
  records_fetched: number;
  records_inserted: number;
  records_failed: number;
  retry_count: number;
  error_summary: string | null;
  created_at: string;
}

export const PipelineMonitorPage: React.FC = () => {
  const { user } = useAuth();
  const qc = useQueryClient();
  const isAdmin = user?.is_platform_admin || user?.active_role === "ADMIN";

  const { data, isLoading, error } = useQuery<{ items: JobItem[] }>({
    queryKey: ["sync", "jobs"],
    queryFn: () => apiFetch("/api/sync/jobs"),
  });

  const replayMutation = useMutation({
    mutationFn: (jobId: string) => apiFetch(`/api/sync/jobs/${jobId}/replay`, { method: "POST" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["sync", "jobs"] }),
  });

  const jobs = data?.items ?? [];
  const succeeded = jobs.filter((j) => j.status === "SUCCEEDED").length;
  const attention = jobs.filter((j) => j.status === "FAILED" || j.status === "PARTIAL").length;
  const totalRetries = jobs.reduce((s, j) => s + j.retry_count, 0);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Operations"
        title="Pipeline Monitor"
        subtitle="Live sync execution history, retry counts, errors, and one-click failed-job replay."
      />

      <StateBox loading={isLoading} error={error as Error | null} empty={jobs.length === 0}>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          {[
            { label: "Total Jobs", val: jobs.length, cls: "text-ink" },
            { label: "Succeeded", val: succeeded, cls: "text-sage-deep" },
            { label: "Partial / Failed", val: attention, cls: "text-amberwarm" },
            { label: "Total Retries", val: totalRetries, cls: "text-terracotta-deep" },
          ].map((k, idx) => (
            <div key={k.label} className={`warm-card p-4 animate-fade-up stagger-${idx + 1}`}>
              <div className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-muted">{k.label}</div>
              <div className={`mt-2 text-3xl font-semibold ${k.cls}`}>
                <CountUp value={k.val} />
              </div>
            </div>
          ))}
        </div>

        <div className="warm-table-wrap animate-fade-up stagger-3">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border bg-surface-elevated/60 text-ink-muted uppercase tracking-wider">
              <tr>
                <th className="px-4 py-3 font-medium">Provider</th>
                <th className="px-4 py-3 font-medium">Trigger</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Records</th>
                <th className="px-4 py-3 font-medium">Retries</th>
                <th className="px-4 py-3 font-medium">Error / Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {jobs.map((j) => (
                <tr key={j.id} className="hover:bg-surface-elevated/45 transition-colors">
                  <td className="px-4 py-3 capitalize font-medium text-ink">
                    {j.provider} · {j.connection_name}
                  </td>
                  <td className="px-4 py-3 font-mono text-ink-muted">{j.trigger_type}</td>
                  <td className="px-4 py-3"><StatusBadge status={j.status} /></td>
                  <td className="px-4 py-3 text-ink-soft font-mono">
                    {j.records_fetched} fetched / {j.records_inserted} new / {j.records_failed} err
                  </td>
                  <td className="px-4 py-3 font-mono text-ink-muted">{j.retry_count}</td>
                  <td className="px-4 py-3 flex items-center gap-2">
                    <span className="text-clay truncate max-w-[200px]">{j.error_summary ?? "—"}</span>
                    {isAdmin && (j.status === "FAILED" || j.status === "PARTIAL") && (
                      <button
                        type="button"
                        onClick={() => replayMutation.mutate(j.id)}
                        className="inline-flex items-center gap-1 rounded-lg border border-terracotta/40 bg-terracotta-soft text-terracotta-deep font-medium px-2.5 py-0.5 text-[11px] hover:bg-terracotta hover:text-white transition"
                      >
                        <RotateCcw className="h-3 w-3" />
                        Replay
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </StateBox>
    </div>
  );
};
