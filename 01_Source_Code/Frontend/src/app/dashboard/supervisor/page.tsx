"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { CheckCircle2, Info, TriangleAlert } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { RiskBadge, StatusBadge } from "@/components/StatusBadge";
import PendingResolutionReviews from "@/components/PendingResolutionReviews";
import { MasterSelect } from "@/components/MasterSelect";
import { FlaggedLocations } from "@/components/LocationSignals";
import {
  Disclosure,
  Field,
  KpiRow,
  KpiSkeleton,
  ListSkeleton,
  Notice,
  SectionTitle,
} from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, formatDateTime, humanize, plural } from "@/lib/format";
import { useMasterLists } from "@/lib/masterLists";
import {
  DepartmentAnalyticsItem,
  ModelDriftReport,
  OperationalStatus,
  ProactiveRecommendation,
  StaffComplaintListItem,
  TrendItem,
} from "@/lib/types";
import { SHOW_PRACTICE_DATA, realSuggestions } from "@/lib/practice-data";

export default function SupervisorCommandPage() {
  const { session, logout, eventSeq } = useAuth();
  const [departments, setDepartments] = useState<DepartmentAnalyticsItem[]>([]);
  const [trends, setTrends] = useState<TrendItem[]>([]);
  const [recs, setRecs] = useState<ProactiveRecommendation[]>([]);
  const [allRecs, setAllRecs] = useState(false);
  const [queueItems, setQueueItems] = useState<StaffComplaintListItem[]>([]);
  const [assignInputs, setAssignInputs] = useState<Record<string, { dept: string; officer: string }>>({});
  const [drift, setDrift] = useState<ModelDriftReport | null>(null);
  const [ops, setOps] = useState<OperationalStatus | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const { departments: departmentList, categoryName, departmentName } = useMasterLists();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSupervisorData = useCallback(async () => {
    if (!session?.accessToken) return;
    const token = session.accessToken;
    const opts = { token, onUnauthorized: logout };
    // One return after a confirmed repair is worth an inspection, even with few reports.
    const showTrends = (res: { trends: TrendItem[] }) =>
      setTrends(
        res.trends.filter(
          (t) =>
            t.trend_type === "post_resolution_recurrence" ||
            (t.sufficient_evidence && t.trend_type !== "baseline"),
        ),
      );
    const [deptRes, trendRes, recRes, driftRes, opsRes, queueRes] = await Promise.allSettled([
      apiFetch<{ departments: DepartmentAnalyticsItem[] }>("/analytics/departments", {
        ...opts,
        onCached: (res) => setDepartments(res.departments),
      }).then(
        (res) => {
          setDepartments(res.departments);
          return res;
        },
      ),
      apiFetch<{ trends: TrendItem[] }>("/analytics/trends", { ...opts, onCached: showTrends }).then((res) => {
        showTrends(res);
        return res;
      }),
      apiFetch<{ items: ProactiveRecommendation[] }>("/recommendations?limit=30", {
        ...opts,
        onCached: (res) => setRecs(realSuggestions(res.items)),
      }).then(
        (res) => {
          setRecs(realSuggestions(res.items));
          return res;
        },
      ),
      apiFetch<ModelDriftReport>("/analytics/drift", { ...opts, onCached: setDrift }).then((res) => {
        setDrift(res);
        return res;
      }),
      apiFetch<OperationalStatus>("/ops/status", { ...opts, onCached: setOps }).then((res) => {
        setOps(res);
        return res;
      }),
      apiFetch<{ items: StaffComplaintListItem[] }>("/staff/complaints?limit=15", {
        ...opts,
        onCached: (res) => setQueueItems(res.items),
      }).then(
        (res) => {
          setQueueItems(res.items);
          return res;
        },
      ),
    ]);
    const firstErr = [deptRes, trendRes, recRes, driftRes, opsRes, queueRes].find(
      (r) => r.status === "rejected",
    );
    if (firstErr && firstErr.status === "rejected") {
      const err = firstErr.reason;
      setError(
        err instanceof ApiError ? err.message : "Some department panels failed to refresh.",
      );
    } else {
      setError(null);
    }
  }, [session?.accessToken, logout]);

  useEffect(() => {
    void loadSupervisorData();
  }, [loadSupervisorData, eventSeq]);

  const runAction = async (path: string, body: unknown, message: string) => {
    if (!session?.accessToken || submitting) return;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      await apiFetch(path, {
        method: "POST",
        token: session.accessToken,
        body,
        onUnauthorized: logout,
      });
      setNotice(message);
      await loadSupervisorData();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "That did not work. Nothing was changed. Please try again.",
      );
    } finally {
      setSubmitting(false);
    }
  };

  const decide = (recId: string, decision: "approved" | "rejected") =>
    runAction(
      `/recommendations/${recId}/review`,
      { decision, review_notes: `Supervisor authorization (${session?.actorId}).` },
      `Suggestion ${decision}.`,
    );

  const sum = (pick: (d: DepartmentAnalyticsItem) => number) =>
    departments.reduce((total, d) => total + pick(d), 0);
  const rated = departments.filter((d) => d.sla_breach_rate !== null);
  const ratedCases = rated.reduce((total, d) => total + d.historical_resolved_sample_size, 0);
  const lateBefore =
    ratedCases > 0
      ? rated.reduce(
          (total, d) => total + (d.sla_breach_rate ?? 0) * d.historical_resolved_sample_size,
          0,
        ) / ratedCases
      : null;
  const highestRate = Math.max(0.01, ...rated.map((d) => d.sla_breach_rate ?? 0));
  const shownRecs = allRecs ? recs : recs.slice(0, 8);
  const pending = recs.filter((rec) => rec.status === "pending_review");
  const lastFailure = ops?.telemetry.recent_failures.at(-1);

  return (
    <AppShell
      allowedRoles={["supervisor", "admin"]}
      title="Departments"
      subtitle="Who has the most work, who finishes late, and what needs your decision."
    >
      {error && (
        <Notice tone="error" onRetry={ops ? undefined : () => void loadSupervisorData()}>
          {error}
        </Notice>
      )}
      {notice && <Notice tone="success">{notice}</Notice>}
      <PendingResolutionReviews />
      {session && <FlaggedLocations token={session.accessToken} onUnauthorized={logout} />}

      {!ops || !drift ? (
        !error && (
          <>
            <KpiSkeleton count={4} />
            <ListSkeleton rows={6} label="Loading departments" />
          </>
        )
      ) : (
        <>
          <KpiRow
            label="Key figures"
            items={[
              { label: "Open now", value: sum((d) => d.open_complaints), note: "Complaints in all departments you see" },
              {
                label: "Overdue now",
                value: sum((d) => d.overdue_complaints),
                note: "Open past the target time",
                alarm: sum((d) => d.overdue_complaints) > 0,
                link: { href: "/dashboard/complaints?target=overdue", label: "See overdue" },
              },
              ...(SHOW_PRACTICE_DATA
                ? [
                    {
                      label: "Finished late before",
                      value: lateBefore === null ? "None" : `${Math.round(lateBefore * 100)}%`,
                      note: `Share of ${ratedCases} finished past cases. Synthetic data`,
                    },
                  ]
                : []),
              {
                label: "Suggestions waiting",
                value: pending.length,
                note: "The system asks, you decide",
                link: { href: "#suggestions", label: "Decide" },
              },
            ]}
          />

          <section>
            <SectionTitle>Work and late cases</SectionTitle>
            {SHOW_PRACTICE_DATA && <p className="mt-1.5 max-w-[75ch] text-[14px] leading-6 text-iron">
              Blue bars are above the average of all departments. Departments with few finished cases
              are not compared.
            </p>}
            <div className="mt-4 overflow-x-auto" tabIndex={0} role="region" aria-label="Departments">
              <table className="data-table min-w-[1000px]">
                <thead>
                  <tr>
                    <th scope="col">Department</th>
                    <th scope="col">Open</th>
                    <th scope="col">Overdue</th>
                    {SHOW_PRACTICE_DATA && (
                      <>
                        <th scope="col">Usual time to fix</th>
                        <th scope="col" className="w-[28%]">
                          Finished late before
                        </th>
                        <th scope="col">Workload risk</th>
                      </>
                    )}
                  </tr>
                </thead>
                <tbody>
                  {departments.map((d) => (
                    <tr key={d.department_code}>
                      <th scope="row">
                        {d.department_name || departmentName(d.department_code)}
                      </th>
                      <td className="tabular-nums">{d.open_complaints}</td>
                      <td
                        className={`tabular-nums ${d.overdue_complaints > 0 ? "font-semibold text-danger" : ""}`}
                      >
                        {d.overdue_complaints}
                      </td>
                      {SHOW_PRACTICE_DATA && <><td className="tabular-nums">
                        {d.median_resolution_days === null
                          ? "Not known"
                          : `${d.median_resolution_days.toFixed(1)} days`}
                      </td>
                      <td>
                        {d.sla_breach_rate === null || !d.ranking_eligible ? (
                          <span className="text-iron">Too few finished cases to compare</span>
                        ) : (
                          <span className="flex items-center gap-3 tabular-nums">
                            <span
                              aria-hidden
                              className={`h-2 rounded-r-[4px] ${
                                d.sla_breach_rate > (lateBefore ?? 0) ? "bg-brand" : "bg-brand-300"
                              }`}
                              style={{ width: `${(d.sla_breach_rate / highestRate) * 70}%` }}
                            />
                            {Math.round(d.sla_breach_rate * 100)}%
                          </span>
                        )}
                      </td>
                      <td>
                        <RiskBadge value={d.predicted_workload_risk} />
                      </td></>}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <div className="grid gap-x-12 gap-y-10 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
            <div className="space-y-10">
              <section id="suggestions" className="scroll-mt-24">
                <SectionTitle
                  action={
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() =>
                        void runAction("/recommendations/refresh", undefined, "Checked all open complaints again.")
                      }
                      className="text-link min-h-11 cursor-pointer font-medium"
                    >
                      Check again
                    </button>
                  }
                >
                  Suggestions
                </SectionTitle>
                {recs.length === 0 ? (
                  <p className="mt-3 max-w-[60ch] text-[15px] leading-6 text-iron">
                    No suggestions. The system adds one when it sees a likely delay or a repeat problem.
                  </p>
                ) : (
                  <>
                  <ul className="mt-2 divide-y divide-brand-100">
                    {shownRecs.map((rec) => (
                      <li key={rec.recommendation_id} className="py-5 text-[14px] leading-6">
                        <h3 className="text-[16px] font-semibold">{rec.title}</h3>
                        <p className="mt-1 text-iron">{rec.reason}</p>
                        <p className="mt-1">
                          Risk: <RiskBadge value={rec.risk_level} />
                        </p>
                        {rec.status === "pending_review" ? (
                          <div className="mt-3 flex flex-wrap gap-3">
                            <button
                              type="button"
                              disabled={submitting}
                              onClick={() => void decide(rec.recommendation_id, "approved")}
                              className="btn btn-primary"
                            >
                              Approve
                            </button>
                            <button
                              type="button"
                              disabled={submitting}
                              onClick={() => void decide(rec.recommendation_id, "rejected")}
                              className="btn btn-ghost"
                            >
                              Reject
                            </button>
                          </div>
                        ) : (
                          <p className="mt-1 font-semibold">{humanize(rec.status)}</p>
                        )}
                      </li>
                    ))}
                  </ul>
                  {shownRecs.length < recs.length && (
                    <button type="button" onClick={() => setAllRecs(true)} className="btn btn-ghost">
                      Show all {recs.length}
                    </button>
                  )}
                  </>
                )}
              </section>

              {session?.role === "supervisor" && (<section>
                <SectionTitle
                  action={
                    <Link href="/dashboard/complaints" className="text-link py-1 font-medium">
                      See all complaints
                    </Link>
                  }
                >
                  Move work
                </SectionTitle>
                {queueItems.length === 0 ? (
                  <p className="mt-3 text-[15px] text-iron">No complaints to move.</p>
                ) : (
                  <div className="mt-3 divide-y divide-brand-200 border-y border-brand-200">
                    {queueItems.slice(0, 8).map((item) => {
                      const id = item.complaint_id;
                      const draft = assignInputs[id] || {
                        dept: item.assigned_department_code || "",
                        officer: item.assigned_officer_id || "",
                      };
                      const edit = (change: Partial<typeof draft>) =>
                        setAssignInputs((prev) => ({ ...prev, [id]: { ...draft, ...change } }));
                      return (
                        <Disclosure
                          key={id}
                          group="move-work"
                          title={`${categoryName(item.category_code, item.category_label)}, ${
                            departmentName(item.assigned_department_code) ?? "no department"
                          }`}
                        >
                          <p className="mb-4 flex flex-wrap items-center gap-x-5 gap-y-1 text-[14px]">
                            <Link
                              href={`/dashboard/complaints/${id}`}
                              className="text-link font-medium tabular-nums"
                            >
                              {id}
                            </Link>
                            <StatusBadge value={item.status} />
                            <span className="text-iron">
                              Officer: {item.assigned_officer_id || "nobody yet"}
                            </span>
                          </p>
                          <form
                            className="grid items-end gap-4 sm:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)_auto]"
                            onSubmit={(e) => {
                              e.preventDefault();
                              void runAction(
                                `/complaints/${id}/assign`,
                                {
                                  department_code: draft.dept,
                                  officer_id: draft.officer.trim() || null,
                                  reason: `Supervisor assignment by ${session?.actorId}`,
                                },
                                `${id} was assigned.`,
                              );
                            }}
                          >
                            <Field id={`dept-${id}`} label="Department">
                              <MasterSelect
                                id={`dept-${id}`}
                                required
                                empty="Choose a department"
                                options={departmentList.map((d) => [d.department_code, d.department_name])}
                                value={draft.dept}
                                onChange={(dept) => edit({ dept })}
                              />
                            </Field>
                            <Field id={`officer-${id}`} label="Officer ID (optional)">
                              <input
                                id={`officer-${id}`}
                                type="text"
                                value={draft.officer}
                                onChange={(e) => edit({ officer: e.target.value })}
                                className="input"
                              />
                            </Field>
                            <button type="submit" disabled={submitting} className="btn btn-primary">
                              Assign
                            </button>
                          </form>
                        </Disclosure>
                      );
                    })}
                  </div>
                )}
              </section>)}
            </div>

            <div className="space-y-10">
              <section className="panel">
                <SectionTitle>Is the system working</SectionTitle>
                <ul className="mt-4 space-y-4 text-[15px] leading-6">
                  <Check
                    name="Database"
                    state={ops.database_status === "healthy" || ops.database_status === "ok" ? "good" : "bad"}
                  >
                    {ops.database_status === "healthy" || ops.database_status === "ok" ? "Working" : humanize(ops.database_status)}
                  </Check>
                  <Check name="Background worker" state={ops.telemetry.worker_stale ? "bad" : "good"}>
                    {ops.telemetry.worker_last_heartbeat
                      ? `${ops.telemetry.worker_stale ? "Stopped. Last seen" : "Running. Last seen"} ${formatDateTime(ops.telemetry.worker_last_heartbeat)}`
                      : "Never started"}
                  </Check>
                  <Check
                    name="Alerts not delivered"
                    state={ops.failed_notifications_persisted + ops.failed_webhooks_persisted > 0 ? "bad" : "good"}
                  >
                    {plural(ops.failed_notifications_persisted, "alert")},{" "}
                    {plural(ops.failed_webhooks_persisted, "message")} to other systems
                  </Check>
                  <Check
                    name="WhatsApp"
                    state={ops.whatsapp_provider === "cloud_api" && ops.whatsapp_configured ? "good" : "note"}
                  >
                    {ops.whatsapp_provider === "cloud_api" && ops.whatsapp_configured
                      ? "Connected"
                      : "Practice mode. No real messages are sent"}
                  </Check>
                  <Check name="Phone calls" state={ops.voice_configured && ops.sms_configured ? "good" : "note"}>
                    {!ops.voice_configured
                      ? "Not connected"
                      : ops.sms_configured
                        ? "Connected"
                        : "Connected, but callers get no SMS"}
                  </Check>
                  <Check name="AI model" state={ops.ai_provider === "mock" ? "note" : "good"}>
                    {ops.ai_provider === "mock"
                      ? "Practice mode. No real model is connected"
                      : humanize(ops.ai_provider)}
                  </Check>
                  <Check
                    name="Accuracy of late estimates"
                    state={!drift.sufficient_samples ? "note" : drift.overall_status === "stable" ? "good" : "bad"}
                  >
                    {drift.sufficient_samples
                      ? humanize(drift.overall_status)
                      : `Not enough estimates to check yet (${drift.sample_count} of ${drift.minimum_required_samples})`}
                  </Check>
                </ul>
                {lastFailure && (
                  <p className="mt-4 text-[14px] text-danger">
                    {plural(ops.telemetry.recent_failures.length, "recent failure")}, latest:{" "}
                    {humanize(lastFailure.error_code || "unknown")}
                  </p>
                )}
                {drift.feature_reports.length > 0 && (
                  <div className="mt-5 border-y border-brand-100">
                    <Disclosure title="Details of the estimate check">
                      <p className="text-[14px] text-iron">{drift.note}</p>
                      <dl className="mt-3 space-y-1.5 text-[14px]">
                        {drift.feature_reports.map((fr) => (
                          <div key={fr.feature_name} className="flex justify-between gap-4">
                            <dt>{humanize(fr.feature_name)}</dt>
                            <dd className="tabular-nums">
                              {fr.psi !== null ? `Change index ${fr.psi.toFixed(3)}` : humanize(fr.status)}
                            </dd>
                          </div>
                        ))}
                      </dl>
                    </Disclosure>
                  </div>
                )}
              </section>

              <section className="panel">
                <SectionTitle>Rising problems</SectionTitle>
                {trends.length === 0 ? (
                  <p className="mt-3 text-[15px] leading-6 text-iron">
                    No problem is rising, or there are too few complaints to tell.
                  </p>
                ) : (
                  <ul className="mt-2 divide-y divide-brand-100 text-[14px] leading-6">
                    {trends.slice(0, 5).map((t) => (
                      <li key={`${t.trend_type}-${t.subject_key}`} className="py-4">
                        <h3 className="text-[15px] font-semibold">
                          {categoryName(t.category_code)}
                          {t.locality && `, ${t.locality}`}
                        </h3>
                        <p className="mt-0.5 text-iron">
                          {t.recent_count} reports in the last {t.window_days} days, {t.previous_count} in the {t.window_days}{" "}
                          days before.
                          {t.post_resolution_repeat_count > 0 &&
                            ` ${t.post_resolution_repeat_count} came back after a fix.`}
                        </p>
                        {t.recent_episode_count !== undefined && (
                          <p className="text-iron">
                            {t.recent_episode_count} distinct incidents, {t.previous_episode_count ?? 0} in the previous period.
                          </p>
                        )}
                        {t.preventive_inspection && <p className="mt-1">{t.preventive_inspection}</p>}
                        {!!t.episodes?.length && (
                          <Disclosure title={`Cases behind this (${t.episodes.length})`}>
                            <ul className="space-y-2">
                              {t.episodes.map((e) => (
                                <li key={e.reference}>
                                  <span className="font-medium">{formatDate(e.reported_at)}</span>
                                  {e.place && `, ${e.place}`}
                                  {`. ${plural(e.report_count, "report")}: `}
                                  {e.case_ids.map((id, i) => (
                                    <React.Fragment key={id}>
                                      {i > 0 && ", "}
                                      {id.startsWith("HF-") ? (
                                        <Link className="text-link" href={`/dashboard/complaints/${id}`}>{id}</Link>
                                      ) : id}
                                    </React.Fragment>
                                  ))}
                                  {e.repaired_at ? `. Repaired ${formatDate(e.repaired_at)}.` : ". No confirmed repair."}
                                </li>
                              ))}
                            </ul>
                          </Disclosure>
                        )}
                        {t.limitations.map((line) => (
                          <p key={line} className="mt-1 text-[13px] text-iron">{line}</p>
                        ))}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          </div>
        </>
      )}
    </AppShell>
  );
}

const CHECK_ICON = {
  good: [CheckCircle2, "text-ok"],
  bad: [TriangleAlert, "text-danger"],
  note: [Info, "text-iron"],
} as const;

function Check({
  name,
  state,
  children,
}: {
  name: string;
  state: keyof typeof CHECK_ICON;
  children: React.ReactNode;
}) {
  const [Icon, tone] = CHECK_ICON[state];
  return (
    <li className="flex gap-3">
      <Icon aria-hidden className={`mt-0.5 size-5 shrink-0 ${tone}`} />
      <span>
        <span className="font-semibold">{name}</span>
        <span className={`block ${state === "bad" ? "text-danger" : "text-iron"}`}>{children}</span>
      </span>
    </li>
  );
}
