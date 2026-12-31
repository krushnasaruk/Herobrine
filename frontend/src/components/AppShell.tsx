"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Bell, CheckCheck, Menu, Search, UserRound, WifiOff, X } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { humanize } from "@/lib/format";
import { loadCachedDepartments } from "@/lib/masterLists";
import {
  AuthTokenResponse,
  NotificationItem,
  NotificationListResponse,
  Role,
} from "@/lib/types";

const CITIZEN_NAV = [
  { href: "/track", label: "My complaints" },
  { href: "/track/new", label: "Report a problem" },
  { href: "/track/explore", label: "Local issues" },
  { href: "/track/preferences", label: "Alert settings" },
];
const OFFICER_NAV = [
  { href: "/dashboard", label: "Overview" },
  { href: "/dashboard/complaints", label: "Complaints" },
  { href: "/dashboard/community", label: "Top voted" },
  { href: "/dashboard/incidents", label: "Incidents" },
];
const SUPERVISOR_NAV = [
  ...OFFICER_NAV,
  { href: "/dashboard/supervisor", label: "Departments" },
  { href: "/dashboard/observatory", label: "AI steps" },
];
const NAV: Record<Role, Array<{ href: string; label: string }>> = {
  student: CITIZEN_NAV,
  officer: OFFICER_NAV,
  supervisor: SUPERVISOR_NAV,
  admin: [...SUPERVISOR_NAV, { href: "/dashboard/admin", label: "Admin" }],
  collector: [{ href: "/dashboard/collector", label: "Complaint map" }],
};

interface AppShellProps {
  children: React.ReactNode;
  allowedRoles: Role[];
  title: string;
  subtitle?: React.ReactNode;
  back?: { href: string; label: string };
  /** The page's one main action, beside the title. */
  action?: React.ReactNode;
  /** Anything else that belongs with the title, for example key facts or filters. */
  lead?: React.ReactNode;
}

/** Between phone and wide desktop the pills can scroll sideways, so bring the current one into view. */
function showTab(tab: HTMLAnchorElement | null) {
  tab?.scrollIntoView({ block: "nearest", inline: "center" });
}

