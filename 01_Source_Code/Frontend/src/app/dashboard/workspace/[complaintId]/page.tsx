"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { CommunityPanel } from "@/components/CommunityPanel";
import { EscalationPanel } from "@/components/EscalationPanel";
import ExecutionReview, { askedBySystem, type ExecutionWorkspace } from "@/components/ExecutionReview";
import { IncidentProofsPanel } from "@/components/IncidentProofsPanel";
import { MasterSelect } from "@/components/MasterSelect";
import { ProofForm } from "@/components/ProofForm";
import { SharedWork } from "@/components/SharedWork";
import { StatusBadge } from "@/components/StatusBadge";
import { Disclosure, Facts, Field, ListSkeleton, Notice, SectionTitle } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { CHANNEL_LABEL, citizenConfirmed, formatDate, hoursLeft, humanize, timeLeft } from "@/lib/format";
import { useMasterLists } from "@/lib/masterLists";
import type { IncidentProofRecord, StaffComplaintDetail, TransferRight, WorkOrderItem } from "@/lib/types";
import { stageOf } from "@/lib/workspace";

interface Loaded {
  detail: StaffComplaintDetail;
  proof: ExecutionWorkspace;
  transfer: TransferRight;
  incidentProofs: IncidentProofRecord[];
  tasks: WorkOrderItem[];
}

/** What to do now: a heading, one or two sentences and the controls of this step. */
function Step({ title, text, children }: { title: string; text?: string; children?: React.ReactNode }) {
  return (
    <section className="rounded-panel bg-brand-pale p-6 md:p-8">
      <h2 className="text-[22px] leading-7 font-semibold tracking-[-0.02em]">{title}</h2>
      {text && <p className="mt-2 max-w-[62ch] text-[16px] leading-7 whitespace-pre-wrap">{text}</p>}
      {children && <div className="mt-5">{children}</div>}
    </section>
  );
}

/** One text box with a button, inside a list of actions. */
function AskForm({
  id,
  label,
  hint,
  button,
  busy,
  onSend,
}: {
  id: string;
  label: string;
  hint?: string;
  button: string;
  busy: boolean;
  onSend: (text: string) => Promise<boolean>;
}) {
  const [text, setText] = useState("");
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void onSend(text.trim()).then((sent) => sent && setText(""));
      }}
      className="space-y-4"
    >
      <Field id={id} label={label} hint={hint}>
        <textarea
          id={id}
          rows={3}
          required
          minLength={5}
          value={text}
          onChange={(e) => setText(e.target.value)}
          className="input"
        />
      </Field>
      <button type="submit" disabled={busy} className="btn btn-primary">
        {button}
      </button>
    </form>
  );
}

