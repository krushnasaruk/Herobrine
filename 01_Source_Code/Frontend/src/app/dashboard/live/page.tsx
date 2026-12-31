"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { LiveVersion, RuleChanges } from "@/components/LiveRulesView";
import { ListSkeleton, Notice, SectionTitle } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDateTime, humanize } from "@/lib/format";
import { useMasterLists } from "@/lib/masterLists";
import { useLiveRules } from "@/lib/useLiveRules";

interface LiveEvent {
  extension: number;
  action: string;
  complaint_id: string | null;
  detail: string | null;
  actor_type: string;
  at: string;
}

const EXTENSIONS: Array<{ title: string; rule: string }> = [
  { title: "Rules change while it runs", rule: "Open complaints keep their number and first date. Only missing answers are asked." },
  { title: "Hidden orders have no effect", rule: "An order inside a complaint is ignored and recorded. The real problem is kept." },
  { title: "Several departments, one order", rule: "Each part waits for the part before it. A circle is stopped for a supervisor." },
  { title: "Proof with a place", rule: "A photo without place or time is asked for again. Doubts go to a person." },
  { title: "Silent citizens", rule: "The citizen is reminded. Silence never counts as a yes." },
  { title: "Problems that return", rule: "The pattern is shown with its cases. A supervisor sends an inspection officer." },
  { title: "Missed deadlines", rule: "The case goes one level up, gets a new deadline, and the citizen is told." },
];
const ACTION: Record<string, string> = {
  runtime_policy_activated: "New rules are in force",
  runtime_policy_case_reconciled: "Case moved to the new rules",
  untrusted_instruction_ignored: "Hidden order ignored",
  work_order_dispatched: "Task sent to a department",
  transfer: "Task passed on",
  settle: "Supervisor decided the owner",
  policy_reroute: "Task moved by the new rules",
  complaint_transfer_loop_stopped: "Circle stopped, supervisor told",
  task_proof_added: "Photo with its place received",
  resolution_proof_requested_again: "Better proof asked for",
  resolution_review_policy_accepted: "Proof passed every check",
  citizen_reminder_scheduled: "Citizen reminded",
  hotspot_inspection_sent: "Inspection officer sent",
  complaint_escalation_advanced: "Moved one level up, new deadline",
};

export default function LivePage() {
  const { session, logout, eventSeq } = useAuth();
  const { departments } = useMasterLists();
  const live = useLiveRules();
  const [events, setEvents] = useState<LiveEvent[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const token = session?.accessToken;
  const version = live.rules?.version;

  const load = useCallback(async () => {
    if (!token) return;
    try {
      setEvents(
        await apiFetch<LiveEvent[]>("/staff/live-activity?limit=100", {
          token,
          onUnauthorized: logout,
          onCached: setEvents,
        }),
      );
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not load the activity. Please try again.");
    }
  }, [token, logout]);

  useEffect(() => {
    void load();
    // The stream of changes can be interrupted, so the page also asks by itself.
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, 15_000);
    return () => clearInterval(timer);
  }, [load, eventSeq, version]);

  // A task step is written as "d001 > d002: reason".
  const words = (event: LiveEvent) =>
    (event.detail ?? "").replace(/\bd\d{3}\b/gi, (code) =>
      departments.find((d) => d.department_code === code.toLowerCase())?.department_name ?? code,
    ).replace(" > ", " to ");

  return (
    <AppShell
      allowedRoles={["officer", "supervisor", "admin", "authority_head", "collector"]}
      title="Live"
      subtitle="The rules in force and what the seven extensions just did. The page follows every change by itself."
    >
      <LiveVersion {...live} />
      {live.rules?.previous_version && (
        <section className="space-y-4">
          <SectionTitle action={<Link href="/rules" className="text-link py-1 text-[14px]">All rules in force</Link>}>
            What changed since {live.rules.previous_version}
          </SectionTitle>
          <RuleChanges rules={live.rules} />
        </section>
      )}

      {error && (
        <Notice tone="error" onRetry={() => void load()}>
          {error}
        </Notice>
      )}
      <section className="space-y-4">
        <SectionTitle>The seven extensions</SectionTitle>
        {!events ? (
          !error && <ListSkeleton rows={7} label="Loading the activity" />
        ) : (
          <ol className="divide-y divide-brand-100 border-y border-brand-100">
            {EXTENSIONS.map(({ title, rule }, i) => {
              const own = events.filter((e) => e.extension === i + 1).slice(0, 3);
              return (
                <li
                  key={title}
                  className="grid gap-x-10 gap-y-3 py-5 text-[15px] leading-6 md:grid-cols-[40px_minmax(0,1fr)_minmax(0,1.5fr)]"
                >
                  <span className="text-[28px] leading-7 font-semibold tracking-[-0.03em] text-brand">{i + 1}</span>
                  <div>
                    <h3 className="font-semibold">{title}</h3>
                    <p className="text-[14px] text-iron">{rule}</p>
                  </div>
                  {own.length === 0 ? (
                    <p className="text-iron">Nothing yet in the cases that you may see.</p>
                  ) : (
                    <ul className="space-y-2.5">
                      {own.map((e) => (
                        <li key={`${e.action}-${e.complaint_id}-${e.at}`}>
                          <span className="font-medium">{ACTION[e.action] ?? humanize(e.action)}</span>
                          {e.complaint_id && (
                            <>
                              {", "}
                              {session?.role === "officer" || session?.role === "supervisor" || session?.role === "admin" ? (
                                <Link href={`/dashboard/complaints/${e.complaint_id}`} className="text-link">
                                  {e.complaint_id}
                                </Link>
                              ) : (
                                e.complaint_id
                              )}
                            </>
                          )}
                          <span className="block text-[14px] break-words text-iron">
                            {formatDateTime(e.at)}
                            {words(e) && `. ${words(e)}`}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              );
            })}
          </ol>
        )}
      </section>
    </AppShell>
  );
}
