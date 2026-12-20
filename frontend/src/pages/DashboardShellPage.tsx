import React from "react";
import { useAuth } from "../auth/AuthContext";
import { LogOut, Layers } from "lucide-react";

export const DashboardShellPage: React.FC = () => {
  const { user, logout } = useAuth();

  return (
    <div className="min-h-screen bg-canvas text-slate-100">
      <header className="border-b border-border bg-surface px-6 py-4 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="h-8 w-8 rounded-lg bg-gradient-to-br from-accent-blue to-accent-violet flex items-center justify-center">
            <Layers className="h-4 w-4 text-white" />
          </div>
          <span className="font-semibold tracking-tight">NEXUS</span>
          {user?.active_role && (
            <span className="text-xs font-mono uppercase px-2 py-0.5 rounded bg-surface-elevated border border-border text-accent-blue">
              {user.active_role}
            </span>
          )}
        </div>
        <div className="flex items-center gap-4">
          <span className="text-sm text-slate-300">{user?.email}</span>
          <button
            type="button"
            onClick={() => void logout()}
            className="inline-flex items-center gap-1.5 text-xs text-slate-300 hover:text-white border border-border rounded-lg px-3 py-1.5 bg-surface-elevated transition-colors"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign out
          </button>
        </div>
      </header>
      <main className="max-w-5xl mx-auto px-6 py-10">
        <div className="rounded-xl border border-border bg-surface p-6">
          <h1 className="text-lg font-semibold mb-2">Phase 1 Foundation Active</h1>
          <p className="text-sm text-slate-400">
            Authenticated as <span className="text-slate-200">{user?.full_name}</span>. Multi-tenant
            organisation management, provider connectors, automated ingestion, dashboards,
            ContextGraph, Data Trust monitoring, and AI Intelligence Centre will be wired in Phases
            2–8 using live database endpoints only.
          </p>
        </div>
      </main>
    </div>
  );
};
