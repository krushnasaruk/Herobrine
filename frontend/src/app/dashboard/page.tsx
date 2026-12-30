"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { RiskBadge, StatusBadge } from "@/components/StatusBadge";
import { BarList, Donut, LineChart, type DayPoint } from "@/components/charts";
import {
  Disclosure,
  KpiRow,
  KpiSkeleton,
  ListSkeleton,
  Notice,
  Panel,
  PillGroup,
  SectionTitle,
} from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, formatDateTime, humanize, plural, shortCategory, timeLeft } from "@/lib/format";
import { useMasterLists } from "@/lib/masterLists";
import {
  DepartmentAnalyticsItem,
  ExecutionListResponse,
  ExecutionSummaryItem,
  IncidentRecord,
  OfficerDashboardSummary,
  ProactiveRecommendation,
  SLAOverviewResponse,
  StaffComplaintListItem,
} from "@/lib/types";
import { SHOW_PRACTICE_DATA, realSuggestions } from "@/lib/practice-data";

const PERIODS = [
  [7, "7 days"],
  [30, "30 days"],
  [90, "90 days"],
] as const;
type Period = (typeof PERIODS)[number][0];

const PAGE = 200;
const MAX_PAGES = 5;

interface Activity {
  days: Period;
  items: StaffComplaintListItem[];
  /** The period holds more complaints than we load, so the charts cover only the newest. */
  partial: boolean;
}

/** Midnight at the start of a period that ends today. */
function periodStart(days: number): Date {
  const start = new Date();
  start.setHours(0, 0, 0, 0);
  start.setDate(start.getDate() - (days - 1));
  return start;
}

