import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Check, Copy } from "lucide-react";
import { apiFetch } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { PageHeader, StateBox, StatusBadge } from "../components/ui";

export const DataExplorerPage: React.FC = () => {
  const { user } = useAuth();
  const canViewRaw = user?.is_platform_admin || user?.active_role === "ADMIN" || user?.active_role === "MANAGER";
  const [tab, setTab] = useState<"tasks" | "processed" | "raw">("tasks");
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const { data, isLoading, error } = useQuery<{ items: Array<Record<string, unknown>> }>({
    queryKey: ["data", tab],
    queryFn: () => apiFetch(`/api/data/${tab}`),
  });

  const copyJson = async (id: string, payload: unknown) => {
    await navigator.clipboard.writeText(JSON.stringify(payload, null, 2));
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 1500);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Storage Layers"
        title="Data Explorer"
        subtitle="Inspect unified processed entities separately from immutable raw JSONB payloads."
        actions={
          <div className="flex gap-1 bg-surface border border-border rounded-xl p-1 text-xs shadow-sm">
            {(["tasks", "processed", ...(canViewRaw ? ["raw"] : [])] as Array<"tasks" | "processed" | "raw">).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTab(t)}
                className={`px-3 py-1.5 rounded-lg capitalize font-medium transition-all ${
                  tab === t ? "bg-terracotta text-white shadow-sm" : "text-ink-soft hover:text-ink"
                }`}
              >
                {t}
              </button>
            ))}
          </div>
        }
      />

      <StateBox loading={isLoading} error={error as Error | null} empty={(data?.items.length ?? 0) === 0}>
        <div className="space-y-3">
          {data?.items.map((item, idx) => {
            const id = String(item.id ?? idx);
            const jsonObj = tab === "raw" ? item.payload : item.normalised_data;
            return (
              <div
                key={id}
                className={`warm-card p-4 animate-fade-up stagger-${Math.min(idx + 1, 6)} hover:border-border-strong transition-colors`}
              >
                <div className="flex items-center justify-between gap-2 mb-2">
                  <div className="text-sm font-semibold text-ink">
                    {String(item.title ?? item.external_record_id ?? item.id)}
                  </div>
                  <div className="flex items-center gap-2">
                    {Boolean(item.provider) && (
                      <span className="text-[11px] font-mono text-ink-muted capitalize">
                        {String(item.provider)}
                      </span>
                    )}
                    {Boolean(item.status ?? item.validation_status) && (
                      <StatusBadge status={String(item.status ?? item.validation_status)} />
                    )}
                    {(tab === "raw" || tab === "processed") && (
                      <button
                        type="button"
                        onClick={() => void copyJson(id, jsonObj)}
                        className="inline-flex items-center gap-1 rounded-lg border border-border bg-surface-elevated px-2 py-1 text-[10px] font-mono text-ink-soft hover:text-ink"
                      >
                        {copiedId === id ? <Check className="h-3 w-3 text-sage" /> : <Copy className="h-3 w-3" />}
                        {copiedId === id ? "Copied" : "Copy"}
                      </button>
                    )}
                  </div>
                </div>
                {tab === "raw" || tab === "processed" ? (
                  <pre className="text-[11px] font-mono text-ink-soft bg-surface-elevated/80 border border-border rounded-xl p-3 overflow-x-auto max-h-48">
                    {JSON.stringify(jsonObj, null, 2)}
                  </pre>
                ) : (
                  <div className="text-xs text-ink-soft flex flex-wrap gap-4">
                    <span>Type: <strong className="text-ink">{String(item.task_type ?? "—")}</strong></span>
                    <span>Priority: <strong className="text-ink">{String(item.priority ?? "—")}</strong></span>
                    <span>Assignee: <strong className="text-ink">{String(item.external_assignee ?? "—")}</strong></span>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </StateBox>
    </div>
  );
};
