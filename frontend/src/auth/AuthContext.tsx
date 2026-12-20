import React, { createContext, useContext } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, apiFetch } from "../api/client";

export interface MembershipSummary {
  organisation_id: string;
  organisation_name: string;
  organisation_slug: string;
  role: "ADMIN" | "MANAGER" | "MEMBER";
  status: string;
}

export interface TeamSummary {
  team_id: string;
  team_name: string;
  team_slug: string;
  team_role: string;
}

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  avatar_url?: string | null;
  auth_provider: string;
  is_platform_admin: boolean;
  active_organisation_id: string | null;
  active_role: "ADMIN" | "MANAGER" | "MEMBER" | null;
  memberships: MembershipSummary[];
  teams: TeamSummary[];
  last_login_at?: string | null;
}

interface AuthContextValue {
  user: AuthUser | null;
  isLoading: boolean;
  error: Error | null;
  logout: () => Promise<void>;
  switchOrganisation: (organisationId: string) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const queryClient = useQueryClient();

  const { data, isLoading, error } = useQuery<AuthUser | null, Error>({
    queryKey: ["auth", "me"],
    queryFn: async () => {
      try {
        return await apiFetch<AuthUser>("/api/auth/me");
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          return null;
        }
        throw err;
      }
    },
    retry: false,
    staleTime: 60_000,
  });

  const logoutMutation = useMutation({
    mutationFn: () => apiFetch("/api/auth/logout", { method: "POST" }),
    onSuccess: () => {
      queryClient.setQueryData(["auth", "me"], null);
      queryClient.clear();
    },
  });

  const switchOrgMutation = useMutation({
    mutationFn: (organisationId: string) =>
      apiFetch<AuthUser>("/api/auth/switch-org", {
        method: "POST",
        body: JSON.stringify({ organisation_id: organisationId }),
      }),
    onSuccess: (updated) => {
      queryClient.setQueryData(["auth", "me"], updated);
      queryClient.invalidateQueries({
        predicate: (q) => q.queryKey[0] !== "auth",
      });
    },
  });

  return (
    <AuthContext.Provider
      value={{
        user: data ?? null,
        isLoading,
        error: error ?? null,
        logout: async () => {
          await logoutMutation.mutateAsync();
        },
        switchOrganisation: async (orgId: string) => {
          await switchOrgMutation.mutateAsync(orgId);
        },
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside <AuthProvider>");
  }
  return ctx;
}
