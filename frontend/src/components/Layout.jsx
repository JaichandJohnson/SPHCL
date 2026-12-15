import React from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  ChartLine,
  CheckSquare,
  CloudCheck,
  CloudSlash,
  Gear,
  HardDrives,
  House,
  PlusCircle,
  SignOut,
  Table as TableIcon,
  UploadSimple,
} from "@phosphor-icons/react";
import { useAuth } from "@/context/AuthContext";
import { api } from "@/lib/api";
import { Toaster } from "@/components/ui/sonner";
import {
  getLastSync,
  isConnected,
  isDriveConfigured,
  onSyncChange,
} from "@/lib/drive";
import logo from "@/assets/mds-logo.png";
import sidebarLogo from "@/assets/mds-logo-sidebar.png";

const navItems = [
  { to: "/dashboard", icon: House, label: "Dashboard" },
  { to: "/entry", icon: PlusCircle, label: "New Record" },
  { to: "/records", icon: TableIcon, label: "All Records" },
  { to: "/individual-result", icon: CheckSquare, label: "Individual Result Entry" },
  { to: "/bulk-result", icon: CheckSquare, label: "Bulk Result Entry" },
  { to: "/reports", icon: ChartLine, label: "Reports & Export" },
  { to: "/import", icon: UploadSimple, label: "Bulk Import" },
  { to: "/settings", icon: Gear, label: "Master Data" },
  { to: "/backup", icon: HardDrives, label: "Backup & Restore" },
];

function NavItem({ to, icon: Icon, label, pendingCount = 0 }) {
  return (
    <NavLink
      to={to}
      className={({ isActive }) =>
        `group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition ${
          isActive
            ? "bg-gradient-to-r from-teal-600 to-cyan-600 text-white shadow-md shadow-teal-900/15"
            : "text-slate-600 hover:bg-teal-50 hover:text-teal-800"
        }`
      }
    >
      <Icon size={19} weight="duotone" />
      <span>{label}</span>
      {to === "/settings" && pendingCount > 0 && <span className="ml-auto rounded-full bg-amber-100 px-2 text-xs font-semibold text-amber-900" aria-label={`${pendingCount} institution names awaiting review`}>{pendingCount}</span>}
    </NavLink>
  );
}