export function AppShell({
  children,
  allowedRoles,
  title,
  subtitle,
  back,
  action,
  lead,
}: AppShellProps) {
  const { session, ready, setSession, logout, realtimeConnected, eventSeq } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState<"alerts" | "account" | "menu" | null>(null);
  const headerRef = useRef<HTMLElement>(null);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [markingId, setMarkingId] = useState<string | null>(null);
  const [departments, setDepartments] = useState<Array<{ department_code: string; department_name: string }>>([]);
  const [switchingContext, setSwitchingContext] = useState(false);
  const [showReconnectNotice, setShowReconnectNotice] = useState(false);
  const allowedRolesKey = allowedRoles.join(",");

  const loadNotifications = useCallback(async () => {
    if (!session?.accessToken) return;
    try {
      const res = await apiFetch<NotificationListResponse>("/notifications?limit=20", {
        onCached: (previous) => {
          setNotifications(previous.items);
          setUnreadCount(previous.unread_count);
        },
        token: session.accessToken,
        onUnauthorized: logout,
      });
      setNotifications(res.items);
      setUnreadCount(res.unread_count);
    } catch {
      // Non-fatal in shell header
    }
  }, [session?.accessToken, logout]);

  useEffect(() => {
    if (!ready) return;
    if (!session) {
      const allowedSet = allowedRolesKey ? allowedRolesKey.split(",") : [];
      const allowsStaff = allowedSet.some((r) => r !== "student");
      if (allowsStaff) {
        apiFetch<AuthTokenResponse>("/auth/prototype-context", {
          method: "POST",
          body: { role: "supervisor" },
        })
          .then((res) => {
            setSession({
              accessToken: res.access_token,
              actorId: res.actor_id,
              role: res.role,
              departmentCode: res.department_code,
              scopes: res.scopes,
              expiresAtMs: Date.now() + res.expires_in * 1000,
            });
          })
          .catch(() => {
            router.replace("/login");
          });
      } else {
        router.replace("/login");
      }
      return;
    }
    const allowedSet = allowedRolesKey ? allowedRolesKey.split(",") : [];
    if (!allowedSet.includes(session.role)) {
      router.replace(
        session.role === "collector" ? "/dashboard/collector" : session.role === "student" ? "/track" : "/dashboard",
      );
      return;
    }
    void loadNotifications();
  }, [ready, session, allowedRolesKey, router, loadNotifications, eventSeq, setSession]);

  const token = session?.accessToken;
  const role = session?.role;
  useEffect(() => {
    if (!token || role === "student") return;
    let active = true;
    loadCachedDepartments(token)
      .then((items) => {
        if (active) setDepartments(items);
      })
      .catch(() => {
        // Non-fatal
      });
    return () => {
      active = false;
    };
  }, [token, role]);

  useEffect(() => {
    if (realtimeConnected) {
      setShowReconnectNotice(false);
      return;
    }
    const timer = setTimeout(() => setShowReconnectNotice(true), 2500);
    return () => clearTimeout(timer);
  }, [realtimeConnected]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(null);
    };
    const onPointer = (e: PointerEvent) => {
      if (!headerRef.current?.contains(e.target as Node)) setOpen(null);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [open]);

  const switchPrototypeContext = async (value: string) => {
    if (switchingContext) return;
    setSwitchingContext(true);
    try {
      const body =
        value === "__supervisor__"
          ? { role: "supervisor", department_code: null }
          : value === "__admin__"
            ? { role: "admin", department_code: null }
            : { role: "officer", department_code: value };
      const res = await apiFetch<AuthTokenResponse>("/auth/prototype-context", {
        method: "POST",
        body,
      });
      setSession({
        accessToken: res.access_token,
        actorId: res.actor_id,
        role: res.role,
        departmentCode: res.department_code,
        scopes: res.scopes,
        expiresAtMs: Date.now() + res.expires_in * 1000,
      });
      router.refresh();
    } catch {
      // Ignore if prototype context is disabled
    } finally {
      setSwitchingContext(false);
    }
  };

  const markRead = async (notificationId: string) => {
    if (!session?.accessToken || markingId === notificationId) return;
    setMarkingId(notificationId);
    try {
      await apiFetch(`/notifications/${notificationId}/read`, {
        method: "POST",
        token: session.accessToken,
        onUnauthorized: logout,
      });
      await loadNotifications();
    } catch {
      // Ignore transient click error
    } finally {
      setMarkingId(null);
    }
  };

  if (!ready || !session || !allowedRoles.includes(session.role)) {
    return (
      <div className="flex min-h-[100dvh] items-center justify-center text-[15px] text-iron">
        Checking your sign-in
      </div>
    );
  }

  const isStaff = session.role !== "student";
  const nav = NAV[session.role];
  const activeHref = nav
    .filter((item) => pathname === item.href || pathname.startsWith(`${item.href}/`))
    .sort((a, b) => b.href.length - a.href.length)[0]?.href;

  const departmentName =
    departments.find((d) => d.department_code === session.departmentCode)?.department_name ??
    session.departmentCode?.toUpperCase();
  const scope = isStaff ? (departmentName ?? "All departments") : null;
  const toggle = (which: NonNullable<typeof open>) => setOpen((now) => (now === which ? null : which));

  return (
    <div className="flex min-h-[100dvh] flex-col md:px-5 md:pb-5">
      <a
        href="#main"
        className="sr-only bg-white px-4 py-3 focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-30"
      >
        Skip to content
      </a>
      <p className="px-4 py-2 text-center text-[12px] leading-4 text-iron print:hidden">
        <span className="font-semibold text-ink">Demo mode.</span> Not production authentication.
        Prototype persona and department context.
      </p>
      <div className="canvas mx-auto flex w-full max-w-[1600px] flex-1 flex-col">
        <header
          ref={headerRef}
          className="sticky top-0 z-10 border-b border-brand-100 bg-white md:rounded-t-canvas print:hidden"
        >
          <div className="page-width relative flex flex-wrap items-center gap-x-4 md:flex-nowrap">
            <Link href="/" className="mr-auto py-3.5 text-[19px] leading-8 font-semibold tracking-[-0.03em] xl:mr-2">
              TakrarSetu
            </Link>
            <nav aria-label="Main" className="hidden min-w-0 gap-0.5 overflow-x-auto p-1 lg:flex xl:mr-auto">
              {nav.map((item) => {
                const active = item.href === activeHref;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    ref={active ? showTab : undefined}
                    aria-current={active ? "page" : undefined}
                    className="pill"
                  >
                    {item.label}
                  </Link>
                );
              })}
            </nav>
            <div className="flex items-center gap-0.5">
              {isStaff && (
                <>
                  <form
                    role="search"
                    className="relative mr-2 hidden xl:block"
                    onSubmit={(e) => {
                      e.preventDefault();
                      const q = String(new FormData(e.currentTarget).get("q") ?? "").trim();
                      router.push(`/dashboard/complaints${q ? `?q=${encodeURIComponent(q)}` : ""}`);
                    }}
                  >
                    <Search aria-hidden className="pointer-events-none absolute top-2.5 left-3 size-4 text-iron" />
                    <input
                      type="search"
                      name="q"
                      maxLength={120}
                      aria-label="Search complaints"
                      placeholder="Search complaints"
                      className="h-9 w-48 rounded-full bg-surface pr-3 pl-9 text-[14px] placeholder:text-iron"
                    />
                  </form>
                  <Link href="/dashboard/complaints" aria-label="Search complaints" className="icon-btn xl:hidden">
                    <Search aria-hidden className="size-[18px]" />
                  </Link>
                </>
              )}
              <button
                type="button"
                onClick={() => toggle("alerts")}
                aria-expanded={open === "alerts"}
                aria-controls="alerts"
                aria-label={`Alerts, ${unreadCount} unread`}
                className="icon-btn"
              >
                <Bell aria-hidden className="size-[18px]" />
                {unreadCount > 0 && (
                  <span
                    aria-hidden
                    className="absolute top-1 right-0.5 min-w-[18px] rounded-full bg-brand px-1 text-center text-[11px] leading-[18px] font-semibold text-white"
                  >
                    {unreadCount > 99 ? "99+" : unreadCount}
                  </span>
                )}
              </button>
              <button
                type="button"
                onClick={() => toggle("account")}
                aria-expanded={open === "account"}
                aria-controls="account"
                aria-label="Your account"
                className="icon-btn"
              >
                <UserRound aria-hidden className="size-[18px]" />
              </button>
              <button
                type="button"
                onClick={() => toggle("menu")}
                aria-expanded={open === "menu"}
                aria-controls="menu"
                aria-label="Menu"
                className="icon-btn lg:hidden"
              >
                {open === "menu" ? <X aria-hidden className="size-5" /> : <Menu aria-hidden className="size-5" />}
              </button>
            </div>

            {open === "account" && (
              <section
                id="account"
                aria-label="Your account"
                className="absolute top-full right-3 z-20 mt-2 w-[min(320px,calc(100vw-24px))] rounded-panel border border-brand-100 bg-white p-5 shadow-pop md:right-9"
              >
                <p className="text-[15px] font-semibold">
                  {isStaff ? humanize(session.role) : "Citizen"}
                </p>
                {scope && <p className="mt-0.5 text-[13px] leading-[18px] text-iron">{scope}</p>}
                {isStaff && (
                  <div className="mt-4">
                    <label htmlFor="prototype-dept-switch" className="mb-1.5 block text-[13px] font-medium">
                      View as (prototype)
                    </label>
                    <select
                      id="prototype-dept-switch"
                      disabled={switchingContext}
                      value={
                        session.departmentCode ?? (session.role === "admin" ? "__admin__" : "__supervisor__")
                      }
                      onChange={(e) => void switchPrototypeContext(e.target.value)}
                      className="input"
                    >
                      <option value="__supervisor__">Collector / Supervisor (All)</option>
                      <option value="__admin__">System Admin (Config)</option>
                      {departments.map((d) => (
                        <option key={d.department_code} value={d.department_code}>
                          Dept: {d.department_name}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
                <button
                  type="button"
                  onClick={() => {
                    logout();
                    router.replace("/login");
                  }}
                  className="btn btn-nav mt-4 w-full"
                >
                  Sign out
                </button>
              </section>
            )}

            {open === "alerts" && (
              <section
                id="alerts"
                aria-label="Alerts"
                className="absolute top-full right-3 z-20 mt-2 w-[min(440px,calc(100vw-24px))] rounded-panel border border-brand-100 bg-white p-5 shadow-pop md:right-9"
              >
                <h2 className="text-[17px] font-semibold tracking-[-0.015em]">Alerts</h2>
                {notifications.length === 0 ? (
                  <p className="mt-2 text-[14px] leading-6 text-iron">
                    No alerts yet. You see one here when something changes on a complaint.
                  </p>
                ) : (
                  <ul className="mt-1 max-h-[60dvh] divide-y divide-brand-100 overflow-y-auto">
                    {notifications.map((n) => (
                      <li key={n.notification_id} className="py-3.5 text-[14px] leading-5">
                        <p className={n.read_at ? "" : "font-semibold"}>{n.subject}</p>
                        <p className="mt-0.5 text-iron">{n.body}</p>
                        {n.is_sensitive_redacted && (
                          <p className="mt-0.5 text-[13px] text-iron">
                            Some details are hidden to protect the citizen.
                          </p>
                        )}
                        {!n.read_at && (
                          <button
                            type="button"
                            disabled={markingId === n.notification_id}
                            onClick={() => void markRead(n.notification_id)}
                            className="text-link inline-flex min-h-9 cursor-pointer items-center gap-1.5"
                          >
                            <CheckCheck aria-hidden className="size-4" />
                            {markingId === n.notification_id ? "Saving" : "Mark as read"}
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            )}
          </div>

          {open === "menu" && (
            <nav id="menu" aria-label="Main" className="page-width grid gap-1 border-t border-brand-100 py-3 lg:hidden">
              {nav.map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setOpen(null)}
                  aria-current={item.href === activeHref ? "page" : undefined}
                  className="pill justify-start text-[16px]"
                >
                  {item.label}
                </Link>
              ))}
            </nav>
          )}
        </header>

        {showReconnectNotice && !realtimeConnected && (
          <p role="status" className="late-notice bg-ink text-[14px] text-white">
            <span className="page-width flex items-center gap-2 py-2.5">
              <WifiOff aria-hidden className="size-4 shrink-0" />
              Reconnecting. New changes may show late.
            </span>
          </p>
        )}

        <main id="main" className="page-width flex-1 pt-8 pb-14 md:pt-10">
          {back && (
            <Link href={back.href} className="text-link mb-3 inline-block py-1 text-[14px] font-medium">
              {back.label}
            </Link>
          )}
          <div className="flex flex-wrap items-end justify-between gap-x-12 gap-y-5">
            <div className="max-w-[860px] min-w-0">
              {scope && <p className="eyebrow mb-2.5">Nanded district / {scope}</p>}
              <h1 className="text-[32px] leading-[1.08] font-semibold tracking-[-0.035em] text-balance break-words md:text-[44px]">
                {title}
              </h1>
              {subtitle && (
                <p className="mt-3 max-w-[66ch] text-[15px] leading-6 text-iron md:text-[16px]">{subtitle}</p>
              )}
            </div>
            {action}
          </div>
          {lead && <div className="mt-8">{lead}</div>}
          <div className="mt-10 space-y-10">{children}</div>
        </main>

        {!isStaff && (
          <footer className="border-t border-brand-100 py-6 text-[14px] leading-6 text-iron">
            <p className="page-width">
              A hackathon prototype for Nanded district. It uses synthetic data and is not an official
              government service. In danger right now? Call{" "}
              <a href="tel:112" className="font-semibold text-ink underline underline-offset-4">
                112
              </a>
              .
            </p>
          </footer>
        )}
      </div>
    </div>
  );
}
