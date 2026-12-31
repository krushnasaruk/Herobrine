"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Bell, CheckCheck, Menu, Search, UserRound, WifiOff, X } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useCitizenLanguage } from "@/lib/citizenLanguage";
import { loadCachedDepartments } from "@/lib/masterLists";
import { LanguagePills } from "@/components/LanguagePills";
import { SolvedMessage } from "@/components/SolvedMessage";
import { homeFor, isSenior, ROLE_LABEL } from "@/lib/roles";
import { useSignInOptions } from "@/lib/signInOptions";
import {
  AuthTokenResponse,
  NotificationItem,
  NotificationListResponse,
  Role,
} from "@/lib/types";

const CITIZEN_NAV = [
  { href: "/track", label: "Overview" },
  { href: "/track/complaints", label: "My complaints" },
  { href: "/track/new", label: "Report a problem" },
  { href: "/track/area", label: "My area" },
  { href: "/track/account", label: "Account" },
];
const OFFICER_NAV = [
  { href: "/dashboard", label: "Overview" },
  { href: "/dashboard/workspace", label: "Workspace" },
  { href: "/dashboard/complaints", label: "Complaints" },
  { href: "/dashboard/community", label: "Top voted" },
  { href: "/dashboard/incidents", label: "Incidents" },
];
const SUPERVISOR_NAV = [
  ...OFFICER_NAV,
  { href: "/dashboard/team", label: "Team" },
  { href: "/dashboard/supervisor", label: "Departments" },
  { href: "/dashboard/observatory", label: "AI steps" },
];
const SENIOR_NAV = [
  { href: "/dashboard/district", label: "District" },
  { href: "/dashboard/team", label: "Team" },
];
const FILING = { href: "/dashboard/filing", label: "Currently filing" };
const ADMIN_NAV = [
  { href: "/dashboard/admin", label: "Admin" },
  FILING,
  { href: "/dashboard/observatory", label: "AI steps" },
];
const NAV: Record<Role, Array<{ href: string; label: string }>> = {
  student: CITIZEN_NAV,
  officer: OFFICER_NAV,
  supervisor: SUPERVISOR_NAV,
  admin: ADMIN_NAV,
  authority_head: SENIOR_NAV,
  collector: [
    SENIOR_NAV[0],
    { href: "/dashboard/critical", label: "Critical matters" },
    { href: "/dashboard/talukas", label: "Talukas and map" },
    { href: "/dashboard/audit", label: "Audit" },
    FILING,
    ...SENIOR_NAV.slice(1),
  ],
};

