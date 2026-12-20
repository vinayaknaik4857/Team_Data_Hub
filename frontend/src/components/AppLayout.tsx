import React from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  Activity,
  BarChart3,
  Bot,
  Building2,
  Database,
  FileSearch,
  GitBranch,
  LayoutDashboard,
  Layers,
  LogOut,
  Plug,
  Settings,
  Shield,
  ShieldCheck,
  Users,
  UsersRound,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";

interface NavItem {
  to: string;
  label: string;
  icon: React.FC<{ className?: string }>;
  group: "Workspace" | "Intelligence" | "Operations";
  roles?: Array<"ADMIN" | "MANAGER" | "MEMBER">;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Overview", icon: LayoutDashboard, group: "Workspace" },
  { to: "/teams", label: "Teams", icon: UsersRound, group: "Workspace" },
  { to: "/users", label: "Members", icon: Users, group: "Workspace", roles: ["ADMIN", "MANAGER"] },
  { to: "/integrations", label: "Integrations", icon: Plug, group: "Workspace", roles: ["ADMIN", "MANAGER"] },
  { to: "/data", label: "Data Explorer", icon: Database, group: "Intelligence" },
  { to: "/graph", label: "ContextGraph", icon: GitBranch, group: "Intelligence" },
  { to: "/ai", label: "AI Centre", icon: Bot, group: "Intelligence" },
  { to: "/analytics", label: "Analytics", icon: BarChart3, group: "Intelligence" },
  { to: "/pipelines", label: "Pipeline Monitor", icon: Activity, group: "Operations", roles: ["ADMIN", "MANAGER"] },
  { to: "/quality", label: "Data Trust", icon: ShieldCheck, group: "Operations" },
  { to: "/audit", label: "Audit Logs", icon: FileSearch, group: "Operations", roles: ["ADMIN"] },
  { to: "/settings", label: "Settings", icon: Settings, group: "Operations", roles: ["ADMIN"] },
  { to: "/admin", label: "Admin & Security", icon: Shield, group: "Operations", roles: ["ADMIN"] },
];

const GROUPS: Array<NavItem["group"]> = ["Workspace", "Intelligence", "Operations"];

export const AppLayout: React.FC = () => {
  const { user, logout, switchOrganisation } = useAuth();
  const visibleNav = NAV_ITEMS.filter(
    (item) =>
      !item.roles ||
      user?.is_platform_admin ||
      (user?.active_role && item.roles.includes(user.active_role))
  );

  const initials = (user?.full_name ?? "NX")
    .split(" ")
    .map((p) => p[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  return (
    <div className="min-h-screen flex p-3 gap-3">
      {/* Soft floating navigation rail */}
      <aside className="w-64 shrink-0 rounded-2xl border border-border bg-surface/90 backdrop-blur-md shadow-soft flex flex-col sticky top-3 h-[calc(100vh-1.5rem)]">
        {/* Brand */}
        <div className="px-4 pt-5 pb-4 flex items-center gap-3">
          <div className="h-9 w-9 rounded-xl bg-gradient-to-br from-terracotta to-amberwarm flex items-center justify-center shadow-sm">
            <Layers className="h-4.5 w-4.5 text-white" />
          </div>
          <div>
            <div className="font-serif text-xl leading-none tracking-tight text-ink">Nexus</div>
            <div className="text-[10px] uppercase tracking-[0.16em] text-ink-muted mt-0.5">
              Intelligence Hub
            </div>
          </div>
        </div>

        {/* Organisation Switcher */}
        {user && user.memberships.length > 0 && (
          <div className="px-3 pb-3">
            <div className="rounded-xl bg-surface-elevated/80 border border-border p-2">
              <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-[0.12em] text-ink-muted mb-1 px-1">
                <Building2 className="h-3 w-3 text-terracotta" />
                <span>Organisation</span>
              </div>
              <select
                value={user.active_organisation_id ?? ""}
                onChange={(e) => void switchOrganisation(e.target.value)}
                className="w-full rounded-lg bg-surface border border-border text-xs font-medium px-2 py-1.5 text-ink focus:outline-none focus:ring-2 focus:ring-terracotta/25"
              >
                {user.memberships.map((m) => (
                  <option key={m.organisation_id} value={m.organisation_id}>
                    {m.organisation_name}
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}

        {/* Grouped nav */}
        <nav className="flex-1 overflow-y-auto px-3 py-1 space-y-4">
          {GROUPS.map((group) => {
            const items = visibleNav.filter((i) => i.group === group);
            if (items.length === 0) return null;
            return (
              <div key={group} className="space-y-0.5">
                <div className="px-2.5 pb-1 text-[10px] font-semibold uppercase tracking-[0.15em] text-ink-muted">
                  {group}
                </div>
                {items.map((item) => {
                  const Icon = item.icon;
                  return (
                    <NavLink
                      key={item.to}
                      to={item.to}
                      end={item.to === "/"}
                      className={({ isActive }) =>
                        `flex items-center gap-2.5 px-2.5 py-2 rounded-xl text-[13px] font-medium transition-all duration-150 ${
                          isActive
                            ? "bg-terracotta-soft text-terracotta-deep shadow-[inset_0_0_0_1px_rgba(194,106,74,0.22)]"
                            : "text-ink-soft hover:text-ink hover:bg-surface-elevated/80"
                        }`
                      }
                    >
                      <Icon className="h-4 w-4 shrink-0" />
                      <span>{item.label}</span>
                    </NavLink>
                  );
                })}
              </div>
            );
          })}
        </nav>

        {/* User profile footer */}
        <div className="p-3 border-t border-border/80">
          <div className="flex items-center gap-2.5 mb-2.5 px-1">
            <div className="h-8 w-8 rounded-full bg-sage-soft border border-sage/25 text-sage-deep text-xs font-semibold flex items-center justify-center shrink-0">
              {initials}
            </div>
            <div className="min-w-0 flex-1">
              <div className="text-xs font-semibold text-ink truncate">{user?.full_name}</div>
              <div className="text-[11px] text-ink-muted truncate">{user?.email}</div>
            </div>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="px-2 py-0.5 rounded-md bg-surface-elevated border border-border text-[10px] font-mono font-medium text-ink-soft">
              {user?.is_platform_admin ? "PLATFORM ADMIN" : (user?.active_role ?? "MEMBER")}
            </span>
            <button
              type="button"
              onClick={() => void logout()}
              className="inline-flex items-center gap-1.5 text-xs text-ink-soft hover:text-clay transition-colors px-2 py-1 rounded-lg hover:bg-clay-soft/60"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </div>
        </div>
      </aside>

      {/* Main content canvas */}
      <main className="flex-1 min-w-0 px-4 lg:px-7 py-5">
        <div className="max-w-7xl mx-auto">
          <Outlet />
        </div>
      </main>
    </div>
  );
};
