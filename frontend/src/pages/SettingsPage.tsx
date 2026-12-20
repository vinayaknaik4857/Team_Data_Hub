import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import { PageHeader, StateBox } from "../components/ui";

export const SettingsPage: React.FC = () => {
  const qc = useQueryClient();
  const [threshold, setThreshold] = useState<string>("");
  const { data, isLoading, error } = useQuery<{ settings: Record<string, number> }>({
    queryKey: ["settings"],
    queryFn: () => apiFetch("/api/settings"),
  });

  const saveMutation = useMutation({
    mutationFn: () =>
      apiFetch("/api/settings", {
        method: "PATCH",
        body: JSON.stringify({ quality_alert_threshold: Number(threshold) }),
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["settings"] }),
  });

  const settingsEntries = Object.entries(data?.settings ?? {});

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Configuration"
        title="Organisation Settings"
        subtitle="Sync defaults, raw retention policy, and Data Trust alerting thresholds."
      />
      <StateBox loading={isLoading} error={error as Error | null}>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {settingsEntries.map(([key, value], idx) => (
            <div
              key={key}
              className={`warm-card p-5 animate-fade-up stagger-${Math.min(idx + 1, 6)} hover:-translate-y-0.5 transition-all`}
            >
              <div className="text-[11px] font-medium uppercase tracking-[0.1em] text-ink-muted">
                {key.replace(/_/g, " ")}
              </div>
              <div className="mt-2 font-serif text-3xl text-ink">{String(value)}</div>
            </div>
          ))}
        </div>

        <div className="warm-card p-6 max-w-xl animate-fade-up stagger-3">
          <h2 className="text-sm font-semibold text-ink mb-3">Update Quality Alert Threshold</h2>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              saveMutation.mutate();
            }}
            className="flex gap-2.5 items-end"
          >
            <div className="flex-1">
              <label className="text-xs font-medium text-ink-soft block mb-1">
                Alert Threshold (1–99)
              </label>
              <input
                type="number"
                min={1}
                max={99}
                value={threshold}
                onChange={(e) => setThreshold(e.target.value)}
                placeholder={String(data?.settings?.quality_alert_threshold ?? 70)}
                className="warm-input w-full"
                required
              />
            </div>
            <button type="submit" disabled={saveMutation.isPending} className="warm-btn-primary py-2">
              Save Changes
            </button>
          </form>
        </div>
      </StateBox>
    </div>
  );
};
