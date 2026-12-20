import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, GitBranch, Layers, ShieldCheck, Sparkles, Terminal } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { apiFetch } from "../api/client";
import { LivePulse } from "../components/motion";
import { OrbitalHub3D } from "../components/OrbitalHub3D";

interface AuthConfig {
  google_enabled: boolean;
  entra_enabled: boolean;
  dev_auth_enabled: boolean;
}

const DEV_ACCOUNTS = [
  { label: "Platform Admin", email: "platform.admin@nexus.local", full_name: "Priya Platform Admin" },
  { label: "Org A Admin", email: "alex@acme.local", full_name: "Alex Chen" },
  { label: "Org A Manager", email: "maya@acme.local", full_name: "Maya Patel" },
  { label: "Org A Member", email: "sam@acme.local", full_name: "Sam Rivera" },
  { label: "Org B Admin (Isolated)", email: "admin@nova.local", full_name: "Jordan Nova" },
];

export const LoginPage: React.FC = () => {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: authConfig } = useQuery<AuthConfig>({
    queryKey: ["auth", "config"],
    queryFn: () => apiFetch<AuthConfig>("/api/auth/config"),
    retry: false,
  });

  const devLoginMutation = useMutation({
    mutationFn: (account: { email: string; full_name: string }) =>
      apiFetch("/api/auth/dev-login", {
        method: "POST",
        body: JSON.stringify(account),
      }),
    onSuccess: async () => {
      setErrorMsg(null);
      await queryClient.invalidateQueries({ queryKey: ["auth", "me"] });
      navigate("/", { replace: true });
    },
    onError: (err: Error) => {
      setErrorMsg(err.message);
    },
  });

  return (
    <div className="min-h-screen flex items-center justify-center p-4 lg:p-8 relative overflow-hidden">
      {/* Subtle drifting ambient warmth */}
      <div className="pointer-events-none fixed -top-24 -left-24 h-96 w-96 rounded-full bg-terracotta/10 blur-3xl animate-aurora" />
      <div
        className="pointer-events-none fixed -bottom-28 -right-24 h-[28rem] w-[28rem] rounded-full bg-sage/10 blur-3xl animate-aurora"
        style={{ animationDelay: "-6s" }}
      />

      <div className="relative w-full max-w-5xl grid grid-cols-1 lg:grid-cols-12 rounded-3xl border border-border bg-surface/90 backdrop-blur-md shadow-float overflow-hidden animate-fade-up">
        {/* Editorial warm hero panel */}
        <div className="lg:col-span-6 p-8 lg:p-11 flex flex-col justify-between bg-gradient-to-br from-[#F3E9DC] via-[#F8F1E7] to-[#E9F0EC] border-b lg:border-b-0 lg:border-r border-border">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="h-10 w-10 rounded-xl bg-gradient-to-br from-terracotta to-amberwarm flex items-center justify-center shadow-sm">
                <Layers className="h-5 w-5 text-white" />
              </div>
              <div>
                <span className="font-serif text-2xl tracking-tight text-ink">Nexus</span>
                <p className="text-[10px] uppercase tracking-[0.18em] text-ink-muted">
                  Unified Team Intelligence
                </p>
              </div>
            </div>
            <div className="inline-flex items-center gap-1.5 rounded-full bg-surface/80 border border-border px-2.5 py-1 text-[10px] font-mono text-sage-deep">
              <LivePulse />
              LIVE
            </div>
          </div>

          <div className="my-8 space-y-5">
            <div className="inline-flex items-center gap-1.5 rounded-full bg-surface/80 border border-border px-3 py-1 text-[11px] font-medium text-terracotta-deep animate-fade-up stagger-1">
              <Sparkles className="h-3 w-3" />
              GitHub · Jira · Slack unified cleanly
            </div>
            <h1 className="font-serif text-4xl lg:text-5xl text-ink leading-[1.06] tracking-tight animate-fade-up stagger-2">
              Calm clarity for <span className="italic text-terracotta">every team</span> signal.
            </h1>
            <p className="text-sm text-ink-soft leading-relaxed max-w-md animate-fade-up stagger-3">
              Connect code, issues, and team conversations with immutable lineage, Data Trust
              scoring, and zero-trust AI intelligence.
            </p>

            {/* 3D Orbital Intelligence Hub preview */}
            <div className="rounded-2xl bg-surface/75 border border-border p-4 shadow-soft backdrop-blur-sm">
              <OrbitalHub3D compact />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 animate-fade-up stagger-4">
            <div className="rounded-2xl bg-surface/80 border border-border/90 p-3.5">
              <ShieldCheck className="h-4 w-4 text-sage mb-1.5" />
              <div className="text-xs font-semibold text-ink">PostgreSQL RLS</div>
              <div className="text-[11px] text-ink-muted">Strict tenant isolation</div>
            </div>
            <div className="rounded-2xl bg-surface/80 border border-border/90 p-3.5">
              <GitBranch className="h-4 w-4 text-terracotta mb-1.5" />
              <div className="text-xs font-semibold text-ink">ContextGraph</div>
              <div className="text-[11px] text-ink-muted">Evidence-backed links</div>
            </div>
          </div>
        </div>

        {/* Sign-in action panel */}
        <div className="lg:col-span-6 p-8 lg:p-11 flex flex-col justify-center bg-surface">
          <div className="mb-7 animate-fade-up stagger-1">
            <h2 className="font-serif text-3xl text-ink tracking-tight">Welcome back</h2>
            <p className="text-sm text-ink-soft mt-1">Sign in to access your authorised workspace.</p>
          </div>

          {errorMsg && (
            <div className="mb-4 rounded-xl border border-clay/30 bg-clay-soft px-3.5 py-2.5 text-xs text-clay">
              {errorMsg}
            </div>
          )}

          <div className="space-y-2.5 animate-fade-up stagger-2">
            <a href="/api/auth/login/google" className="warm-btn-primary w-full">
              Continue with Google
              <ArrowUpRight className="h-4 w-4 opacity-80" />
            </a>
            <a href="/api/auth/login/entra" className="warm-btn-secondary w-full py-2.5">
              Continue with Microsoft Entra ID
            </a>
          </div>

          {authConfig?.dev_auth_enabled ? (
            <div className="mt-7 pt-6 border-t border-border space-y-2.5 animate-fade-up stagger-3">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-amberwarm">
                <Terminal className="h-3.5 w-3.5" />
                <span>Local Dev Quick Sign-In</span>
              </div>
              <div className="grid grid-cols-1 gap-1.5">
                {DEV_ACCOUNTS.map((acct) => (
                  <button
                    key={acct.email}
                    type="button"
                    disabled={devLoginMutation.isPending}
                    onClick={() => devLoginMutation.mutate(acct)}
                    className="w-full flex items-center justify-between rounded-xl border border-border bg-surface-elevated/60 hover:bg-terracotta-soft/60 hover:border-terracotta/30 hover:translate-x-1 px-3.5 py-2 text-xs text-ink transition-all duration-150"
                  >
                    <span className="font-medium">{acct.label}</span>
                    <span className="font-mono text-[11px] text-ink-muted">{acct.email}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            authConfig &&
            !authConfig.google_enabled &&
            !authConfig.entra_enabled && (
              <div className="mt-6 rounded-xl border border-amberwarm/30 bg-amberwarm-soft p-3.5 text-xs text-[#8C5B12] leading-relaxed">
                No OAuth provider credentials configured yet. Set{" "}
                <code className="font-mono font-medium">ENABLE_DEV_AUTH=true</code> in{" "}
                <code className="font-mono font-medium">.env</code> and restart Uvicorn for local
                testing.
              </div>
            )
          )}
        </div>
      </div>
    </div>
  );
};
