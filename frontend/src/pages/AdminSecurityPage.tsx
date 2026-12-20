import React from "react";
import { useQuery } from "@tanstack/react-query";
import { Building2, ShieldCheck } from "lucide-react";
import { apiFetch } from "../api/client";
import { CountUp } from "../components/motion";
import { PageHeader, StateBox, StatusBadge } from "../components/ui";

export const AdminSecurityPage: React.FC = () => {
  const orgsQuery = useQuery<{ items: Array<{ id: string; name: string; slug: string; status: string }> }>({
    queryKey: ["organisations"],
    queryFn: () => apiFetch("/api/organisations"),
  });
  const secQuery = useQuery<{
    items: Array<{
      id: string;
      commit_sha: string;
      run_source: string;
      completed_at: string;
      total_tests: number;
      passed: number;
      failed: number;
    }>;
  }>({
    queryKey: ["security", "runs"],
    queryFn: () => apiFetch("/api/security/runs"),
  });

  const orgs = orgsQuery.data?.items ?? [];
  const runs = secQuery.data?.items ?? [];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Security & Tenants"
        title="Admin & Security Centre"
        subtitle="Authorised organisations and verifiable CI security test runs (zero fabricated results)."
      />

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div className="warm-card p-5 animate-fade-up stagger-1 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-muted">
              Authorised Organisations
            </div>
            <div className="mt-2 text-3xl font-semibold text-terracotta-deep">
              <CountUp value={orgs.length} />
            </div>
          </div>
          <div className="h-11 w-11 rounded-xl bg-terracotta-soft text-terracotta-deep flex items-center justify-center">
            <Building2 className="h-5 w-5" />
          </div>
        </div>
        <div className="warm-card p-5 animate-fade-up stagger-2 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-muted">
              Verified CI Security Runs
            </div>
            <div className="mt-2 text-3xl font-semibold text-sage-deep">
              <CountUp value={runs.length} />
            </div>
          </div>
          <div className="h-11 w-11 rounded-xl bg-sage-soft text-sage-deep flex items-center justify-center">
            <ShieldCheck className="h-5 w-5" />
          </div>
        </div>
      </div>

      <StateBox loading={orgsQuery.isLoading} error={orgsQuery.error as Error | null}>
        <div className="warm-card p-6 space-y-3 animate-fade-up stagger-2">
          <h2 className="text-sm font-semibold text-ink">Organisations</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {orgs.map((o) => (
              <div key={o.id} className="rounded-xl border border-border bg-surface-elevated/60 p-3.5 flex items-center justify-between hover:border-border-strong transition-colors">
                <div>
                  <div className="text-sm text-ink font-semibold">{o.name}</div>
                  <div className="text-[11px] font-mono text-ink-muted">{o.slug}</div>
                </div>
                <StatusBadge status={o.status} />
              </div>
            ))}
          </div>
        </div>
      </StateBox>

      <StateBox
        loading={secQuery.isLoading}
        error={secQuery.error as Error | null}
        empty={runs.length === 0}
        emptyMessage="No CI security test runs uploaded yet. Run GitHub Actions or POST real pytest results to /api/security/runs/ingest."
      >
        <div className="warm-card p-6 space-y-3 animate-fade-up stagger-3">
          <h2 className="text-sm font-semibold text-ink">Security Verification Runs</h2>
          {runs.map((r) => (
            <div key={r.id} className="rounded-xl border border-border bg-surface-elevated/60 p-3.5 flex items-center justify-between text-xs">
              <div className="font-mono text-ink-soft">
                {r.commit_sha.slice(0, 8)} · {r.run_source} · {r.passed}/{r.total_tests} passed
              </div>
              <StatusBadge status={r.failed === 0 ? "HEALTHY" : "FAILED"} />
            </div>
          ))}
        </div>
      </StateBox>
    </div>
  );
};