function perDay(items: StaffComplaintListItem[], days: number): DayPoint[] {
  const counts = new Map<string, number>();
  for (const item of items) {
    const key = new Date(item.created_at).toDateString();
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  const start = periodStart(days);
  return Array.from({ length: days }, (_, i) => {
    const date = new Date(start);
    date.setDate(start.getDate() + i);
    return { date, value: counts.get(date.toDateString()) ?? 0 };
  });
}

function countBy(items: StaffComplaintListItem[], pick: (item: StaffComplaintListItem) => string) {
  const counts = new Map<string, number>();
  for (const item of items) counts.set(pick(item), (counts.get(pick(item)) ?? 0) + 1);
  return [...counts.entries()].sort((a, b) => b[1] - a[1]);
}

const isFinished = (item: StaffComplaintListItem) =>
  item.status === "resolved" || item.status === "closed" || item.status === "rejected";

export default function OfficerDashboardPage() {
  const { session, logout, eventSeq } = useAuth();
  const [summary, setSummary] = useState<OfficerDashboardSummary | null>(null);
  const [slaOverview, setSlaOverview] = useState<SLAOverviewResponse | null>(null);
  // null until the first answer, so an unread list is never shown as an empty one.
  const [loadedQueue, setQueue] = useState<StaffComplaintListItem[] | null>(null);
  const queue = loadedQueue ?? [];
  const [failed, setFailed] = useState({ queue: false, sla: false });
  const [recs, setRecs] = useState<ProactiveRecommendation[]>([]);
  const { categoryName, departmentName } = useMasterLists();
  const [period, setPeriod] = useState<Period>(30);
  const [activity, setActivity] = useState<Activity | null>(null);
  const [activityFailed, setActivityFailed] = useState(false);
  const [workload, setWorkload] = useState<DepartmentAnalyticsItem[] | null>(null);
  const [incidents, setIncidents] = useState<IncidentRecord[] | null>(null);
  const [runs, setRuns] = useState<ExecutionSummaryItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [analyticsNote, setAnalyticsNote] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const loadData = useCallback(async () => {
    if (!session?.accessToken) return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const opts = { token: session.accessToken, onUnauthorized: logout, signal: controller.signal };

    const [sumRes, queueRes, slaRes, recRes] = await Promise.allSettled([
      apiFetch<OfficerDashboardSummary>("/staff/dashboard/summary", { ...opts, onCached: setSummary }).then((res) => {
        if (!controller.signal.aborted) {
          setSummary(res);
          setError(null);
        }
        return res;
      }),
      apiFetch<{ items: StaffComplaintListItem[] }>("/staff/complaints?limit=50", {
        ...opts,
        onCached: (res) => setQueue(res.items),
      }).then(
        (res) => {
          if (!controller.signal.aborted) {
            setQueue(res.items);
          }
          return res;
        },
      ),
      apiFetch<SLAOverviewResponse>("/analytics/sla", { ...opts, onCached: setSlaOverview }).then((res) => {
        if (!controller.signal.aborted) {
          setSlaOverview(res);
          setAnalyticsNote(null);
        }
        return res;
      }),
      apiFetch<{ items: ProactiveRecommendation[] }>(
        "/recommendations?status=pending_review&limit=6",
        { ...opts, onCached: (res) => setRecs(realSuggestions(res.items)) },
      ).then((res) => {
        if (!controller.signal.aborted) {
          setRecs(realSuggestions(res.items));
        }
        return res;
      }),
    ]);

    if (controller.signal.aborted) return;
    setFailed({ queue: queueRes.status === "rejected", sla: slaRes.status === "rejected" });
    const coreFailed = sumRes.status === "rejected" && queueRes.status === "rejected";
    if (coreFailed) {
      const reason = sumRes.reason;
      if (!(reason instanceof DOMException && reason.name === "AbortError")) {
        setError(
          reason instanceof ApiError
            ? reason.message
            : "We could not load the overview. Please try again.",
        );
      }
      return;
    }
    if (slaRes.status === "rejected" && !(slaRes.reason instanceof DOMException && slaRes.reason.name === "AbortError")) {
      setAnalyticsNote("SLA risk ranking is temporarily delayed; showing active complaints by recency.");
    } else if (recRes.status === "rejected" && !(recRes.reason instanceof DOMException && recRes.reason.name === "AbortError")) {
      setAnalyticsNote("Proactive recommendations panel failed to refresh.");
    } else {
      setError(null);
    }
  }, [session?.accessToken, logout]);

  useEffect(() => {
    void loadData();
    return () => {
      abortRef.current?.abort();
    };
  }, [loadData, eventSeq]);

  const token = session?.accessToken;
  const district = session?.role === "supervisor" || session?.role === "admin";

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    void (async () => {
      const items: StaffComplaintListItem[] = [];
      const from = encodeURIComponent(periodStart(period).toISOString());
      let last = 0;
      for (let page = 0; page < MAX_PAGES; page += 1) {
        const res = await apiFetch<{ items: StaffComplaintListItem[] }>(
          `/staff/complaints?limit=${PAGE}&offset=${page * PAGE}&date_from=${from}`,
          {
            token,
            onUnauthorized: logout,
            signal: controller.signal,
            onCached: (previous) => {
              if (page === 0 && previous.items.length < PAGE) {
                setActivity({ days: period, items: previous.items, partial: false });
              }
            },
          },
        );
        items.push(...res.items);
        last = res.items.length;
        if (last < PAGE) break;
      }
      setActivity({ days: period, items, partial: last === PAGE });
      setActivityFailed(false);
    })().catch(() => {
      if (!controller.signal.aborted) setActivityFailed(true);
    });
    return () => controller.abort();
  }, [token, logout, period, eventSeq]);

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    const opts = { token, onUnauthorized: logout, signal: controller.signal };
    // Side panels. When one fails it stays hidden, and the queue above still works.
    apiFetch<{ items: IncidentRecord[] }>("/incidents?limit=5", {
      ...opts,
      onCached: (res) => setIncidents(res.items),
    })
      .then((res) => setIncidents(res.items))
      .catch(() => {});
    if (district) {
      apiFetch<{ departments: DepartmentAnalyticsItem[] }>("/analytics/departments", {
        ...opts,
        onCached: (res) => setWorkload(res.departments),
      })
        .then((res) => setWorkload(res.departments))
        .catch(() => {});
      apiFetch<ExecutionListResponse>("/observability/executions?limit=6", {
        ...opts,
        onCached: (res) => setRuns(res.items),
      })
        .then((res) => setRuns(res.items))
        .catch(() => {});
    }
    return () => controller.abort();
  }, [token, logout, district, eventSeq]);

  const complaints = new Map(queue.map((item) => [item.complaint_id, item]));
  const actFirstSla = [...(slaOverview?.items ?? [])]
    .sort(
      (a, b) =>
        Number(b.is_already_overdue) - Number(a.is_already_overdue) ||
        a.hours_remaining - b.hours_remaining,
    )
    .slice(0, 8);
  const fallbackActFirst = queue
    .filter((item) => item.status !== "resolved" && item.status !== "closed")
    .slice(0, 8);
  const toReview = summary?.awaiting_human_review ?? 0;
  const days = activity ? perDay(activity.items, activity.days) : [];
  const categories = activity ? countBy(activity.items, (item) => item.category_code) : [];
  const categoryBars = categories.slice(0, 6).map(([code, value]) => ({
    key: code,
    label: shortCategory(
      categoryName(code, activity?.items.find((item) => item.category_code === code)?.category_label),
    ),
    value,
  }));
  const otherTypes = categories.slice(6).reduce((sum, [, value]) => sum + value, 0);
  const busiest = [...(workload ?? [])]
    .filter((d) => d.open_complaints > 0)
    .sort((a, b) => b.open_complaints - a.open_complaints)
    .slice(0, 6);
  const reviews = queue.filter((item) => item.requires_human_review && !isFinished(item)).slice(0, 5);
  const recent = [...queue].sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, 6);
  const risks = Object.entries(slaOverview?.risk_distribution ?? {});
  const riskMax = Math.max(1, ...risks.map(([, count]) => count));

  return (
    <AppShell
      allowedRoles={["officer", "supervisor", "admin"]}
      title={district ? "District overview" : "Department overview"}
      subtitle={
        !summary
          ? "Complaints, deadlines and decisions for the area you can see."
          : toReview > 0
            ? `${plural(toReview, "complaint needs", "complaints need")} a person to decide. Figures from ${formatDateTime(summary.computed_at)}.`
            : `No complaint is waiting for a decision. Figures from ${formatDateTime(summary.computed_at)}.`
      }
      action={
        toReview > 0 ? (
          <Link href="/dashboard/complaints?review=1" className="btn btn-primary">
            Review {toReview === 1 ? "it" : `these ${toReview}`}
          </Link>
        ) : undefined
      }
    >      {error && (
        <Notice tone="error" onRetry={() => void loadData()}>
          {error}
        </Notice>
      )}

      {!summary && queue.length === 0 ? (
        !error && (
          <>
            <KpiSkeleton count={5} />
            <ListSkeleton rows={5} label="Loading complaints" />
          </>
        )
      ) : (
        <>
          {analyticsNote && (
            <Notice tone="error" onRetry={() => void loadData()}>
              {analyticsNote}
            </Notice>
          )}
          {summary ? (
            <KpiRow
              label="Key figures"
              items={[
                {
                  label: "Total complaints",
                  value: summary.total_complaints,
                  note: "Received since the start",
                  link: { href: "/dashboard/complaints", label: "See all" },
                },
                {
                  label: "Resolved",
                  value: summary.resolved_complaints,
                  note: "Finished and closed",
                  link: { href: "/dashboard/complaints?status=resolved", label: "See resolved" },
                },
                {
                  label: "In progress",
                  value: summary.open_complaints,
                  note: "Open, at any step",
                  link: { href: "#act-first", label: "See the order" },
                },
                {
                  label: "Awaiting human review",
                  value: summary.awaiting_human_review,
                  note: "Open cases a person must decide",
                  link: { href: "/dashboard/complaints?review=1", label: "Review them" },
                },
                {
                  label: "SLA breaches",
                  value: summary.overdue_complaints,
                  note: "Open past the target time",
                  alarm: summary.overdue_complaints > 0,
                  link: { href: "/dashboard/complaints?target=overdue", label: "See overdue" },
                },              ]}
            />
          ) : (
            <KpiSkeleton count={5} />
          )}

          <section aria-labelledby="activity" className="border-t border-brand-100 pt-8">
            <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
              <h2 id="activity" className="text-[20px] leading-7 font-semibold tracking-[-0.02em]">
                Activity
              </h2>
              <PillGroup label="Reporting period" options={PERIODS} value={period} onChange={setPeriod} />
            </div>
            {activityFailed && (
              <div className="mt-4">
                <Notice tone="error">The charts for this period could not be loaded.</Notice>
              </div>
            )}
            {!activity ? (
              !activityFailed && <div className="skeleton mt-5 h-72" role="status" aria-label="Loading charts" />
            ) : (
              <div
                className={`mt-5 grid gap-5 lg:grid-cols-12 ${activity.days !== period && !activityFailed ? "opacity-50" : ""}`}
              >
                <Panel
                  className="lg:col-span-8"
                  title="Complaints received"
                  note={
                    activity.partial
                      ? `The newest ${activity.items.length} of the last ${activity.days} days. Earlier days are not complete.`
                      : `${plural(activity.items.length, "complaint")} in the last ${activity.days} days`
                  }
                >
                  <LineChart
                    points={days}
                    unit="complaints"
                    label={`Complaints received per day, last ${activity.days} days`}
                  />
                  <div className="mt-2 border-t border-brand-100">
                    <Disclosure title="Show as a table">
                      <div className="max-h-64 overflow-auto" tabIndex={0} role="region" aria-label="Complaints per day">
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th scope="col">Day</th>
                              <th scope="col">Received</th>
                            </tr>
                          </thead>
                          <tbody>
                            {[...days].reverse().map((day) => (
                              <tr key={day.date.getTime()}>
                                <td>{formatDate(day.date.toISOString())}</td>
                                <td className="tabular-nums">{day.value}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </Disclosure>
                  </div>
                </Panel>
                <Panel
                  className="lg:col-span-4"
                  title="Types of problem"
                  note={`Most reported in the last ${activity.days} days`}
                >
                  {categoryBars.length === 0 ? (
                    <p className="text-[14px] text-iron">Nothing was reported in this period.</p>
                  ) : (
                    <>
                      <BarList items={categoryBars} label="Complaints by type" />
                      {otherTypes > 0 && (
                        <p className="mt-4 text-[13px] text-iron">
                          {otherTypes} more in {plural(categories.length - 6, "other type")}
                        </p>
                      )}
                    </>
                  )}
                </Panel>
              </div>
            )}
            <div className="mt-5 grid gap-5 md:grid-cols-2 lg:grid-cols-12">
              {summary && (
                <>
                  <Panel className={SHOW_PRACTICE_DATA ? "lg:col-span-4" : "lg:col-span-6"} title="Resolution" note="All complaints">
                    <Donut
                      part={summary.resolved_complaints}
                      whole={summary.total_complaints}
                      partLabel="Resolved"
                      restLabel="Not yet"
                    />
                  </Panel>
                  <Panel className={SHOW_PRACTICE_DATA ? "lg:col-span-4" : "lg:col-span-6"} title="Target time" note="Open complaints">
                    <Donut
                      part={Math.max(0, summary.open_complaints - summary.overdue_complaints)}
                      whole={summary.open_complaints}
                      partLabel="In time"
                      restLabel="Overdue"
                    />
                  </Panel>
                </>
              )}
              {SHOW_PRACTICE_DATA && <Panel
                className="md:col-span-2 lg:col-span-4"
                title="Risk of being late"
                note="Open complaints. Learned from synthetic past cases, so use it as a hint only."
              >
                {risks.length === 0 ? (
                  <p className="text-[14px] text-iron">
                    {slaOverview ? "No estimate yet." : failed.sla ? "Could not be loaded." : "Loading"}
                  </p>
                ) : (
                  <dl className="space-y-3 text-[14px]">
                    {risks.map(([band, count]) => (
                      <div key={band} className="grid grid-cols-[112px_minmax(0,1fr)] items-center gap-3">
                        <dt>
                          <RiskBadge value={band} />
                        </dt>
                        <dd className="flex items-center gap-2.5 font-semibold tabular-nums">
                          <span
                            aria-hidden
                            className={`h-2 rounded-r-[4px] ${band === "high" || band === "critical" ? "bg-brand" : "bg-brand-300"}`}
                            style={{ width: `${(count / riskMax) * 80}%` }}
                          />
                          {count}
                        </dd>
                      </div>
                    ))}
                  </dl>
                )}
              </Panel>}
            </div>
          </section>

          <div className="grid gap-x-12 gap-y-10 border-t border-brand-100 pt-8 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
            <section id="act-first" className="scroll-mt-24">
              <SectionTitle
                action={
                  <Link href="/dashboard/complaints" className="text-link text-[14px]">
                    See all complaints
                  </Link>
                }
              >
                Act on these first
              </SectionTitle>
              {actFirstSla.length === 0 && !loadedQueue ? (
                failed.queue ? (
                  <p className="mt-4 text-[15px] text-danger">The list could not be loaded.</p>
                ) : (
                  <div className="mt-4">
                    <ListSkeleton rows={6} label="Loading the queue" />
                  </div>
                )
              ) : actFirstSla.length === 0 && fallbackActFirst.length === 0 ? (
                <p className="mt-4 text-[15px] text-iron">
                  No open complaints. New ones appear here as they arrive.
                </p>
              ) : actFirstSla.length > 0 ? (
                <ul className="mt-3 divide-y divide-brand-100">
                  {actFirstSla.map((item) => {
                    const row = complaints.get(item.complaint_id);
                    return (
                      <li
                        key={item.complaint_id}
                        className="grid gap-x-8 gap-y-1.5 py-5 md:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)_minmax(0,0.9fr)]"
                      >
                        <div>
                          <Link
                            href={`/dashboard/complaints/${item.complaint_id}`}
                            className="text-[16px] leading-6 font-semibold underline-offset-4 hover:underline"
                          >
                            {categoryName(item.category_code, row?.category_label)}
                          </Link>
                          <p className="mt-0.5 text-[14px] text-iron">
                            {row?.location && `${row.location}, `}
                            <span>{item.complaint_id}</span>
                          </p>
                        </div>
                        <div className="text-[14px]">
                          <StatusBadge value={item.status} />
                          <p className="mt-0.5 text-iron">
                            {departmentName(row?.assigned_department_code) ?? "No department yet"}
                          </p>
                        </div>
                        <div className="text-[14px]">
                          <p
                            className={`font-semibold tabular-nums ${item.is_already_overdue ? "text-danger" : ""}`}
                          >
                            {timeLeft(item.hours_remaining)}
                          </p>
                          {SHOW_PRACTICE_DATA && (
                            <p className="mt-0.5 text-iron">
                              Late risk: <RiskBadge value={item.prediction.risk_level} />
                            </p>
                          )}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <ul className="mt-3 divide-y divide-brand-100">
                  {fallbackActFirst.map((row) => (
                    <li
                      key={row.complaint_id}
                      className="grid gap-x-8 gap-y-1.5 py-5 md:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)_minmax(0,0.9fr)]"
                    >
                      <div>
                        <Link
                          href={`/dashboard/complaints/${row.complaint_id}`}
                          className="text-[16px] leading-6 font-semibold underline-offset-4 hover:underline"
                        >
                          {categoryName(row.category_code, row.category_label)}
                        </Link>
                        <p className="mt-0.5 text-[14px] text-iron">
                          {row.location && `${row.location}, `}
                          <span>{row.complaint_id}</span>
                        </p>
                      </div>
                      <div className="text-[14px]">
                        <StatusBadge value={row.status} />
                        <p className="mt-0.5 text-iron">
                          {departmentName(row.assigned_department_code) ?? "No department yet"}
                        </p>
                      </div>
                      <div className="text-[14px]">
                        {SHOW_PRACTICE_DATA && (
                          <p className="text-iron">
                            Late risk: <RiskBadge value={row.sla_risk_level ?? "unknown"} />
                          </p>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <div className="space-y-10">
              <section>
                <SectionTitle>Pending human reviews</SectionTitle>
                {!loadedQueue ? (
                  <p className="mt-3 text-[14px] text-iron">{failed.queue ? "Could not be loaded." : "Loading"}</p>
                ) : reviews.length === 0 ? (
                  <p className="mt-3 text-[14px] leading-6 text-iron">
                    None among the newest complaints.
                  </p>
                ) : (
                  <ul className="mt-2 divide-y divide-brand-100 text-[14px] leading-5">
                    {reviews.map((item) => (
                      <li key={item.complaint_id} className="flex items-baseline justify-between gap-4 py-3">
                        <span className="min-w-0">
                          <Link
                            href={`/dashboard/complaints/${item.complaint_id}`}
                            className="font-medium underline-offset-4 hover:underline"
                          >
                            {shortCategory(categoryName(item.category_code, item.category_label))}
                          </Link>
                          <span className="block text-[13px] text-iron">{item.complaint_id}</span>
                        </span>
                        <span className="shrink-0 text-[13px] text-iron">{formatDate(item.created_at)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
              <section>
                <SectionTitle
                  action={
                    district ? (
                      <Link href="/dashboard/supervisor#suggestions" className="text-link text-[14px]">
                        Decide
                      </Link>
                    ) : undefined
                  }
                >
                  Suggestions to review
                </SectionTitle>
                {recs.length === 0 ? (
                  <p className="mt-3 text-[15px] leading-6 text-iron">
                    No suggestions waiting. The system adds one when it sees a likely delay or a
                    repeat problem.
                  </p>
                ) : (
                  <ul className="mt-2 divide-y divide-brand-100">
                    {recs.slice(0, 3).map((rec) => (
                      <li key={rec.recommendation_id} className="py-4 text-[14px] leading-6">
                        <p className="text-[15px] font-semibold">{rec.title}</p>
                        <p className="mt-1 text-iron">{rec.reason}</p>
                        {rec.complaint_id && (
                          <Link
                            href={`/dashboard/complaints/${rec.complaint_id}`}
                            className="text-link mt-1 inline-block py-1 font-medium"
                          >
                            Open {rec.complaint_id}
                          </Link>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          </div>

          <div className="grid gap-5 lg:grid-cols-12">
            <Panel
              className={district ? "lg:col-span-7" : "lg:col-span-8"}
              title="Recent complaints"
              action={
                <Link href="/dashboard/complaints" className="text-link">
                  See all
                </Link>
              }
            >
              {!loadedQueue ? (
                <p className="text-[14px] text-iron">{failed.queue ? "Could not be loaded." : "Loading"}</p>
              ) : recent.length === 0 ? (
                <p className="text-[14px] text-iron">No complaints yet.</p>
              ) : (
                <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Recent complaints">
                  <table className="data-table min-w-[520px]">
                    <thead>
                      <tr>
                        <th scope="col">Complaint</th>
                        <th scope="col">Status</th>
                        <th scope="col">Sent</th>
                      </tr>
                    </thead>
                    <tbody>
                      {recent.map((row) => (
                        <tr key={row.complaint_id}>
                          <td>
                            <Link
                              href={`/dashboard/complaints/${row.complaint_id}`}
                              className="font-medium underline-offset-4 hover:underline"
                            >
                              {shortCategory(categoryName(row.category_code, row.category_label))}
                            </Link>
                            <div className="text-[13px] text-iron">{row.location}</div>
                          </td>
                          <td>
                            <StatusBadge value={row.status} />
                          </td>
                          <td className="whitespace-nowrap text-iron">{formatDate(row.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>
            {workload && (
              <Panel
                className="lg:col-span-5"
                title="Department workload"
                note="Open complaints, busiest first"
                action={
                  <Link href="/dashboard/supervisor" className="text-link">
                    All departments
                  </Link>
                }
              >
                {busiest.length === 0 ? (
                  <p className="text-[14px] text-iron">No department has open complaints.</p>
                ) : (
                  <BarList
                    label="Open complaints by department"
                    items={busiest.map((d) => ({
                      key: d.department_code,
                      label: d.department_name ?? d.department_code.toUpperCase(),
                      value: d.open_complaints,
                      note: d.overdue_complaints > 0 ? `${d.overdue_complaints} overdue` : undefined,
                    }))}
                  />
                )}
              </Panel>
            )}
            {incidents && (
              <Panel
                className={district ? "lg:col-span-5" : "lg:col-span-4"}
                title="Incident groups"
                note="Several complaints about one problem"
                action={
                  <Link href="/dashboard/incidents" className="text-link">
                    See all
                  </Link>
                }
              >
                {incidents.length === 0 ? (
                  <p className="text-[14px] text-iron">No incidents yet.</p>
                ) : (
                  <ul className="divide-y divide-brand-100 text-[14px] leading-5">
                    {incidents.map((inc) => (
                      <li key={inc.incident_id} className="flex justify-between gap-4 py-3 first:pt-0 last:pb-0">
                        <span className="min-w-0">
                          <span className="font-medium">{inc.title}</span>
                          <span className="block text-[13px] text-iron">
                            {inc.locality || inc.jurisdiction}, {humanize(inc.status).toLowerCase()}
                          </span>
                        </span>
                        <span className="shrink-0 font-semibold tabular-nums">
                          {inc.complaint_count}
                          <span className="sr-only"> complaints</span>
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>
            )}
            {runs && (
              <Panel
                className="lg:col-span-7"
                title="Recent AI activity"
                note="Recorded runs. AI suggests, rules and people decide."
                action={
                  <Link href="/dashboard/observatory" className="text-link">
                    AI steps
                  </Link>
                }
              >
                {runs.length === 0 ? (
                  <p className="text-[14px] text-iron">No run has been recorded yet.</p>
                ) : (
                  <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Recent AI runs">
                    <table className="data-table min-w-[480px]">
                      <thead>
                        <tr>
                          <th scope="col">Started</th>
                          <th scope="col">Complaint</th>
                          <th scope="col">Steps</th>
                          <th scope="col">Time</th>
                          <th scope="col">Result</th>
                        </tr>
                      </thead>
                      <tbody>
                        {runs.map((run) => (
                          <tr key={run.execution_id}>
                            <td className="whitespace-nowrap">{formatDateTime(run.started_at)}</td>
                            <td className="whitespace-nowrap tabular-nums">
                              {run.complaint_id ? (
                                <Link href={`/dashboard/complaints/${run.complaint_id}`} className="text-link">
                                  {run.complaint_id}
                                </Link>
                              ) : (
                                <span className="text-iron">Before sending</span>
                              )}
                            </td>
                            <td className="tabular-nums">{run.span_count}</td>
                            <td className="whitespace-nowrap tabular-nums">
                              {run.total_latency_ms === null ? "Not measured" : `${run.total_latency_ms} ms`}
                            </td>
                            <td className={run.status === "failed" ? "font-medium text-danger" : ""}>
                              {humanize(run.status)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Panel>
            )}
          </div>
        </>
      )}
    </AppShell>
  );
}
