"use client";

import React, { useRef, useState } from "react";
import { Ban, CheckCircle2, CircleDashed, Hourglass, type LucideIcon, OctagonAlert, Wrench } from "lucide-react";
import { MasterSelect } from "@/components/MasterSelect";
import { StaffPhoto } from "@/components/StaffPhoto";
import { Disclosure, Field, Notice } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDateTime } from "@/lib/format";
import { useMasterLists } from "@/lib/masterLists";
import { placeHeaders, readPlace } from "@/lib/place";
import { taskStage, type TaskStage } from "@/lib/tasks";
import type { WorkOrderItem } from "@/lib/types";

const STAGE: Record<TaskStage, { icon: LucideIcon; tone: string; label: string }> = {
  stopped: { icon: OctagonAlert, tone: "text-danger", label: "Stopped, a supervisor decides" },
  waits: { icon: Hourglass, tone: "text-warn", label: "Waits" },
  ready: { icon: CircleDashed, tone: "text-brand", label: "Can start now" },
  working: { icon: Wrench, tone: "text-brand", label: "In progress" },
  done: { icon: CheckCircle2, tone: "text-ok", label: "Done" },
  cancelled: { icon: Ban, tone: "text-iron", label: "Cancelled" },
};
const MOVE: Record<string, string> = {
  progress: "Work reported",
  transfer: "Passed on",
  settle: "Owner decided by a supervisor",
  verify: "Checked and finished",
  add_prerequisite: "Must wait for another task",
  policy_reroute: "Moved by the new rules",
};
const MAX_BYTES = 5 * 1024 * 1024;

export function TaskBadge({ stage, waitsFor = [] }: { stage: TaskStage; waitsFor?: string[] }) {
  const { icon: Icon, tone, label } = STAGE[stage];
  return (
    <span className="inline-flex items-center gap-1.5 font-medium">
      <Icon aria-hidden className={`size-4 shrink-0 ${tone}`} />
      {stage === "waits" && waitsFor.length > 0 ? `Waits for ${waitsFor.join(", ")}` : label}
    </span>
  );
}

