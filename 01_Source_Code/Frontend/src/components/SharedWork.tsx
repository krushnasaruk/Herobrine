"use client";

import { useState } from "react";
import { TaskCard } from "@/components/TaskCard";
import { Notice } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, plural } from "@/lib/format";
import { useMasterLists } from "@/lib/masterLists";
import { inWorkOrder, taskStage } from "@/lib/tasks";
import type { DepartmentPlan, WorkOrderItem } from "@/lib/types";

/** The linked tasks of one case, in the order in which the departments can work. */
export function SharedWork({
  orders,
  readOnly = false,
  onChanged,
}: {
  orders: WorkOrderItem[];
  readOnly?: boolean;
  onChanged: () => Promise<void>;
}) {
  const { departmentName } = useMasterLists();
  if (orders.length === 0) return null;
  const steps = inWorkOrder(orders);
  const byId = new Map(orders.map((o) => [o.work_order_id, o]));
  const count = (...stages: string[]) => orders.filter((o) => stages.includes(taskStage(o))).length;
  const done = count("done");
  return (
    <div className="space-y-4">
      <div>
        <p className="text-[14px] text-iron">
          {[
            `${done} of ${plural(orders.length, "task")} done`,
            count("ready", "working") > 0 && `${count("ready", "working")} can go on now`,
            count("waits") > 0 && `${count("waits")} must wait`,
            count("stopped") > 0 && `${count("stopped")} stopped`,
          ]
            .filter(Boolean)
            .join(", ")}
        </p>
        <div aria-hidden className="mt-2 h-1.5 overflow-hidden rounded-full bg-brand-100">
          <div className="h-full bg-ok" style={{ width: `${(100 * done) / orders.length}%` }} />
        </div>
      </div>
      <ol className="space-y-6">
        {steps.map((order, i) => (
          <li key={order.work_order_id} className="relative grid grid-cols-[32px_minmax(0,1fr)] gap-x-4">
            {i < steps.length - 1 && (
              <span aria-hidden className="absolute top-9 bottom-[-22px] left-[15.5px] w-px bg-brand-200" />
            )}
            <span className="flex size-8 items-center justify-center rounded-full bg-brand-pale text-[14px] font-semibold text-brand">
              {i + 1}
            </span>
            <TaskCard
              order={order}
              readOnly={readOnly}
              waitsFor={(order.task_state?.blocked_by ?? []).map(
                (id) => departmentName(byId.get(id)?.department_code) ?? "an earlier task",
              )}
              onChanged={onChanged}
            />
          </li>
        ))}
      </ol>
    </div>
  );
}

/** Reads the complaint, shows which departments it needs, and creates the linked tasks. */
export function SplitWork({ complaintId, onApplied }: { complaintId: string; onApplied: () => Promise<void> }) {
  const { session, logout } = useAuth();
  const { departmentName } = useMasterLists();
  const [plan, setPlan] = useState<DepartmentPlan | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const path = `/staff/complaints/${encodeURIComponent(complaintId)}/department-plan`;
  const options = { token: session?.accessToken, onUnauthorized: logout };

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "That did not work. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4 rounded-panel bg-brand-pale p-5 text-[14px] leading-6">
      <div>
        <h3 className="text-[16px] font-semibold">Does this need several departments?</h3>
        <p className="mt-1">
          The system reads the complaint and suggests one task for each department. The rules choose the
          departments and dates. Nothing starts until you agree.
        </p>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {!plan ? (
        <button
          type="button"
          disabled={busy}
          onClick={() => void run(async () => setPlan(await apiFetch<DepartmentPlan>(path, options)))}
          className="btn btn-primary"
        >
          {busy ? "Reading the complaint" : "Suggest departments"}
        </button>
      ) : (
        <>
          <ol className="space-y-3">
            {plan.tasks.map((task) => (
              <li key={task.department_code} className="rounded-control border border-brand-200 bg-white p-4">
                <p className="font-semibold">{task.department_name}</p>
                <p>{task.title}</p>
                {task.quotes.map((quote) => (
                  <p key={quote} className="text-iron">
                    Citizen: “{quote}”
                  </p>
                ))}
                <p className="text-iron">
                  {task.after.length > 0
                    ? `Waits for ${task.after.map((code) => departmentName(code)).join(", ")}`
                    : "Can start now"}
                  , until {formatDate(task.due_at)}
                  {task.requires_photo && ", photo with its place needed"}
                </p>
              </li>
            ))}
          </ol>
          {plan.protected.length > 0 && (
            <p className="font-medium text-danger">
              Only a person may assign this part: {plan.protected.join(", ")}. Create that task yourself below.
            </p>
          )}
          {plan.tasks.length > 1 ? (
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  await apiFetch(path, { ...options, method: "POST" });
                  setPlan(null);
                  await onApplied();
                })
              }
              className="btn btn-primary"
            >
              {busy ? "Creating the tasks" : `Create ${plan.tasks.length} linked tasks`}
            </button>
          ) : (
            <p>One department is enough for this complaint.</p>
          )}
        </>
      )}
    </div>
  );
}
