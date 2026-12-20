import React, { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { PageHeader, StateBox } from "../components/ui";

interface TeamItem {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  member_count: number;
}

export const TeamsPage: React.FC = () => {
  const { user } = useAuth();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const isAdmin = user?.is_platform_admin || user?.active_role === "ADMIN";

  const { data, isLoading, error } = useQuery<{ items: TeamItem[] }>({
    queryKey: ["teams"],
    queryFn: () => apiFetch("/api/teams"),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      apiFetch("/api/teams", {
        method: "POST",
        body: JSON.stringify({ name, slug }),
      }),
    onSuccess: () => {
      setName("");
      setSlug("");
      void qc.invalidateQueries({ queryKey: ["teams"] });
    },
  });

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Organisation"
        title="Team Management"
        subtitle="Multi-team structure inside your active organisation."
      />

      {isAdmin && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMutation.mutate();
          }}
          className="warm-card p-4 flex flex-wrap gap-3 items-end animate-fade-up"
        >
          <div>
            <label className="text-[11px] font-medium text-ink-muted block mb-1">Team Name</label>
            <input
              value={name}
              onChange={(e) => {
                setName(e.target.value);
                setSlug(e.target.value.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, ""));
              }}
              placeholder="Platform Engineering"
              className="warm-input"
              required
            />
          </div>
          <div>
            <label className="text-[11px] font-medium text-ink-muted block mb-1">Slug</label>
            <input
              value={slug}
              onChange={(e) => setSlug(e.target.value)}
              placeholder="platform-engineering"
              className="warm-input font-mono"
              required
            />
          </div>
          <button type="submit" disabled={createMutation.isPending} className="warm-btn-primary py-2">
            Create Team
          </button>
        </form>
      )}

      <StateBox loading={isLoading} error={error as Error | null} empty={(data?.items.length ?? 0) === 0}>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {data?.items.map((t, idx) => (
            <div
              key={t.id}
              className={`warm-card p-5 animate-fade-up stagger-${Math.min(idx + 1, 6)} hover:-translate-y-0.5 hover:shadow-float transition-all`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="h-9 w-9 rounded-xl bg-terracotta-soft text-terracotta-deep font-serif text-lg flex items-center justify-center">
                  {t.name.slice(0, 1).toUpperCase()}
                </div>
                <span className="text-[11px] font-mono px-2.5 py-0.5 rounded-full bg-sage-soft text-sage-deep border border-sage/20">
                  {t.member_count} members
                </span>
              </div>
              <div className="font-semibold text-ink text-sm mt-3">{t.name}</div>
              <div className="text-[11px] font-mono text-ink-muted mt-0.5">{t.slug}</div>
              {t.description && <p className="text-xs text-ink-soft mt-2.5">{t.description}</p>}
            </div>
          ))}
        </div>
      </StateBox>
    </div>
  );
};