/** One department's part of a case, with everything the signed-in person may do about it. */
export function TaskCard({
  order,
  waitsFor,
  readOnly = false,
  onChanged,
  children,
}: {
  order: WorkOrderItem;
  waitsFor: string[];
  readOnly?: boolean;
  onChanged: () => Promise<void>;
  /** Shown under the title, for example the case and its place. */
  children?: React.ReactNode;
}) {
  const { session, logout } = useAuth();
  const { departments, departmentName } = useMasterLists();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [target, setTarget] = useState("");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const photo = useRef<HTMLInputElement>(null);

  const token = session?.accessToken;
  const state = order.task_state;
  const stage = taskStage(order);
  const path = `/staff/work-orders/${order.work_order_id}`;
  const supervisor = session?.role === "supervisor";
  const mine =
    !readOnly &&
    (session?.role === "officer" || supervisor) &&
    (!session.departmentCode || session.departmentCode === order.department_code);
  const open = stage === "ready" || stage === "working";

  const run = async (label: string, action: () => Promise<unknown>, done: string) => {
    if (busy) return;
    setBusy(label);
    setError(null);
    setNotice(null);
    try {
      await action();
      setNotice(done);
      setReason("");
      setNote("");
      setTarget("");
      await onChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "That did not work. Please try again.");
    } finally {
      setBusy(null);
    }
  };
  const change = (body: Record<string, unknown>) =>
    apiFetch<{ transfer_frozen: boolean }>(path, { method: "PATCH", token, body, onUnauthorized: logout });

  const sendPhoto = (file: File) =>
    run(
      "Sending the photo",
      async () => {
        if (file.size > MAX_BYTES) throw new Error("The photo is larger than 5 MB. Take a smaller one.");
        const headers = { "Content-Type": file.type };
        const send = (place: Record<string, string>) =>
          apiFetch(`${path}/proof/${crypto.randomUUID()}`, {
            method: "PUT",
            token,
            body: file,
            headers: { ...headers, ...place },
            onUnauthorized: logout,
          });
        // A photo may carry its own place, so a blocked location is not the end: the server decides.
        const place = await readPlace().catch(() => null);
        await send(place ? placeHeaders(place) : {});
      },
      "The photo is saved. A supervisor checks it.",
    );

  const transfer = (action: "transfer" | "settle") => (e: React.FormEvent) => {
    e.preventDefault();
    void run(
      "Saving",
      async () => {
        const next = await change({ action, department_code: target, reason: reason.trim() });
        if (action === "transfer" && next.transfer_frozen) {
          await onChanged();
          throw new Error(
            "This task was already with that department or moved too often, so it was stopped. A supervisor now decides who does it.",
          );
        }
      },
      action === "settle" ? "The owner is decided. The task can go on." : `${departmentName(target)} has this task now.`,
    );
  };

  const choose = (
    <>
      <Field id={`to-${order.work_order_id}`} label="Department">
        <MasterSelect
          id={`to-${order.work_order_id}`}
          required
          empty="Choose a department"
          options={departments
            .filter((d) => stage === "stopped" || d.department_code !== order.department_code)
            .map((d) => [d.department_code, d.department_name])}
          value={target}
          onChange={setTarget}
        />
      </Field>
      <Field id={`why-${order.work_order_id}`} label="Why?" hint="The other department reads this.">
        <input
          id={`why-${order.work_order_id}`}
          type="text"
          required
          minLength={3}
          maxLength={1000}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          className="input"
        />
      </Field>
    </>
  );

  return (
    <article className="min-w-0 space-y-3 text-[14px] leading-6">
      <div>
        <h3 className="text-[16px] leading-6 font-semibold tracking-[-0.01em] break-words">{order.title}</h3>
        {children}
        <p className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1">
          <TaskBadge stage={stage} waitsFor={waitsFor} />
          <span>{departmentName(order.department_code)}</span>
          {(state?.assigned_officer_id ?? order.assigned_officer_id) && (
            <span className="text-iron">Officer {state?.assigned_officer_id ?? order.assigned_officer_id}</span>
          )}
          {state?.due_at && stage !== "done" && (
            <span className="text-iron">Until {formatDateTime(state.due_at)}</span>
          )}
          <span className="text-iron">{order.work_order_ref}</span>
        </p>
      </div>

      {error && <Notice tone="error">{error}</Notice>}
      {notice && <Notice tone="success">{notice}</Notice>}

      {token && state?.proof_id && (
        <figure className="flex items-start gap-4 rounded-control bg-surface p-3">
          <StaffPhoto
            key={state.proof_id}
            path={`${path}/proof`}
            type="image/jpeg"
            alt={`Finished work: ${order.title}`}
            token={token}
            className="size-24 shrink-0"
          />
          <figcaption>
            <span className="font-semibold">Photo of the finished work, with its place</span>
            {state.proof_notes.map((line) => (
              <span key={line} className="block text-danger">
                {line}
              </span>
            ))}
          </figcaption>
        </figure>
      )}

      {mine && open && (
        <div className="flex flex-wrap items-center gap-3">
          <input
            ref={photo}
            type="file"
            accept="image/jpeg,image/png"
            capture="environment"
            className="sr-only"
            tabIndex={-1}
            aria-hidden
            onChange={(e) => {
              const file = e.currentTarget.files?.[0];
              e.currentTarget.value = "";
              if (file) void sendPhoto(file);
            }}
          />
          <button
            type="button"
            disabled={busy !== null}
            onClick={() => photo.current?.click()}
            className={`btn ${state?.proof_id ? "btn-ghost" : "btn-primary"}`}
          >
            {busy ?? (state?.proof_id ? "Send another photo" : "Add a photo with its place")}
          </button>
          {!state?.proof_id && state?.requires_evidence && (
            <span className="text-iron">Needed before a supervisor can finish the task.</span>
          )}
        </div>
      )}

      {mine && supervisor && open && (state?.proof_id || !state?.requires_evidence) && (
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            void run("Saving", () => change({ action: "verify", reason: note.trim() }), "This part is finished.");
          }}
        >
          <Field id={`check-${order.work_order_id}`} label="What did you check?" className="min-w-52 flex-1">
            <input
              id={`check-${order.work_order_id}`}
              type="text"
              required
              minLength={3}
              maxLength={1000}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="input"
            />
          </Field>
          <button type="submit" disabled={busy !== null} className="btn btn-primary">
            Finish this part
          </button>
        </form>
      )}

      {mine && supervisor && stage === "stopped" && (
        <form onSubmit={transfer("settle")} className="space-y-3 rounded-control border border-danger/40 p-4">
          <p className="font-semibold">Departments keep passing this on. Decide who does it.</p>
          {choose}
          <button type="submit" disabled={busy !== null} className="btn btn-primary">
            Decide
          </button>
        </form>
      )}

      {((mine && !["done", "cancelled", "stopped"].includes(stage)) || order.history.length > 0) && (
        <div className="divide-y divide-brand-100 border-y border-brand-100">
          {mine && !["done", "cancelled", "stopped"].includes(stage) && (
            <Disclosure title="Pass to another department">
              <form onSubmit={transfer("transfer")} className="space-y-3">
                {choose}
                <button type="submit" disabled={busy !== null} className="btn btn-ghost">
                  Pass it on
                </button>
              </form>
            </Disclosure>
          )}
          {order.history.length > 0 && (
            <Disclosure title={`History (${order.history.length})`}>
              <ol className="space-y-2">
                {order.history.map((step) => (
                  <li key={`${step.created_at}-${step.action}`}>
                    <span className="font-medium">{MOVE[step.action] ?? step.action}</span>
                    {step.previous_department &&
                      step.new_department &&
                      step.previous_department !== step.new_department &&
                      `: ${departmentName(step.previous_department)} to ${departmentName(step.new_department)}`}
                    <span className="block text-iron">
                      {step.reason} {step.actor_id}, {formatDateTime(step.created_at)}
                    </span>
                  </li>
                ))}
              </ol>
            </Disclosure>
          )}
        </div>
      )}
    </article>
  );
}