interface AppShellProps {
  children: React.ReactNode;
  allowedRoles: Role[];
  /** A small line above the title. Staff pages show their department here by themselves. */
  eyebrow?: string;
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
  eyebrow,
  title,
  subtitle,
  back,
  action,
  lead,
}: AppShellProps) {
  const { session, ready, setSession, logout, realtimeConnected, eventSeq } = useAuth();
  const citizen = useCitizenLanguage();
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
  const options = useSignInOptions();
  const developer = options !== null && options !== "failed" && options.developer;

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
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
      return;
    }
    const allowedSet = allowedRolesKey ? allowedRolesKey.split(",") : [];
    if (!allowedSet.includes(session.role)) {
      router.replace(homeFor(session.role));
      return;
    }
    void loadNotifications();
  }, [ready, session, allowedRolesKey, router, pathname, loadNotifications, eventSeq]);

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
        value.startsWith("role:")
          ? { role: value.slice(5), department_code: null }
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
      router.push(homeFor(res.role));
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
  // Only the citizen pages are translated.
  const t = isStaff ? (text: string) => text : citizen.t;
  const senior = isSenior(session.role);
  const nav = NAV[session.role];
  // The page of one complaint has no menu item of its own.
  const activePath = /^\/track\/HF-/.test(pathname) ? "/track/complaints" : pathname;
  const activeHref = nav
    .filter((item) => activePath === item.href || activePath.startsWith(`${item.href}/`))
    .sort((a, b) => b.href.length - a.href.length)[0]?.href;

  const departmentName =
    departments.find((d) => d.department_code === session.departmentCode)?.department_name ??
    session.departmentCode?.toUpperCase();
  const scope = !isStaff ? null : senior ? ROLE_LABEL[session.role] : (departmentName ?? "All departments");
  const toggle = (which: NonNullable<typeof open>) => setOpen((now) => (now === which ? null : which));

  return (
    <div lang={isStaff ? undefined : citizen.language} className="flex min-h-[100dvh] flex-col md:px-5 md:pb-5">
      <a
        href="#main"
        className="sr-only bg-white px-4 py-3 focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-30"
      >
        {t("Skip to content")}
      </a>
      {developer ? (
        <p className="px-4 py-2 text-center text-[12px] leading-4 text-iron print:hidden">
          <span className="font-semibold text-ink">Demo mode.</span> Not production authentication.
          Prototype persona and department context.
        </p>
      ) : (
        <div className="hidden h-5 md:block" />
      )}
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
                    {t(item.label)}
                  </Link>
                );
              })}
            </nav>
            <div className="flex items-center gap-0.5">
              {isStaff && !senior && (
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
                aria-label={`${t("Alerts")}, ${unreadCount}`}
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
                aria-label={t("Your account")}
                className="icon-btn"
              >
                <UserRound aria-hidden className="size-[18px]" />
              </button>
              <button
                type="button"
                onClick={() => toggle("menu")}
                aria-expanded={open === "menu"}
                aria-controls="menu"
                aria-label={t("Menu")}
                className="icon-btn lg:hidden"
              >
                {open === "menu" ? <X aria-hidden className="size-5" /> : <Menu aria-hidden className="size-5" />}
              </button>
            </div>

            {open === "account" && (
              <section
                id="account"
                aria-label={t("Your account")}
                className="absolute top-full right-3 z-20 mt-2 w-[min(320px,calc(100vw-24px))] rounded-panel border border-brand-100 bg-white p-5 shadow-pop md:right-9"
              >
                <p className="text-[15px] font-semibold">
                  {t(ROLE_LABEL[session.role])}
                </p>
                {!isStaff && (
                  <div className="mt-3">
                    <LanguagePills />
                    <Link href="/track/account" onClick={() => setOpen(null)} className="btn btn-ghost mt-4 w-full">
                      {t("Account")}
                    </Link>
                  </div>
                )}
                {scope && !senior && <p className="mt-0.5 text-[13px] leading-[18px] text-iron">{scope}</p>}
                {isStaff && developer && (
                  <div className="mt-4">
                    <label htmlFor="prototype-dept-switch" className="mb-1.5 block text-[13px] font-medium">
                      View as (prototype)
                    </label>
                    <select
                      id="prototype-dept-switch"
                      disabled={switchingContext}
                      value={
                        session.departmentCode ?? `role:${session.role}`
                      }
                      onChange={(e) => void switchPrototypeContext(e.target.value)}
                      className="input"
                    >
                      {session.role === "officer" && !session.departmentCode && (
                        <option value="role:officer">Officer (all departments)</option>
                      )}
                      <option value="role:supervisor">Supervisor (all departments)</option>
                      <option value="role:authority_head">Authority head</option>
                      <option value="role:collector">Collector</option>
                      <option value="role:admin">System administrator</option>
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
                  className={`btn btn-nav w-full ${isStaff ? "mt-4" : "mt-3"}`}
                >
                  {t("Sign out")}
                </button>
              </section>
            )}

            {open === "alerts" && (
              <section
                id="alerts"
                aria-label={t("Alerts")}
                className="absolute top-full right-3 z-20 mt-2 w-[min(440px,calc(100vw-24px))] rounded-panel border border-brand-100 bg-white p-5 shadow-pop md:right-9"
              >
                <h2 className="text-[17px] font-semibold tracking-[-0.015em]">{t("Alerts")}</h2>
                {notifications.length === 0 ? (
                  <p className="mt-2 text-[14px] leading-6 text-iron">
                    {t("No alerts yet. You see one here when something changes on a complaint.")}
                  </p>
                ) : (
                  <ul className="mt-1 max-h-[60dvh] divide-y divide-brand-100 overflow-y-auto">
                    {notifications.map((n) => (
                      <li key={n.notification_id} className="py-3.5 text-[14px] leading-5">
                        <p className={n.read_at ? "" : "font-semibold"}>{n.subject}</p>
                        <p className="mt-0.5 whitespace-pre-line text-iron">{n.body}</p>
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
                            {t(markingId === n.notification_id ? "Saving" : "Mark as read")}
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
                  {t(item.label)}
                </Link>
              ))}
            </nav>
          )}
        </header>

        {showReconnectNotice && !realtimeConnected && (
          <p role="status" className="late-notice bg-ink text-[14px] text-white">
            <span className="page-width flex items-center gap-2 py-2.5">
              <WifiOff aria-hidden className="size-4 shrink-0" />
              {t("Reconnecting. New changes may show late.")}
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
              {eyebrow && <p className="eyebrow mb-2.5">{eyebrow}</p>}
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

        {!isStaff && <SolvedMessage />}
        {!isStaff && (
          <footer className="border-t border-brand-100 py-6 text-[14px] leading-6 text-iron">
            <p className="page-width">
              {t("A prototype for Nanded district with sample data. It is not a government service.")}{" "}
              <a href="tel:112" className="font-semibold text-ink underline underline-offset-4">
                {t("In danger now? Call 112")}
              </a>
            </p>
          </footer>
        )}
      </div>
    </div>
  );
}