export default function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [, setTick] = React.useState(0);
  const [syncing, setSyncing] = React.useState(false);
  const [pendingInstitutions, setPendingInstitutions] = React.useState(0);
  React.useEffect(() => {
    let active = true;
    const refresh = async () => {
      try {
        const status = await api.get("/master/status");
        if (!status.data?.unlocked) { if(active) setPendingInstitutions(0); return; }
        const response = await api.get("/institutions/pending-count");
        if (active) setPendingInstitutions(response.data.needs_review ?? response.data.pending ?? 0);
      } catch { if (active) setPendingInstitutions(0); }
    };
    refresh();
    const timer = window.setInterval(refresh, 60000);
    window.addEventListener("focus", refresh);
    return () => { active = false; window.clearInterval(timer); window.removeEventListener("focus", refresh); };
  }, []);

  React.useEffect(
    () =>
      onSyncChange((state) => {
        if (state?.syncing !== undefined) setSyncing(Boolean(state.syncing));
        setTick((value) => value + 1);
      }),
    []
  );

  const connected = isConnected();
  const lastSync = getLastSync();

  return (
    <div className="h-screen overflow-hidden bg-slate-50 text-slate-900">
      <aside className="app-sidebar fixed inset-y-0 left-0 z-30 hidden w-64 flex-col border-r border-slate-200 bg-white/95 shadow-sm backdrop-blur lg:flex">
        <div className="border-b border-slate-100 bg-gradient-to-br from-slate-950 via-slate-900 to-teal-900 px-5 py-6 text-white">
          <div className="flex items-center gap-3">
            <img
              src={sidebarLogo}
              alt="Molecular Diagnosis Section logo"
              className="h-20 w-20 rounded-full border border-white/90 bg-white object-cover p-[2px] shadow-lg"
            />
            <div>
              <div className="text-base font-semibold leading-tight">MDS LIMS</div>
              <div className="mt-1 text-[10px] uppercase tracking-[0.16em] text-teal-100">
                Molecular Diagnosis Section
              </div>
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 overflow-y-auto p-3">
          {navItems.map((item) => (
            <NavItem key={item.to} {...item} pendingCount={pendingInstitutions} />
          ))}
        </nav>

        <div className="border-t border-slate-100 p-3">
          <div className="mb-2 flex items-center gap-3 rounded-xl bg-slate-50 p-3">
            {user?.picture ? (
              <img
                src={user.picture}
                alt=""
                className="h-9 w-9 rounded-full object-cover"
              />
            ) : (
              <div className="flex h-9 w-9 items-center justify-center rounded-full bg-gradient-to-br from-teal-500 to-indigo-600 text-sm font-semibold text-white">
                {(user?.name || user?.email || "U").slice(0, 1).toUpperCase()}
              </div>
            )}
            <div className="min-w-0">
              <div className="truncate text-xs font-semibold text-slate-800">
                {user?.name || "Authorized User"}
              </div>
              <div className="truncate text-[10px] text-slate-500">
                {user?.email}
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={logout}
            className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium text-slate-600 transition hover:bg-red-50 hover:text-red-700"
          >
            <SignOut size={18} />
            Logout
          </button>
        </div>
      </aside>

      <div className="app-content-shell flex h-screen flex-col overflow-hidden lg:pl-64">
        <header className="app-header z-20 shrink-0 border-b border-slate-200 bg-white/95 px-4 py-1.5 shadow-sm backdrop-blur md:px-6">
          <div className="mx-auto flex max-w-[1900px] items-center justify-between gap-4">
            <div className="flex min-w-0 items-center gap-3">
              <img
                src={logo}
                alt=""
                className="h-11 w-11 shrink-0 rounded-full border border-white bg-white object-cover p-px shadow-sm lg:hidden"
              />
              <div className="min-w-0">
                <div className="truncate text-[9px] font-semibold uppercase tracking-[0.16em] text-teal-700">
                  MDS Laboratory Information Management System
                </div>
                <div className="truncate text-base font-semibold leading-tight text-slate-900">
                  State Public Health &amp; Clinical Laboratory, Trivandrum
                </div>
                <div className="truncate text-[11px] text-slate-500">
                  Molecular Diagnosis Section
                </div>
              </div>
            </div>

            {isDriveConfigured() && (
              <button
                type="button"
                onClick={() => navigate("/settings")}
                className={`hidden items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-medium transition sm:inline-flex ${
                  connected
                    ? "border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100"
                    : "border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100"
                }`}
                title={
                  connected
                    ? lastSync
                      ? `Last synced ${lastSync.toLocaleString()}`
                      : "Connected"
                    : "Click to connect Google Drive"
                }
              >
                {connected ? <CloudCheck size={16} /> : <CloudSlash size={16} />}
                {syncing
                  ? "Syncing…"
                  : connected
                    ? lastSync
                      ? `Synced ${timeAgo(lastSync)}`
                      : "Drive connected"
                    : "Drive disconnected"}
              </button>
            )}
          </div>
        </header>

        <main className="app-main mx-auto min-h-0 w-full max-w-[1900px] flex-1 overflow-y-auto overscroll-contain p-2 md:p-3 xl:px-4">
          <Outlet />
        </main>

        <footer className="app-footer shrink-0 border-t border-slate-200 bg-white/90 px-5 py-1 text-center text-[10px] text-slate-500">
          © 2026 State Public Health &amp; Clinical Laboratory, Trivandrum.
        </footer>
      </div>

      <Toaster richColors position="top-right" />
    </div>
  );
}

function timeAgo(date) {
  const seconds = Math.floor((Date.now() - date.getTime()) / 1000);
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return date.toLocaleDateString();
}
