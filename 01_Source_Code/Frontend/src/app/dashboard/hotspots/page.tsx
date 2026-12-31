"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { MapPin, UserSearch, Wrench } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { TaskBadge } from "@/components/TaskCard";
import { ListSkeleton, Notice } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, plural } from "@/lib/format";
import { useMasterLists } from "@/lib/masterLists";
import { taskStage } from "@/lib/tasks";
import type { WorkOrderItem } from "@/lib/types";

interface Hotspot {
  trend: {
    subject_key: string;
    category_code: string;
    locality: string | null;
    window_days: number;
    post_resolution_repeat_count: number;
    limitations: string[];
    episodes: Array<{
      reference: string;
      case_ids: string[];
      report_count: number;
      place: string | null;
      reported_at: string;
      repaired_at: string | null;
    }>;
  };
  complaint_id: string | null;
  may_send: boolean;
  inspection: WorkOrderItem | null;
}

export default function HotspotsPage() {
  const { session, logout, eventSeq } = useAuth();
  const { categoryName, departmentName } = useMasterLists();
  const [spots, setSpots] = useState<Hotspot[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [sending, setSending] = useState<string | null>(null);
  const token = session?.accessToken;

  const load = useCallback(async () => {
    if (!token) return;
    try {
      setSpots(await apiFetch<Hotspot[]>("/staff/hotspots", { token, onUnauthorized: logout, onCached: setSpots }));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not load the hotspots. Please try again.");
    }
  }, [token, logout]);

  useEffect(() => {
    void load();
  }, [load, eventSeq]);

  const sendOfficer = async (spot: Hotspot) => {
    if (sending) return;
    setSending(spot.trend.subject_key);
    setError(null);
    setNotice(null);
    try {
      const { inspection } = await apiFetch<Hotspot>("/staff/hotspots/inspections", {
        method: "POST",
        token,
        body: { subject_key: spot.trend.subject_key },
        onUnauthorized: logout,
      });
      setNotice(
        inspection?.assigned_officer_id
          ? `${inspection.assigned_officer_id} was told to visit ${spot.trend.locality ?? "the place"}.`
          : "The visit is planned. The department must still name an officer.",
      );
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The officer was not sent. Please try again.");
    } finally {
      setSending(null);
    }
  };

  return (
    <AppShell
      allowedRoles={["officer", "supervisor"]}
      title="Hotspots"
      subtitle="Places where the same problem was reported again after a confirmed repair. Send an inspection officer to find out why."
    >
      {error && (
        <Notice tone="error" onRetry={() => void load()}>
          {error}
        </Notice>
      )}
      {notice && <Notice tone="success">{notice}</Notice>}
      {!spots ? (
        !error && <ListSkeleton rows={4} label="Loading the hotspots" />
      ) : spots.length === 0 ? (
        <p className="text-[16px] text-iron">No problem came back after a confirmed repair.</p>
      ) : (
        <ul className="space-y-4">
          {spots.map((spot) => {
            const { trend, inspection } = spot;
            const visit = inspection?.task_state;
            return (
              <li key={trend.subject_key} className="panel grid gap-x-12 gap-y-6 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
                <div className="min-w-0">
                  <h2 className="text-[20px] leading-7 font-semibold tracking-[-0.02em]">
                    {categoryName(trend.category_code)}
                  </h2>
                  <p className="mt-0.5 flex items-center gap-1.5 text-[15px]">
                    <MapPin aria-hidden className="size-4 shrink-0 text-brand" />
                    {trend.locality ?? "Place not confirmed"}
                  </p>
                  <p className="mt-1 text-[14px] text-iron">
                    Came back {plural(trend.post_resolution_repeat_count, "time")} after a repair in{" "}
                    {trend.window_days} days
                  </p>
                  <ol className="mt-5">
                    {[...trend.episodes]
                      .sort((a, b) => a.reported_at.localeCompare(b.reported_at))
                      .map((e) => (
                        <li key={e.reference} className="relative border-l border-brand-200 pb-5 pl-6 text-[15px] leading-6 last:pb-0">
                          <span aria-hidden className="absolute top-2 -left-[5px] size-[9px] rounded-full bg-danger" />
                          <p>
                            <span className="font-semibold">{formatDate(e.reported_at)}</span>,{" "}
                            {plural(e.report_count, "report")}
                            {e.place && `, ${e.place}`}
                          </p>
                          <p className="text-[14px]">
                            {e.case_ids.map((id, i) => (
                              <React.Fragment key={id}>
                                {i > 0 && ", "}
                                {id.startsWith("HF-") ? (
                                  <Link href={`/dashboard/complaints/${id}`} className="text-link">
                                    {id}
                                  </Link>
                                ) : (
                                  id
                                )}
                              </React.Fragment>
                            ))}
                          </p>
                          <p className="flex items-center gap-1.5 text-[14px] text-iron">
                            <Wrench aria-hidden className={`size-3.5 ${e.repaired_at ? "text-ok" : ""}`} />
                            {e.repaired_at ? `Repaired ${formatDate(e.repaired_at)}` : "No confirmed repair yet"}
                          </p>
                        </li>
                      ))}
                  </ol>
                </div>
                <div className="space-y-4 text-[15px] leading-6">
                  {inspection ? (
                    <div className="rounded-panel bg-brand-pale p-5">
                      <h3 className="flex items-center gap-2 font-semibold">
                        <UserSearch aria-hidden className="size-5 text-brand" />
                        Inspection officer sent
                      </h3>
                      <p className="mt-2">
                        {inspection.assigned_officer_id ?? "No officer yet"}, {departmentName(inspection.department_code)}
                      </p>
                      {visit?.due_at && <p>Visit until {formatDate(visit.due_at)}</p>}
                      <p className="mt-1">
                        <TaskBadge stage={taskStage(inspection)} />
                      </p>
                      <p className="mt-2">
                        <Link href="/dashboard/tasks" className="text-link py-1">
                          Open the tasks
                        </Link>
                      </p>
                    </div>
                  ) : session?.role === "supervisor" && spot.may_send ? (
                    <button
                      type="button"
                      disabled={sending !== null}
                      onClick={() => void sendOfficer(spot)}
                      className="btn btn-primary"
                    >
                      {sending === trend.subject_key ? "Sending" : "Send an inspection officer"}
                    </button>
                  ) : (
                    <p className="text-iron">
                      {spot.may_send ? "A supervisor can send an inspection officer." : "None of these cases is yours to manage."}
                    </p>
                  )}
                  <div>
                    <h3 className="font-semibold">What we do not know</h3>
                    <ul className="mt-1 list-disc space-y-1 pl-5 text-[14px] text-iron">
                      {(trend.limitations.length > 0
                        ? trend.limitations
                        : ["The reports show a pattern. They do not prove its cause."]
                      ).map((line) => (
                        <li key={line}>{line}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </AppShell>
  );
}
