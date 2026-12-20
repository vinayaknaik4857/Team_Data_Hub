import React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { PageHeader, StateBox, StatusBadge } from "../components/ui";

interface UserItem {
  id: string;
  email: string;
  full_name: string;
  role: string;
  status: string;
  teams: string[];
}

const AVATAR_TONES = [
  "bg-terracotta-soft text-terracotta-deep",
  "bg-sage-soft text-sage-deep",
  "bg-indigoquiet-soft text-indigoquiet",
  "bg-amberwarm-soft text-[#8C5B12]",
];

export const UsersPage: React.FC = () => {
  const { user } = useAuth();
  const qc = useQueryClient();
  const isAdmin = user?.is_platform_admin || user?.active_role === "ADMIN";

  const { data, isLoading, error } = useQuery<{ items: UserItem[] }>({
    queryKey: ["users"],
    queryFn: () => apiFetch("/api/users"),
  });

  const roleMutation = useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: string }) =>
      apiFetch(`/api/users/${userId}/role`, {
        method: "PATCH",
        body: JSON.stringify({ role }),
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["users"] }),
  });

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Access Control"
        title="Members & Roles"
        subtitle="Backend-enforced RBAC roles (ADMIN, MANAGER, MEMBER) and multi-team assignments."
      />

      <StateBox loading={isLoading} error={error as Error | null} empty={(data?.items.length ?? 0) === 0}>
        <div className="warm-table-wrap animate-fade-up">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border bg-surface-elevated/60 text-ink-muted uppercase tracking-wider">
              <tr>
                <th className="px-4 py-3 font-medium">Member</th>
                <th className="px-4 py-3 font-medium">Teams</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Role</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data?.items.map((u, idx) => {
                const initials = u.full_name
                  .split(" ")
                  .map((p) => p[0])
                  .join("")
                  .slice(0, 2)
                  .toUpperCase();
                return (
                  <tr key={u.id} className="hover:bg-surface-elevated/45 transition-colors">
                    <td className="px-4 py-3 flex items-center gap-3">
                      <div className={`h-8 w-8 rounded-full flex items-center justify-center text-[11px] font-semibold shrink-0 ${AVATAR_TONES[idx % AVATAR_TONES.length]}`}>
                        {initials}
                      </div>
                      <div>
                        <div className="font-semibold text-ink">{u.full_name}</div>
                        <div className="text-ink-muted">{u.email}</div>
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {u.teams.length > 0 ? (
                          u.teams.map((t) => (
                            <span key={t} className="rounded-full bg-surface-elevated border border-border px-2 py-0.5 text-[11px] text-ink-soft">
                              {t}
                            </span>
                          ))
                        ) : (
                          <span className="text-ink-muted">—</span>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3"><StatusBadge status={u.status} /></td>
                    <td className="px-4 py-3">
                      {isAdmin ? (
                        <select
                          value={u.role}
                          onChange={(e) => roleMutation.mutate({ userId: u.id, role: e.target.value })}
                          className="rounded-lg bg-surface border border-border px-2.5 py-1 text-xs font-mono text-ink focus:outline-none focus:ring-2 focus:ring-terracotta/25"
                        >
                          <option value="ADMIN">ADMIN</option>
                          <option value="MANAGER">MANAGER</option>
                          <option value="MEMBER">MEMBER</option>
                        </select>
                      ) : (
                        <span className="font-mono text-ink-soft">{u.role}</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </StateBox>
    </div>
  );
};
