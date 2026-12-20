import React from "react";
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import { TrustRing } from "../components/motion";
import { Tilt3DCard } from "../components/Tilt3DCard";
import { PageHeader, StateBox, StatusBadge } from "../components/ui";

interface QualityOverview {
  formula: string;
  overall_trust_score: number | null;
  providers: Array<{
    provider_connection_id: string;
    provider: string;
    display_name: string;
    status: string;
    metric: {
      trust_score: number;
      freshness_score: number;
      completeness_score: number;
      validity_score: number;
      uniqueness_score: number;
      issues: { status: string; explanations: string[] };
    } | null;
  }>;
}

const METER_COLORS = [
  "bg-terracotta",
  "bg-indigoquiet",
  "bg-sage",
  "bg-amberwarm",
];

export const DataQualityPage: React.FC = () => {
  const { data, isLoading, error } = useQuery<QualityOverview>({
    queryKey: ["quality", "overview"],
    queryFn: () => apiFetch("/api/quality/overview"),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Observability"
        title="Data Trust & Lineage"
        subtitle={data?.formula ?? "Trust Score = 0.30F + 0.25C + 0.25V + 0.20U"}
      />

      <StateBox loading={isLoading} error={error as Error | null}>
        {data && (
          <>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <Tilt3DCard className="rounded-2xl">
                <div className="warm-card p-5 h-full flex flex-col items-center justify-center animate-fade-up stagger-1">
                  <TrustRing score={data.overall_trust_score} size={126} label="Overall" />
                  <div className="text-xs font-medium text-ink-soft mt-2">Organisation Average</div>
                </div>
              </Tilt3DCard>
              {data.providers.map((p, idx) => (
                <Tilt3DCard key={p.provider_connection_id} className="rounded-2xl">
                  <div
                    className={`warm-card p-5 h-full flex flex-col items-center justify-center animate-fade-up stagger-${Math.min(idx + 2, 6)}`}
                  >
                    <TrustRing
                      score={p.metric ? p.metric.trust_score : null}
                      size={116}
                      label={p.provider.toUpperCase()}
                    />
                    <div className="text-xs font-medium text-ink-soft mt-2">{p.display_name}</div>
                  </div>
                </Tilt3DCard>
              ))}
            </div>

            <div className="space-y-3">
              {data.providers.map((p, idx) => (
                <div
                  key={p.provider_connection_id}
                  className={`warm-card p-5 space-y-4 animate-fade-up stagger-${Math.min(idx + 2, 6)}`}
                >
                  <div className="flex items-center justify-between">
                    <div className="font-semibold text-ink capitalize">
                      {p.provider} — {p.display_name}
                    </div>
                    <StatusBadge status={p.metric?.issues?.status ?? p.status} />
                  </div>
                  {p.metric && (
                    <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
                      {[
                        ["Freshness (30%)", p.metric.freshness_score],
                        ["Completeness (25%)", p.metric.completeness_score],
                        ["Validity (25%)", p.metric.validity_score],
                        ["Uniqueness (20%)", p.metric.uniqueness_score],
                      ].map(([label, score], mIdx) => (
                        <div key={String(label)} className="space-y-1.5">
                          <div className="flex items-center justify-between font-mono text-[11px]">
                            <span className="text-ink-muted">{label}</span>
                            <span className="font-semibold text-ink">{score}</span>
                          </div>
                          <div className="h-2 rounded-full bg-surface-elevated overflow-hidden">
                            <div
                              className={`h-full rounded-full animate-bar-grow ${METER_COLORS[mIdx]}`}
                              style={{ width: `${Math.max(0, Math.min(100, Number(score)))}%` }}
                            />
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                  {(p.metric?.issues?.explanations?.length ?? 0) > 0 && (
                    <ul className="text-xs text-[#8C5B12] bg-amberwarm-soft border border-amberwarm/25 rounded-xl px-4 py-2.5 list-disc list-inside space-y-0.5">
                      {p.metric!.issues.explanations.map((ex, i) => (
                        <li key={i}>{ex}</li>
                      ))}
                    </ul>
                  )}
                </div>
              ))}
            </div>
          </>
        )}
      </StateBox>
    </div>
  );
};