export default function SolveCasePage() {
  const complaintId = String(useParams<{ complaintId: string }>().complaintId).toUpperCase();
  const { session, logout, eventSeq } = useAuth();
  const router = useRouter();
  const token = session?.accessToken;
  const { departments, departmentName, categoryName } = useMasterLists();
  const [data, setData] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [department, setDepartment] = useState("");
  const [officer, setOfficer] = useState("");
  const [reason, setReason] = useState("");

  const base = `/staff/complaints/${encodeURIComponent(complaintId)}`;
  const load = useCallback(async () => {
    if (!token) return;
    const options = { token, onUnauthorized: logout };
    try {
      const [detail, proof, transfer, incidentProofs, tasks] = await Promise.all([
        apiFetch<StaffComplaintDetail>(base, options),
        apiFetch<ExecutionWorkspace>(`${base}/execution`, options),
        apiFetch<TransferRight>(`${base}/transfer`, options),
        apiFetch<IncidentProofRecord[]>(`${base}/proofs`, options).catch(() => []),
        apiFetch<WorkOrderItem[]>(`${base}/work-orders`, options).catch(() => []),
      ]);
      setData({ detail, proof, transfer, incidentProofs, tasks });
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not load this case. Please try again.");
    }
  }, [token, base, logout]);

  useEffect(() => {
    void load();
  }, [load, eventSeq]);

  const send = <T,>(action: string, body: unknown) =>
    apiFetch<T>(`/complaints/${complaintId}/${action}`, { method: "POST", token, body, onUnauthorized: logout });

  /** Runs one action. The message is for changes that the page itself does not show. */
  const run = async (action: () => Promise<unknown>, done: string | null = null) => {
    if (busy) return false;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
      setNotice(done);
      return true;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "That did not work. Please try again.");
      return false;
    } finally {
      setBusy(false);
    }
  };

  const detail = data?.detail;
  const policy = detail?.policy_decisions[0];
  const current = detail?.assigned_department_code ?? policy?.selected_department?.department_code ?? "";
  const review = data?.proof.latest_review ?? null;
  const reviewState = review ? (review.decision ?? "pending") : null;
  const stage = detail && stageOf({ ...detail, review: reviewState });
  const reviewer = session?.role === "supervisor";
  const mayCheck = reviewer && review?.submitted_by !== session?.actorId;

  const start = () =>
    run(async () => {
      if (!detail || !session) return;
      let status: string = detail.status;
      if (!detail.assigned_officer_id && current) {
        const taken = await send<{ status: string }>("assign", {
          department_code: current,
          officer_id: session.actorId,
          reason: "Started the work.",
        });
        status = taken.status;
      }
      if (status !== "under_review") await send("status", { status: "under_review", reason: "Started the work." });
      await load();
    });

  const move = async (e: React.FormEvent) => {
    e.preventDefault();
    const moved = await run(
      () => send("assign", { department_code: department, officer_id: officer.trim() || null, reason: reason.trim() }),
      `${departmentName(department)} has this case now.`,
    );
    if (!moved) return;
    setReason("");
    setDepartment("");
    // The case has left this department, so its page would be refused.
    if (session?.departmentCode) router.push("/dashboard/workspace");
    else await load();
  };

  const step = () => {
    if (!data || !detail || !session || !token) return null;
    if (stage === "start") {
      const again = detail.status === "reopened";
      return (
        <Step
          title={again ? "The citizen says it is not fixed" : "Start this case"}
          text={
            again && detail.last_dispute_reason
              ? `They wrote: ${detail.last_dispute_reason}`
              : "The citizen then sees that someone is working on it."
          }
        >
          <button type="button" disabled={busy} onClick={() => void start()} className="btn btn-primary">
            {busy ? "Please wait" : "Start work"}
          </button>
        </Step>
      );
    }
    if (stage === "progress" && citizenConfirmed(detail)) {
      return (
        <Step
          title="The citizen says it is fixed"
          text={reviewer ? "This kind of case needs you to close it." : "A supervisor closes this kind of case."}
        >
          {reviewer && (
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  await send("status", {
                    status: "resolved",
                    reason: "Closed after the citizen confirmed the fix.",
                  });
                  await load();
                })
              }
              className="btn btn-primary"
            >
              Close as solved
            </button>
          )}
        </Step>
      );
    }
    if (stage === "progress") {
      const again = reviewState === "changes_requested";
      return (
        <Step
          title={
            !again ? "Send your proof" : askedBySystem(review) ? "Please send better proof" : "The supervisor asked for changes"
          }
          text={again && !askedBySystem(review) ? (review?.remarks ?? undefined) : undefined}
        >
          {askedBySystem(review) && (
            <ul className="mb-6 list-disc space-y-1 pl-5 text-[16px] leading-7">
              {(review?.assessment?.resend ?? []).map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          )}
          {data.proof.available ? (
            <ProofForm
              key={review?.review_id ?? "first"}
              path={`${base}/execution`}
              token={token}
              saved={data.proof.evidence.length}
              photoRequired={!detail.policy_decisions.some((d) => d.sensitive || d.identity_hiding_required)}
              firstText={again ? review?.resolution_summary : undefined}
              onUnauthorized={logout}
              onSent={load}
            />
          ) : (
            <p>Proof files need the database. It is not connected on this server.</p>
          )}
        </Step>
      );
    }
    if (stage === "check") {
      return (
        <Step
          title={mayCheck ? "Check this fix" : "Waiting for a supervisor"}
          text={
            mayCheck
              ? "Look at the proof below. When you approve it, the citizen gets the message."
              : "Someone else must check the proof. You see the answer here."
          }
        />
      );
    }
    if (stage === "citizen") {
      return detail.status === "resolution_proposed" ? (
        <Step
          title="The citizen got the message"
          text={`They reported it on ${CHANNEL_LABEL[detail.originating_channel] ?? detail.originating_channel}, so the message went there. If they say that it is not fixed, the case comes back to you.`}
        />
      ) : (
        <Step
          title="Waiting for the citizen's answer"
          text="You asked a question. The case comes back to you with the answer."
        />
      );
    }
    return <Step title="This case is solved" text={detail.resolution_summary ?? undefined} />;
  };

  return (
    <AppShell
      allowedRoles={["officer", "supervisor"]}
      back={{ href: "/dashboard/workspace", label: "Workspace" }}
      title={detail ? categoryName(detail.category_code, detail.category_label) : "Your case"}
      subtitle={detail?.location}
      lead={
        detail && (
          <Facts
            items={[
              ["Number", detail.complaint_id],
              ["Status", <StatusBadge key="s" value={detail.status} />],
              [
                "Target",
                stage === "solved"
                  ? "Finished"
                  : policy?.sla_days
                    ? timeLeft(hoursLeft(detail.created_at, policy.sla_days))
                    : "No target set",
              ],
              ["Department", departmentName(current) || "None yet"],
              ...(policy?.selected_department?.department_code &&
              policy.selected_department.department_code !== current
                ? [["AI suggested", departmentName(policy.selected_department.department_code)] as [string, string]]
                : []),
              [
                "Officer",
                detail.assigned_officer_id === session?.actorId
                  ? "You"
                  : detail.assigned_officer_id
                    ? detail.assigned_officer_id
                    : detail.routing_failure_reason
                      ? "Awaiting officer assignment"
                      : "Nobody yet",
              ],
              ["Urgency", humanize(detail.urgency)],
            ]}
          />
        )
      }
    >
      {error && (
        <Notice tone="error" onRetry={detail ? undefined : () => void load()}>
          {error}
        </Notice>
      )}
      {notice && <Notice tone="success">{notice}</Notice>}

      {!data || !detail || !session || !token ? (
        !error && <ListSkeleton rows={6} label="Loading the case" />
      ) : (
        <div className="grid gap-x-12 gap-y-10 lg:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]">
          <div className="space-y-10">
            {step()}

            {data.tasks.length > 0 && (
              <section className="space-y-4">
                <SectionTitle>Departments and their tasks</SectionTitle>
                <SharedWork orders={data.tasks} onChanged={load} />
              </section>
            )}

            <EscalationPanel
              key={eventSeq}
              endpoint={`${base}/escalations`}
              token={token}
              staffView={true}
              onUnauthorized={logout}
            />

            {(data.proof.evidence.length > 0 || review) && (
              <ExecutionReview
                workspace={data.proof}
                path={`${base}/execution`}
                token={token}
                actorId={session.actorId}
                canReview={reviewer}
                canUpload={false}
                onChange={load}
                onUnauthorized={logout}
              />
            )}

            <section>
              <SectionTitle>The problem</SectionTitle>
              <p className="mt-3 max-w-[65ch] text-[17px] leading-7 whitespace-pre-wrap" lang={detail.language}>
                {detail.description}
              </p>
              <p className="mt-2 text-[14px] text-iron">
                Sent from {CHANNEL_LABEL[detail.originating_channel] ?? detail.originating_channel} on{" "}
                {formatDate(detail.created_at)}.{" "}
                <Link href={`/dashboard/complaints/${complaintId}`} className="text-link">
                  Open the full case file
                </Link>
              </p>
            </section>
            <CommunityPanel complaintId={complaintId} />
            {data.incidentProofs.length > 0 && (
              <IncidentProofsPanel
                complaintId={complaintId}
                proofs={data.incidentProofs}
                token={token}
                canUpload={false}
                onChanged={load}
                onUnauthorized={logout}
              />
            )}
          </div>

          {stage !== "solved" && (
            <section>
              <SectionTitle>Not able to solve it?</SectionTitle>
              <div className="mt-3 divide-y divide-brand-200 border-y border-brand-200">
                <Disclosure title="Send it to another department" group="help" open>
                  {data.transfer.allowed ? (
                    <form onSubmit={(e) => void move(e)} className="space-y-4">
                      <Field
                        id="toDepartment"
                        label="Department"
                        hint={
                          data.transfer.visited.length > 0
                            ? `${data.transfer.visited.map((code) => departmentName(code)).join(", ")} already passed this case on. It cannot go back in a circle; only a supervisor can do that.`
                            : undefined
                        }
                      >
                        <MasterSelect
                          id="toDepartment"
                          required
                          empty="Choose a department"
                          options={departments
                            .filter(
                              (d) => d.department_code !== current && !data.transfer.visited.includes(d.department_code),
                            )
                            .map((d) => [d.department_code, d.department_name])}
                          value={department}
                          onChange={setDepartment}
                        />
                      </Field>
                      {data.transfer.may_name_officer && (
                        <Field id="toOfficer" label="Officer ID (optional)">
                          <input
                            id="toOfficer"
                            type="text"
                            maxLength={128}
                            value={officer}
                            onChange={(e) => setOfficer(e.target.value)}
                            className="input"
                          />
                        </Field>
                      )}
                      <Field id="moveReason" label="Why does it belong there?" hint="The other department reads this.">
                        <textarea
                          id="moveReason"
                          rows={3}
                          required
                          minLength={5}
                          maxLength={500}
                          value={reason}
                          onChange={(e) => setReason(e.target.value)}
                          className="input"
                        />
                      </Field>
                      <button type="submit" disabled={busy} className="btn btn-primary">
                        Send the case
                      </button>
                    </form>
                  ) : (
                    <p className="text-[15px] leading-6">{data.transfer.reason}</p>
                  )}
                </Disclosure>
                {stage === "progress" && (
                  <Disclosure title="Ask the citizen a question" group="help">
                    <AskForm
                      id="question"
                      label="Your question"
                      hint="The citizen reads this."
                      button="Send question"
                      busy={busy}
                      onSend={(question) =>
                        run(async () => {
                          await send("request-clarification", { question });
                          await load();
                        }, "Your question was sent to the citizen.")
                      }
                    />
                  </Disclosure>
                )}
                {session.role === "officer" && (
                  <Disclosure title="Ask a supervisor for help" group="help">
                    <AskForm
                      id="help"
                      label="Why does a supervisor need to see it?"
                      button="Ask for help"
                      busy={busy}
                      onSend={(why) =>
                        run(async () => {
                          await send("escalate", { reason: why });
                          await load();
                        }, "A supervisor was told.")
                      }
                    />
                  </Disclosure>
                )}
              </div>
            </section>
          )}
        </div>
      )}
    </AppShell>
  );
}
