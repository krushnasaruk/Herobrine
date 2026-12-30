"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { StatusBadge } from "@/components/StatusBadge";
import { ListSkeleton, Notice, PillGroup } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, plural } from "@/lib/format";
import { useMasterLists } from "@/lib/masterLists";
import type { WorkspaceCase } from "@/lib/types";
import { stageOf, STAGES, type Stage } from "@/lib/workspace";

const EMPTY: Record<Stage, string> = {
  start: "Nothing to start. New complaints appear here.",
  progress: "No case is in progress.",
  check: "No fix is waiting for a supervisor.",
  citizen: "No case is waiting for the citizen.",
  solved: "No solved cases yet.",
};
const NEXT: Record<Stage, string> = {
  start: "Start",
  progress: "Continue",
  check: "See the proof",
  citizen: "See the case",
  solved: "See the case",
};

export default function WorkspacePage() {
  const { session, logout, eventSeq } = useAuth();
  const { categoryName, departmentName } = useMasterLists();
  const [cases, setCases] = useState<WorkspaceCase[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<Stage | null>(null);

  const load = useCallback(async () => {
    if (!session?.accessToken) return;
    try {
      setCases(
        await apiFetch<WorkspaceCase[]>("/staff/workspace", {
          token: session.accessToken,
          onUnauthorized: logout,
          onCached: setCases,
        }),
      );
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not load your cases. Please try again.");
    }
  }, [session?.accessToken, logout]);

  useEffect(() => {
    void load();
  }, [load, eventSeq]);

  const mine = (c: WorkspaceCase) => c.assigned_officer_id === session?.actorId;
  const count = (s: Stage) => cases?.filter((c) => stageOf(c) === s).length ?? 0;
  // A supervisor's first work is to check what officers sent.
  const reviewer = session?.role === "supervisor";
  const stage = chosen ?? (reviewer && count("check") > 0 ? "check" : "start");
  const shown = (cases ?? [])
    .filter((c) => stageOf(c) === stage)
    .sort((a, b) => Number(mine(b)) - Number(mine(a)));

  return (
    <AppShell
      allowedRoles={["officer", "supervisor"]}
      title="Workspace"
      subtitle="Start a case, solve it, add your proof and send it. The citizen gets a message when the fix is approved."
      lead={
        cases && (
          <div className="flex">
            <PillGroup
              label="Step of the work"
              options={STAGES.map(([key, name]) => [key, `${name} (${count(key)})`] as const)}
              value={stage}
              onChange={setChosen}
            />
          </div>
        )
      }
    >
      {error && (
        <Notice tone="error" onRetry={() => void load()}>
          {error}
        </Notice>
      )}
      {!cases ? (
        !error && <ListSkeleton rows={6} label="Loading your cases" />
      ) : shown.length === 0 ? (
        <p className="text-[16px] text-iron">{EMPTY[stage]}</p>
      ) : (
        <ul className="divide-y divide-brand-100">
          {shown.map((c) => (
            <li
              key={c.complaint_id}
              className="grid items-center gap-x-10 gap-y-3 py-5 first:pt-0 md:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)_auto]"
            >
              <div className="min-w-0">
                <h2 className="text-[17px] leading-6 font-semibold tracking-[-0.015em]">
                  {categoryName(c.category_code, c.category_label)}
                </h2>
                <p className="mt-0.5 text-[15px] leading-6 break-words">{c.location}</p>
                <p className="mt-0.5 text-[14px] text-iron">
                  {c.complaint_id}, sent {formatDate(c.created_at)}
                  {!session?.departmentCode &&
                    c.assigned_department_code &&
                    `, ${departmentName(c.assigned_department_code)}`}
                </p>
              </div>
              <div className="text-[14px] leading-6">
                <StatusBadge value={c.status} />
                <p className="text-iron">
                  {mine(c)
                    ? "Your case"
                    : c.assigned_officer_id
                      ? `With ${c.assigned_officer_id}`
                      : "Nobody has it yet"}
                  {c.evidence_count > 0 && `, ${plural(c.evidence_count, "proof file")}`}
                </p>
                {c.review === "changes_requested" && stage === "progress" && (
                  <p className="font-medium text-danger">The supervisor asked for changes</p>
                )}
                {(c.is_already_overdue || c.urgency === "urgent") && stage !== "solved" && (
                  <p className="font-medium text-danger">
                    {c.is_already_overdue ? "Past the target date" : "Urgent"}
                  </p>
                )}
              </div>
              <Link
                href={`/dashboard/workspace/${c.complaint_id}`}
                className={`btn justify-self-start ${stage === "start" || stage === "progress" ? "btn-primary" : "btn-ghost"}`}
              >
                {NEXT[stage]}
                <span className="sr-only"> {c.complaint_id}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </AppShell>
  );
}
