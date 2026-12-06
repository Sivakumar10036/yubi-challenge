import React, { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  ClipboardCheck,
  FileBarChart2,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";

interface NavItem {
  to: string;
  label: string;
  title: string;
  icon: React.ComponentType<{ className?: string }>;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Executive Dashboard", title: "Executive Dashboard", icon: LayoutDashboard },
  { to: "/conversations", label: "Conversations", title: "Conversation Explorer", icon: MessageSquareText },
  { to: "/findings", label: "Findings", title: "Finding Explorer", icon: AlertTriangle },
  { to: "/policies", label: "Policy Management", title: "Policy Management", icon: ShieldCheck },
  { to: "/reviews", label: "Human Review Queue", title: "Human Review Queue", icon: ClipboardCheck },
  { to: "/performance", label: "Performance & Jobs", title: "Performance Monitoring", icon: Activity },
  { to: "/reports", label: "Audit Reports", title: "Audit Reports", icon: FileBarChart2 },
];

export const AppLayout: React.FC = () => {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  useEffect(() => {
    const matched = NAV_ITEMS.find((item) =>
      item.to === "/" ? location.pathname === "/" : location.pathname.startsWith(item.to)
    );
    const pageTitle = matched?.title ?? "Compliance Workspace";
    document.title = `${pageTitle} | VoxGuard AI`;
    setMobileNavOpen(false);
  }, [location.pathname]);

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 flex flex-col lg:flex-row">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      {/* Mobile Header */}
      <header className="flex items-center justify-between bg-slate-900 px-4 py-3 text-white lg:hidden">
        <div className="flex items-center gap-2.5">
          <ShieldAlert className="h-6 w-6 text-blue-400" aria-hidden="true" />
          <span className="font-semibold tracking-tight">VoxGuard AI</span>
        </div>
        <button
          type="button"
          onClick={() => setMobileNavOpen((prev) => !prev)}
          aria-expanded={mobileNavOpen}
          aria-label="Toggle navigation menu"
          className="rounded-lg p-1.5 text-slate-300 hover:bg-slate-800 hover:text-white"
        >
          {mobileNavOpen ? (
            <X className="h-5 w-5" aria-hidden="true" />
          ) : (
            <Menu className="h-5 w-5" aria-hidden="true" />
          )}
        </button>
      </header>

      {/* Dark Navy Enterprise Sidebar */}
      <aside
        className={`${
          mobileNavOpen ? "flex" : "hidden"
        } lg:flex lg:w-64 lg:shrink-0 flex-col justify-between bg-slate-900 text-slate-100 border-r border-slate-800`}
      >
        <div>
          <div className="hidden lg:flex items-center gap-2.5 px-5 py-5 border-b border-slate-800">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-600 text-white">
              <ShieldAlert className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <p className="text-sm font-semibold tracking-tight text-white">VoxGuard AI</p>
              <p className="text-xs text-slate-400">Safety &amp; Invariant Audit</p>
            </div>
          </div>

          <nav aria-label="Primary" className="p-3 space-y-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === "/"}
                  className={({ isActive }) =>
                    `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors ${
                      isActive
                        ? "bg-blue-600 text-white"
                        : "text-slate-300 hover:bg-slate-800 hover:text-white"
                    }`
                  }
                >
                  <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{item.label}</span>
                </NavLink>
              );
            })}
          </nav>
        </div>

        <div className="border-t border-slate-800 p-4">
          {user && (
            <div className="mb-3 rounded-lg bg-slate-800/70 px-3 py-2.5">
              <p className="truncate text-sm font-medium text-white">{user.full_name}</p>
              <p className="truncate text-xs text-slate-400">{user.email}</p>
              <span className="mt-1.5 inline-block rounded bg-slate-700 px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-blue-300">
                {user.role}
              </span>
            </div>
          )}
          <button
            type="button"
            onClick={handleLogout}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-700"
          >
            <LogOut className="h-4 w-4" aria-hidden="true" />
            <span>Sign out</span>
          </button>
        </div>
      </aside>

      {/* Main Content Workspace */}
      <main id="main-content" className="flex-1 min-w-0 p-5 sm:p-8">
        <div className="mx-auto max-w-7xl">
          <Outlet />
        </div>
      </main>
    </div>
  );
};
