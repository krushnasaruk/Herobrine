"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { TaskCard } from "@/components/TaskCard";
import { ListSkeleton, Notice, PillGroup } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useMasterLists } from "@/lib/masterLists";
import { taskStage, type TaskStage } from "@/lib/tasks";
import type { StaffTask } from "@/lib/types";

const GROUPS: ReadonlyArray<readonly [string, string, TaskStage[], string]> = [
  ["now", "Can go on now", ["ready", "working"], "No task can start now."],
  ["waits", "Must wait", ["waits"], "No task waits for another department."],
  ["stopped", "Stopped", ["stopped"], "No task went in a circle."],
];

export default function TasksPage() {
  const { session, logout, eventSeq } = useAuth();
  const { departmentName } = useMasterLists();
  const [tasks, setTasks] = useState<StaffTask[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!session?.accessToken) return;
    try {
      setTasks(
        await apiFetch<StaffTask[]>("/staff/tasks", {
          token: session.accessToken,
          onUnauthorized: logout,
          onCached: setTasks,
        }),
      );
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not load the tasks. Please try again.");
    }
  }, [session?.accessToken, logout]);

  useEffect(() => {
    void load();
  }, [load, eventSeq]);

  const inGroup = (key: string) => {
    const stages = GROUPS.find(([k]) => k === key)?.[2] ?? [];
    return (tasks ?? []).filter((t) => stages.includes(taskStage(t.order)));
  };
  // A stopped task needs a supervisor before anything else.
  const group = chosen ?? (session?.role === "supervisor" && inGroup("stopped").length > 0 ? "stopped" : "now");
  const shown = inGroup(group);

  return (
    <AppShell
      allowedRoles={["officer", "supervisor"]}
      title="Tasks"
      subtitle="Parts of complaints that your department repairs, also when another department leads the case."
      lead={
        tasks && (
          <div className="flex">
            <PillGroup
              label="Which tasks"
              options={GROUPS.map(([key, name]) => [key, `${name} (${inGroup(key).length})`] as const)}
              value={group}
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
      {!tasks ? (
        !error && <ListSkeleton rows={5} label="Loading the tasks" />
      ) : shown.length === 0 ? (
        <p className="text-[16px] text-iron">{GROUPS.find(([k]) => k === group)?.[3]}</p>
      ) : (
        <ul className="grid gap-4 xl:grid-cols-2">
          {shown.map((t) => (
            <li key={t.order.work_order_id} className="panel">
              <TaskCard order={t.order} waitsFor={t.waits_for} onChanged={load}>
                <p>{t.location}</p>
                <p className="text-iron">
                  {t.may_open_case ? (
                    <Link href={`/dashboard/complaints/${t.order.complaint_id}`} className="text-link">
                      {t.order.complaint_id}
                    </Link>
                  ) : (
                    t.order.complaint_id
                  )}
                  {t.case_department_code &&
                    t.case_department_code !== t.order.department_code &&
                    `, led by ${departmentName(t.case_department_code)}`}
                </p>
                <p className="mt-1 whitespace-pre-wrap">{t.order.instructions}</p>
              </TaskCard>
            </li>
          ))}
        </ul>
      )}
    </AppShell>
  );
}
