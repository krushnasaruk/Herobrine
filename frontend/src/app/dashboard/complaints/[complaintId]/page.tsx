"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Mic } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { ComplaintSummaryReportPanel } from "@/components/ComplaintSummaryReport";
import { IncidentProofsPanel } from "@/components/IncidentProofsPanel";
import { RiskBadge, StatusBadge } from "@/components/StatusBadge";
import { CommunityPanel } from "@/components/CommunityPanel";
import ExecutionReview, { type ExecutionWorkspace } from "@/components/ExecutionReview";
import { EscalationPanel } from "@/components/EscalationPanel";
import { CaseLocationSignals } from "@/components/LocationSignals";
import { MasterSelect } from "@/components/MasterSelect";
import { Disclosure, Facts, Field, ListSkeleton, Notice, SectionTitle } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import {
  CHANNEL_LABEL,
  LANGUAGE_LABEL,
  UPDATE_LABEL,
  citizenConfirmed,
  formatDateTime,
  hoursLeft,
  humanize,
  plural,
  policyReason,
  timeLeft,
} from "@/lib/format";
import { useMasterLists } from "@/lib/masterLists";
import {
  AIResolutionDraft,
  ComplaintStatus,
  ComplaintSummaryReport,
  IncidentProofRecord,
  PriorityBreakdownResponse,
  StaffComplaintDetail,
  WebhookDeliveryItem,
  WorkOrderItem,
} from "@/lib/types";
import { SHOW_PRACTICE_DATA, realSuggestions } from "@/lib/practice-data";

const FINISHED: ComplaintStatus[] = ["resolved", "closed", "rejected"];
const WAITING: Partial<Record<ComplaintStatus, string>> = {
  clarification_requested: "Your question was sent. The case moves on when the citizen answers.",
  awaiting_citizen_clarification:
    "Your question was sent. The case moves on when the citizen answers.",
  resolution_proposed:
    "The citizen now says if it is really fixed. The case closes only after they confirm.",
};

/** The number alone says little, so it comes with a word measured against the policy limit. */
function confidenceWord(value: number, threshold: number): string {
  if (value < threshold) return "low";
  return value < threshold + (1 - threshold) / 2 ? "medium" : "high";
}

export default function ComplaintDetailWorkspacePage() {
  const params = useParams<{ complaintId: string }>();
  const complaintId = String(params.complaintId || "");
  const { session, logout, eventSeq } = useAuth();

  const [detail, setDetail] = useState<StaffComplaintDetail | null>(null);
  const { departments, departmentName, categoryName } = useMasterLists();
  const messageRef = useRef<HTMLDivElement>(null);
  const prefilled = useRef(false);
  const requestedReview = useRef<{ summary: string; path: string } | null>(null);
  const [execution, setExecution] = useState<{ id: string; data: ExecutionWorkspace } | null>(null);
  const verification = execution?.id === complaintId ? execution.data : null;
  const executionPath = `/staff/complaints/${encodeURIComponent(complaintId)}/execution`;
  const evidenceReviewRequired = Boolean(verification?.evidence.length);
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [deptInput, setDeptInput] = useState("");
  const [officerInput, setOfficerInput] = useState("");
  const [statusInput, setStatusInput] = useState<ComplaintStatus>("under_review");
  const [statusReason, setStatusReason] = useState("");
  const [noteInput, setNoteInput] = useState("");
  const [clarificationInput, setClarificationInput] = useState("");
  const [resolutionInput, setResolutionInput] = useState("");
  const [resolutionEvidence, setResolutionEvidence] = useState("");
  const [escalationInput, setEscalationInput] = useState("");
  const [incidentTitle, setIncidentTitle] = useState("");
  const [incidentJurisdiction, setIncidentJurisdiction] = useState("Nanded District");
  const [priorityData, setPriorityData] = useState<PriorityBreakdownResponse | null>(null);
  const [workOrders, setWorkOrders] = useState<WorkOrderItem[]>([]);
  const [webhookDeliveries, setWebhookDeliveries] = useState<WebhookDeliveryItem[]>([]);
  const [woDepartment, setWoDepartment] = useState("");
  const [woPrerequisite, setWoPrerequisite] = useState("");
  const [woMandatory, setWoMandatory] = useState(false);
  const [woTitle, setWoTitle] = useState("");
  const [woInstructions, setWoInstructions] = useState("");
  const [aiDrafting, setAiDrafting] = useState(false);
  const [summaryReport, setSummaryReport] = useState<ComplaintSummaryReport | null>(null);
  const [proofs, setProofs] = useState<IncidentProofRecord[]>([]);
  const [viewTab, setViewTab] = useState<"combined" | "report" | "workspace">("combined");
  const workspaceRef = useRef<HTMLDivElement>(null);

  const loadDetail = useCallback(async () => {
    if (!session?.accessToken || !complaintId) return;
    const token = session.accessToken;
    const detailPromise = apiFetch<StaffComplaintDetail>(`/staff/complaints/${complaintId}`, {
      token,
      onUnauthorized: logout,
      onCached: setDetail,
    });
    const verificationPromise = apiFetch<ExecutionWorkspace>(executionPath, { token })
      .catch(() => null);
    const prioPromise = apiFetch<PriorityBreakdownResponse>(
      `/complaints/${complaintId}/priority`,
      { token },
    ).catch(() => null);
    const wosPromise = apiFetch<WorkOrderItem[]>(
      `/staff/complaints/${complaintId}/work-orders`,
      { token },
    ).catch(() => []);
    const whsPromise = apiFetch<WebhookDeliveryItem[]>(
      `/staff/webhooks/deliveries?complaint_id=${encodeURIComponent(complaintId)}&limit=10`,
      { token },
    ).catch(() => []);
    // The report repeats the work of the case itself, so it waits and lets the case open first.
    const reportPromise = detailPromise
      .then(() =>
        apiFetch<ComplaintSummaryReport>(
          `/staff/complaints/${encodeURIComponent(complaintId)}/summary-report`,
          { token, onCached: setSummaryReport },
        ),
      )
      .catch(() => null);
    const proofsPromise = apiFetch<IncidentProofRecord[]>(
      `/staff/complaints/${encodeURIComponent(complaintId)}/proofs`,
      { token },
    ).catch(() => []);

    void prioPromise.then((prio) => {
      if (prio) setPriorityData(prio);
    });
    void wosPromise.then((wos) => setWorkOrders(wos));
    void whsPromise.then((whs) => setWebhookDeliveries(whs));
    void reportPromise.then((rep) => {
      if (rep) {
        setSummaryReport(rep);
        setProofs(rep.proofs);
      }
    });
    void proofsPromise.then((items) => {
      if (items.length > 0) setProofs(items);
    });

    try {
      const [res, verificationResult] = await Promise.all([detailPromise, verificationPromise]);
      setDetail(res);
      setExecution(verificationResult ? { id: complaintId, data: verificationResult } : null);
      setError(null);
      // Later refreshes must not overwrite what the officer is typing.
      if (!prefilled.current) {
        prefilled.current = true;
        setDeptInput(
          res.assigned_department_code ||
            res.policy_decisions[0]?.selected_department?.department_code ||
            "",
        );
        setOfficerInput(res.assigned_officer_id || "");
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "We could not load this complaint. Please try again.",
      );
    }
  }, [session?.accessToken, complaintId, executionPath, logout]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail, eventSeq]);

  useEffect(() => {
    if (error || feedback) messageRef.current?.scrollIntoView({ block: "nearest" });
  }, [error, feedback]);

  const runAction = async (
    path: string,
    body: unknown,
    successMessage: string,
    clearInputs?: () => void,
    method = "POST",
  ) => {
    if (!session?.accessToken || submitting) return;
    setSubmitting(true);
    setError(null);
    setFeedback(null);
    try {
      await apiFetch(path, {
        method,
        token: session.accessToken,
        body,
        onUnauthorized: logout,
      });
      setFeedback(successMessage);
      clearInputs?.();
      await loadDetail();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "That did not work. Nothing was changed. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  const reviewRec = async (recId: string, decision: "approved" | "rejected" | "dismissed") => {
    await runAction(
      `/recommendations/${recId}/review`,
      { decision, review_notes: `Reviewed by ${session?.actorId || "staff"}` },
      `Suggestion ${decision}.`,
    );
  };

  const policy = detail?.policy_decisions[0];
  const finished = detail ? FINISHED.includes(detail.status) : false;
  const confirmed = detail ? citizenConfirmed(detail) : false;
  // A supervisor may look at a case without a confirmed area. Its changes would all be refused.
  const readOnly = detail?.can_manage === false && session?.role !== "admin";
  const canAct = session?.role !== "admin" && !readOnly;
  const prediction = detail?.sla_prediction;
  const suggestions = realSuggestions(detail?.recommendations ?? []);
  const voiceNotes = proofs.filter(
    (proof) => proof.media_kind === "audio" && proof.decoded_analysis.transcript,
  );
  const pastCases = (detail?.historical_evidence?.results ?? []).filter(
    (hit) => SHOW_PRACTICE_DATA || !hit.is_synthetic,
  );
  const suggestedDepartment = policy?.selected_department?.department_code;

  // Part of the case file. The workspace view hides the file, so it shows the estimate itself.
  const slaSection = (SHOW_PRACTICE_DATA || prediction?.is_experimental === false) && (
    <section className="text-[15px] leading-6">
      <SectionTitle>SLA prediction</SectionTitle>
      {!prediction ? (
        <p className="mt-3 text-iron">No estimate for this complaint.</p>
      ) : (
        <>
          <p className="mt-3 text-[17px] font-semibold">
            <RiskBadge value={prediction.risk_level} />
            {prediction.sla_breach_probability !== null &&
              `, ${Math.round(prediction.sla_breach_probability * 100)}% chance`}
          </p>
          <p className="mt-1 text-iron">
            {prediction.prediction_status === "completed"
              ? `Cases like this took about ${prediction.predicted_resolution_days?.toFixed(1)} days.`
              : prediction.insufficient_data_reason || "There is not enough data to estimate."}
          </p>
          {prediction.contributing_factors.length > 0 && (
            <>
              <h3 className="mt-4 font-semibold">Why</h3>
              <ul className="mt-1 list-disc space-y-1 pl-5 text-[14px] leading-6 text-iron">
                {prediction.contributing_factors.map((factor) => (
                  <li key={factor}>{factor}</li>
                ))}
              </ul>
            </>
          )}
          {prediction.is_experimental && (
            <p className="mt-3 text-[13px] leading-6 text-iron">
              Experimental estimate from synthetic past cases.
            </p>
          )}
        </>
      )}
    </section>
  );

  return (
    <AppShell
      allowedRoles={["officer", "supervisor", "admin"]}
      back={{ href: "/dashboard/complaints", label: "All complaints" }}
      title={detail ? categoryName(detail.category_code, detail.category_label) : "Complaint"}
      subtitle={detail?.location}
      action={
        detail && !readOnly && (
          <Link href={`/dashboard/workspace/${complaintId}`} className="btn btn-primary print:hidden">
            Open in the workspace
          </Link>
        )
      }
      lead={
        detail && (
          <Facts
            items={[
              ["Number", <span key="n">{detail.complaint_id}</span>],
              ["Status", <StatusBadge key="s" value={detail.status} />],
              [
                "Target",
                finished
                  ? "Finished"
                  : policy?.sla_days
                    ? timeLeft(hoursLeft(detail.created_at, policy.sla_days))
                    : "No target set",
              ],
              [
                "Department",
                detail.assigned_department_code
                  ? departmentName(detail.assigned_department_code)
                  : suggestedDepartment
                    ? `${departmentName(suggestedDepartment)} (from the rules)`
                    : "None yet",
              ],
              ["Urgency", humanize(detail.urgency)],
              [
                "Citizen",
                policy?.identity_hiding_required
                  ? "Hidden for this category"
                  : detail.masked_reporter_ref,
              ],
            ]}
          />
        )
      }
    >
      {(error || feedback) && (
        <div ref={messageRef} className="scroll-mt-24 space-y-4">
          {error && (
            <Notice tone="error" onRetry={detail ? undefined : () => void loadDetail()}>
              {error}
            </Notice>
          )}
          {feedback && <Notice tone="success">{feedback}</Notice>}
        </div>
      )}

      {!detail ? (
        !error && <ListSkeleton rows={6} label="Loading the complaint" />
      ) : (
        <div className="space-y-10">
          <div
            role="tablist"
            aria-label="Complaint workspace views"
            className="flex w-fit max-w-full gap-1 overflow-x-auto rounded-full border border-brand-100 p-1 print:hidden"
          >
            {(
              [
                ["combined", "Full view"],
                ["report", "Summary report and proofs"],
                ["workspace", "Resolution workspace"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={viewTab === key}
                onClick={() => setViewTab(key)}
                className="pill"
              >
                {label}
              </button>
            ))}
          </div>

          {summaryReport && viewTab !== "workspace" && (
            <ComplaintSummaryReportPanel
              report={summaryReport}
              writtenByAi={Boolean(detail.ai_summary)}
              departmentLabel={
                detail.assigned_department_code
                  ? (departmentName(detail.assigned_department_code) ??
                    detail.assigned_department_code)
                  : suggestedDepartment
                    ? `${departmentName(suggestedDepartment) ?? suggestedDepartment} (rule-routed)`
                    : "Unassigned"
              }
              onJumpToWorkspace={() => {
                if (viewTab === "report") {
                  setViewTab("workspace");
                } else {
                  workspaceRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
                }
              }}
            />
          )}

        <div
          className={
            viewTab === "combined"
              ? "grid gap-x-12 gap-y-10 lg:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]"
              : "space-y-10"
          }
        >
          <div className={viewTab === "workspace" ? "hidden" : "dossier text-[15px] leading-6"}>
            <section>
              <SectionTitle>What the citizen wrote</SectionTitle>
              <p className="mt-4 max-w-[65ch] text-[17px] leading-7 whitespace-pre-wrap" lang={detail.language}>
                {detail.description}
              </p>
              {voiceNotes.map((note) => (
                <div key={note.proof_id} className="mt-5 max-w-[65ch] rounded-panel bg-surface p-5">
                  <h3 className="flex items-center gap-2 text-[14px] font-semibold">
                    <Mic aria-hidden className="size-4 text-brand" />
                    Voice note, turned into text
                  </h3>
                  {detail.description.includes(note.decoded_analysis.transcript ?? "") ? (
                    <p className="mt-1.5">The citizen spoke the words above.</p>
                  ) : (
                    <p
                      className="mt-1.5 text-[16px] leading-7 whitespace-pre-wrap"
                      lang={note.decoded_analysis.detected_language ?? undefined}
                    >
                      {note.decoded_analysis.transcript}
                    </p>
                  )}
                  <p className="mt-2 text-[13px] text-iron">
                    Speech recognition can mishear names. Play the recording below to check.
                  </p>
                </div>
              ))}
              <p className="mt-3 text-[14px] text-iron">
                Sent from {CHANNEL_LABEL[detail.originating_channel] ?? detail.originating_channel} in{" "}
                {LANGUAGE_LABEL[detail.language]}, {formatDateTime(detail.created_at)}
              </p>

              {detail.resolution_summary && (
                <div className="mt-6 rounded-panel bg-surface p-5">
                  <h3 className="font-semibold">Proposed fix</h3>
                  <p className="mt-1 whitespace-pre-wrap">{detail.resolution_summary}</p>
                </div>
              )}
              {detail.last_dispute_reason && (
                <div className="mt-6 rounded-panel border border-danger p-5">
                  <h3 className="font-semibold text-danger">
                    The citizen said it was not fixed ({plural(detail.dispute_count, "time")})
                  </h3>
                  <p className="mt-1 whitespace-pre-wrap">{detail.last_dispute_reason}</p>
                </div>
              )}
            </section>

            {session?.accessToken && (
              <CaseLocationSignals
                complaintId={complaintId}
                token={session.accessToken}
                onUnauthorized={logout}
              />
            )}
            <section>
              <SectionTitle>Location and administration</SectionTitle>
              <div className="mt-4">
                <Facts
                  items={[
                    ["Place", detail.location],
                    ["Area", policy?.taluka ?? policy?.jurisdiction ?? "Not recorded"],
                    ["Department", departmentName(detail.assigned_department_code) ?? "None yet"],
                    ["Officer", detail.assigned_officer_id ?? "Nobody yet"],
                  ]}
                />
              </div>
            </section>

            {session?.accessToken && (
              <IncidentProofsPanel
                complaintId={complaintId}
                proofs={proofs}
                token={session.accessToken}
                canUpload={!finished && !readOnly}
                readOnly={readOnly}
                onChanged={loadDetail}
                onUnauthorized={logout}
              />
            )}

            <CommunityPanel complaintId={complaintId} readOnly={readOnly} />

            <section>
              <SectionTitle>AI assessment</SectionTitle>
              <p className="mt-3">
                {detail.ai_summary ?? "No AI summary was written for this complaint."}
              </p>
              {detail.ai_summary && (
                <p className="mt-1 text-[13px] text-iron">
                  Suggested by AI. It can be wrong. The citizen&apos;s own words count.
                </p>
              )}
              {policy && (
                <div className="mt-5">
                  <Facts
                    items={[
                      [
                        "Confidence in the type",
                        policy.confidence_input === null
                          ? "Not recorded"
                          : `${Math.round(policy.confidence_input * 100)}%, ${confidenceWord(policy.confidence_input, policy.confidence_threshold)}`,
                      ],
                      ["A person must check below", `${Math.round(policy.confidence_threshold * 100)}%`],
                    ]}
                  />
                </div>
              )}
            </section>

            <section>
              <SectionTitle>Policy evaluation</SectionTitle>
              {!policy ? (
                <p className="mt-3 text-iron">The rules have not checked this complaint yet.</p>
              ) : (
                <>
                  <ul className="mt-4 list-disc space-y-1.5 pl-5">
                    <li>
                      {policy.requires_human_review
                        ? "A person must decide. It cannot be handled automatically."
                        : "The rules do not demand a review by a person."}
                    </li>
                    {policy.sensitive && <li>Confidential type. The citizen&apos;s identity is protected.</li>}
                    {suggestedDepartment && <li>It belongs to: {departmentName(suggestedDepartment)}.</li>}
                    {policy.sla_days && <li>Target time: {plural(policy.sla_days, "day")}.</li>}
                  </ul>
                  <div className="mt-4 border-t border-brand-100">
                    <Disclosure title="All reasons">
                      <ul className="list-disc space-y-1.5 pl-5 text-[14px] leading-6 text-iron">
                        {policy.decision_reasons.map((reason) => (
                          <li key={reason}>{policyReason(reason)}</li>
                        ))}
                      </ul>
                      <p className="mt-3 text-[13px] text-iron">Rules version {policy.policy_version}</p>
                    </Disclosure>
                  </div>

                </>
              )}
            </section>

            {suggestions.length > 0 && (
              <section>
                <SectionTitle>AI suggestions</SectionTitle>
                <ul className="mt-2 divide-y divide-brand-100">
                  {suggestions.map((rec) => (
                    <li key={rec.recommendation_id} className="py-5">
                      <h3 className="text-[16px] font-semibold">{rec.title}</h3>
                      <p className="mt-1 text-iron">{rec.reason}</p>
                      {rec.status === "pending_review" && !readOnly ? (
                        <div className="mt-3 flex flex-wrap gap-3">
                          <button
                            type="button"
                            disabled={submitting}
                            onClick={() => void reviewRec(rec.recommendation_id, "approved")}
                            className="btn btn-primary"
                          >
                            Approve
                          </button>
                          <button
                            type="button"
                            disabled={submitting}
                            onClick={() => void reviewRec(rec.recommendation_id, "dismissed")}
                            className="btn btn-ghost"
                          >
                            Dismiss
                          </button>
                        </div>
                      ) : (
                        <p className="mt-1 font-semibold">{humanize(rec.status)}</p>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {pastCases.length > 0 && (
              <section>
                <SectionTitle>Similar past cases</SectionTitle>
                <p className="mt-3 text-iron">
                  Different complaints from other places and dates. They are not part of this one.
                </p>
                <ul className="mt-2 divide-y divide-brand-100">
                  {pastCases.slice(0, 3).map((hit) => (
                    <li key={hit.historical_case_id} className="py-4">
                      <h3 className="font-semibold">
                        {hit.historical_case_id}, {humanize(hit.resolution_status).toLowerCase()},{" "}
                        {Math.round((hit.combined_score ?? hit.similarity_score ?? 0) * 100)}% alike
                      </h3>
                      <p className="mt-0.5 text-iron">{hit.sanitized_excerpt || hit.summary}</p>
                      {hit.resolution_summary && (
                        <p className="mt-0.5">What was done: {hit.resolution_summary}</p>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            )}

            <section>
              <SectionTitle>Duplicates and incident</SectionTitle>
              {detail.incidents.length > 0 && (
                <p className="mt-3">
                  Part of incident <strong>{detail.incidents[0].incident_reference}</strong> with{" "}
                  {plural(detail.incidents[0].complaint_count, "complaint")}.{" "}
                  <Link href="/dashboard/incidents" className="text-link font-medium">
                    See incidents
                  </Link>
                </p>
              )}
              {detail.related_candidates && detail.related_candidates.candidates.length > 0 ? (
                <ul className="mt-2 divide-y divide-brand-100">
                  {detail.related_candidates.candidates.slice(0, 4).map((cand) => (
                    <li key={cand.id} className="py-4">
                      <Link
                        href={`/dashboard/complaints/${cand.candidate_complaint_id}`}
                        className="text-link font-semibold tabular-nums"
                      >
                        {cand.candidate_complaint_id}
                      </Link>{" "}
                      {Math.round(cand.candidate_score * 100)}% alike
                      <p className="mt-0.5 text-iron">{cand.explanation}</p>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-3 text-iron">No other complaint looks like this one.</p>
              )}
            </section>

            {slaSection}

            <section>
              <SectionTitle>Messages and history</SectionTitle>
              {detail.communications.length === 0 ? (
                <p className="mt-3 text-iron">Nothing has been written yet.</p>
              ) : (
                <ol className="mt-5 border-l-2 border-brand-200">
                  {detail.communications.map((c) => (
                    <li key={c.id} className="pb-7 pl-6 last:pb-0">
                      <h3 className="font-semibold">{UPDATE_LABEL[c.entry_type] ?? humanize(c.entry_type)}</h3>
                      <p className="text-[13px] leading-6 text-iron">
                        {c.author_actor_id}, {formatDateTime(c.created_at)}
                      </p>
                      <p className="mt-1.5 max-w-[65ch] whitespace-pre-wrap">{c.body}</p>
                    </li>
                  ))}
                </ol>
              )}
              <div className="mt-6 border-t border-brand-100">
                <Disclosure title={`Full history (${detail.audit_entries.length})`}>
                  <ol className="space-y-3 text-[14px] leading-6">
                    {detail.audit_entries.map((a) => (
                      <li key={a.audit_id}>
                        <span className="font-semibold">{humanize(a.action)}</span>
                        <span className="text-iron">
                          , {a.actor_id.replace(/^system:/, "")}, {formatDateTime(a.timestamp)}
                        </span>
                        {a.reason && (
                          <p className="text-iron">
                            {a.reason.split("; ").map(policyReason).join(" ")}
                          </p>
                        )}
                      </li>
                    ))}
                  </ol>
                </Disclosure>
              </div>
            </section>
          </div>

          <div
            ref={workspaceRef}
            id="officer-resolution-workspace"
            className={viewTab === "report" ? "hidden" : "scroll-mt-24 space-y-10"}
          >
            <div className="border-b border-brand-100 pb-5">
              <div className="eyebrow">
                Officer Resolution Workspace
              </div>
              <div className="mt-2 grid grid-cols-3 gap-2 text-[13px] font-semibold">
                <div
                  className={`rounded-control px-2.5 py-1.5 text-center ${
                    ["awaiting_review", "reopened"].includes(detail.status)
                      ? "bg-ink text-white"
                      : "bg-white text-iron border border-brand-100"
                  }`}
                >
                  1. Claim &amp; Assign
                </div>
                <div
                  className={`rounded-control px-2.5 py-1.5 text-center ${
                    ["under_review", "in_progress", "clarification_requested"].includes(
                      detail.status,
                    )
                      ? "bg-ink text-white"
                      : "bg-white text-iron border border-brand-100"
                  }`}
                >
                  2. Work Orders &amp; Proof
                </div>
                <div
                  className={`rounded-control px-2.5 py-1.5 text-center ${
                    ["resolution_proposed", "resolved", "closed"].includes(detail.status)
                      ? "bg-ink text-white"
                      : "bg-white text-iron border border-brand-100"
                  }`}
                >
                  3. Propose &amp; Confirm
                </div>
              </div>
            </div>

            {readOnly ? (
              <p className="rounded-panel bg-surface p-6 text-[15px] leading-6">
                You can read this complaint but not change it, because its area is not confirmed.
              </p>
            ) : (
            <section className="rounded-panel bg-ink p-6 text-white md:p-7">
              <h2 className="text-[20px] leading-7 font-semibold tracking-[-0.02em]">
                {finished
                  ? "Finished"
                  : confirmed
                    ? "The citizen says it is fixed"
                    : WAITING[detail.status]
                      ? "Waiting for the citizen"
                      : "Next"}
              </h2>
              {finished ? (
                <p className="mt-2 text-[15px] leading-6">
                  Nothing to do. It opens again if the citizen says the problem is back.
                </p>
              ) : confirmed && session?.role === "officer" ? (
                <p className="mt-2 text-[15px] leading-6">A supervisor checks it once more and closes the case.</p>
              ) : confirmed ? (
                <>
                  <p className="mt-2 text-[15px] leading-6">Check it once more, then close the case.</p>
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() =>
                      void runAction(
                        `/complaints/${complaintId}/status`,
                        { status: "resolved", reason: "Closed after the citizen confirmed the fix." },
                        "The case is closed as resolved.",
                      )
                    }
                    className="btn mt-5 w-full cursor-pointer rounded-panel bg-white text-ink hover:bg-brand-100 focus-visible:outline-white"
                  >
                    {submitting ? "Saving" : "Close as resolved"}
                  </button>
                </>
              ) : verification?.latest_review?.decision === null ? (
                <p className="mt-2 text-[15px] leading-6">
                  This fix is waiting for a supervisor. See the evidence and verification section.
                </p>
              ) : WAITING[detail.status] ? (
                <p className="mt-2 text-[15px] leading-6">{WAITING[detail.status]}</p>
              ) : ["submitted", "awaiting_review", "reopened"].includes(detail.status) ? (
                <>
                  <p className="mt-2 text-[15px] leading-6">
                    Read the complaint and the rules. Then take the case and start work.
                  </p>
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() =>
                      void runAction(
                        `/complaints/${complaintId}/status`,
                        {
                          status: "under_review",
                          reason: "Officer accepted assignment and began investigation.",
                        },
                        "You took the case. It is now under review.",
                      )
                    }
                    className="btn mt-5 w-full cursor-pointer rounded-panel bg-white text-ink hover:bg-brand-100 focus-visible:outline-white"
                  >
                    {submitting ? "Saving" : "Take this case"}
                  </button>
                </>
              ) : (
                <form
                  className="mt-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    const proof = resolutionEvidence.trim();
                    const summary = proof
                      ? `${resolutionInput.trim()}\nProof: ${proof}`
                      : resolutionInput.trim();
                    let path = `/complaints/${complaintId}/propose-resolution`;
                    if (evidenceReviewRequired) {
                      const previous = requestedReview.current;
                      const reviewPath = previous?.summary === summary
                        && previous.path.startsWith(executionPath)
                        ? previous.path
                        : `${executionPath}/reviews/${crypto.randomUUID()}`;
                      requestedReview.current = { summary, path: reviewPath };
                      path = reviewPath;
                    }
                    void runAction(
                      path,
                      { resolution_summary: summary },
                      evidenceReviewRequired
                        ? "The fix was sent for supervisory review."
                        : "The fix was sent to the citizen to confirm or reject.",
                      () => {
                        requestedReview.current = null;
                        setResolutionInput("");
                        setResolutionEvidence("");
                      },
                      evidenceReviewRequired ? "PUT" : "POST",
                    );
                  }}
                >
                  <p className="text-[15px] leading-6">
                    {evidenceReviewRequired
                      ? "Describe the fix for supervisory review. The citizen sees it after approval."
                      : "When the work is done, tell the citizen what you fixed. They confirm it."}
                  </p>
                  <button
                    type="button"
                    disabled={aiDrafting || submitting}
                    onClick={async () => {
                      if (!session?.accessToken) return;
                      setAiDrafting(true);
                      setError(null);
                      try {
                        const draft = await apiFetch<AIResolutionDraft>(
                          `/staff/complaints/${complaintId}/ai-resolution-draft`,
                          { method: "POST", token: session.accessToken },
                        );
                        setResolutionInput(draft.proposed_summary);
                        setFeedback(draft.disclaimer);
                      } catch (err) {
                        setError(err instanceof ApiError ? err.message : "Could not load the checklist.");
                      } finally {
                        setAiDrafting(false);
                      }
                    }}
                    className="btn mt-4 cursor-pointer rounded-panel border border-white/40 bg-transparent text-[13px] text-white hover:bg-white/10"
                  >
                    {aiDrafting ? "Preparing checklist…" : "Get inspection checklist"}
                  </button>
                  <label htmlFor="fix" className="mt-5 mb-1.5 block font-semibold">
                    What was fixed
                  </label>
                  <textarea
                    id="fix"
                    rows={4}
                    required
                    minLength={5}
                    value={resolutionInput}
                    onChange={(e) => setResolutionInput(e.target.value)}
                    className="input focus-visible:outline-white"
                  />
                  <label htmlFor="proof" className="mt-4 mb-1.5 block font-semibold">
                    Proof or work order number (optional)
                  </label>
                  <input
                    id="proof"
                    type="text"
                    value={resolutionEvidence}
                    onChange={(e) => setResolutionEvidence(e.target.value)}
                    className="input focus-visible:outline-white"
                  />
                  <button
                    type="submit"
                    disabled={submitting}
                    className="btn mt-5 w-full cursor-pointer rounded-panel bg-white text-ink hover:bg-brand-100 focus-visible:outline-white"
                  >
                    {submitting
                      ? "Sending"
                      : evidenceReviewRequired ? "Submit for verification" : "Send fix to the citizen"}
                  </button>
                </form>
              )}
            </section>
            )}

            {verification?.available && session && (
              <ExecutionReview
                key={complaintId}
                workspace={verification}
                path={executionPath}
                token={session.accessToken}
                actorId={session.actorId}
                canReview={session.role === "supervisor"}
                canUpload={["awaiting_review", "under_review", "reopened"].includes(detail.status)}
                onChange={loadDetail}
                onUnauthorized={logout}
              />
            )}

            {viewTab === "workspace" && slaSection}

            {priorityData && (
              <section className="text-[14px] leading-6">
                <SectionTitle>Priority &amp; sentiment</SectionTitle>
                <p className="mt-3 text-[16px] font-semibold">
                  Score: {(priorityData.breakdown.priority_score * 100).toFixed(0)} / 100
                  {priorityData.sentiment_label && ` · ${humanize(priorityData.sentiment_label)}`}
                </p>
                <p className="mt-1 text-[13px] text-iron">{priorityData.breakdown.explanation}</p>
              </section>
            )}

            <section className="text-[14px] leading-6">
              <SectionTitle>Assignment and work orders</SectionTitle>
              {canAct && <form
                className="mt-3 space-y-3 rounded-control border border-brand-100 p-4"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!session?.accessToken) return;
                  void (async () => {
                    setSubmitting(true);
                    setError(null);
                    try {
                      await apiFetch(`/staff/complaints/${complaintId}/work-orders`, {
                        method: "POST",
                        token: session.accessToken,
                        body: {
                          target_department: woDepartment || null,
                          prerequisites: woPrerequisite ? [woPrerequisite] : [],
                          mandatory: woMandatory,
                          title: woTitle.trim(),
                          instructions: woInstructions.trim(),
                          priority: detail.urgency,
                        },
                      });
                      setWoTitle("");
                      setWoInstructions("");
                      setFeedback("Work order created. Its delivery status is shown below.");
                      await loadDetail();
                    } catch (err) {
                      setError(err instanceof ApiError ? err.message : "Work order failed.");
                    } finally {
                      setSubmitting(false);
                    }
                  })();
                }}
              >
                <input
                  type="text"
                  required
                  minLength={3}
                  value={woTitle}
                  onChange={(e) => setWoTitle(e.target.value)}
                  placeholder="Work order title (e.g. Repair main valve)"
                  className="input text-[13px]"
                />
                <textarea
                  rows={2}
                  required
                  minLength={5}
                  value={woInstructions}
                  onChange={(e) => setWoInstructions(e.target.value)}
                  placeholder="Field instructions"
                  className="input text-[13px]"
                />
                {session?.role === "supervisor" && (
                  <label className="block">
                    Task department
                    <select className="input" value={woDepartment}
                      onChange={(event) => setWoDepartment(event.target.value)}>
                      <option value="">Complaint department</option>
                      {departments.map((dept) => <option value={dept.department_code}
                        key={dept.department_code}>{dept.department_name}</option>)}
                    </select>
                  </label>
                )}
                <label className="block">
                  Prerequisite
                  <select className="input" value={woPrerequisite}
                    onChange={(event) => setWoPrerequisite(event.target.value)}>
                    <option value="">Independent task</option>
                    {workOrders.map((task) => <option value={task.work_order_id}
                      key={task.work_order_id}>{task.title}</option>)}
                  </select>
                </label>
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={woMandatory}
                    onChange={(event) => setWoMandatory(event.target.checked)} />
                  Required before resolution
                </label>
                <button type="submit" disabled={submitting} className="btn btn-primary w-full">
                  {submitting ? "Dispatching…" : "Dispatch work order"}
                </button>
              </form>}
              {workOrders.length > 0 && (
                <ul className="mt-3 space-y-2 text-[14px]">
                  {workOrders.map((wo) => (
                    <li key={wo.work_order_id} className="rounded-control border border-brand-100 p-3">
                      <div className="font-semibold">
                        {wo.work_order_ref} · {wo.title}
                      </div>
                      <div className="text-iron">
                        {wo.department_code.toUpperCase()} · {humanize(wo.task_state?.status || wo.status)}
                        {wo.task_state?.due_at && ` · Due ${formatDateTime(wo.task_state.due_at)}`}
                        {wo.task_state?.assigned_officer_id && ` · Owner ${wo.task_state.assigned_officer_id}`}
                        {wo.task_state && wo.task_state.blocked_by.length > 0 &&
                          ` · Blocked by ${wo.task_state.blocked_by.length} prerequisite(s)`}
                        {wo.task_state?.transfer_frozen && " · Senior intervention required (transfer frozen)"}
                      </div>
                      {wo.task_state && !["blocked", "completed", "cancelled"].includes(wo.task_state.status)
                        && canAct && session?.role === "supervisor" && (
                          <form className="mt-2 space-y-2" onSubmit={(event) => {
                            event.preventDefault();
                            const form = new FormData(event.currentTarget);
                            void runAction(`/staff/work-orders/${wo.work_order_id}`,
                              { action: "verify", reason: form.get("reason") },
                              "Task completion verified.", undefined, "PATCH");
                          }}>
                            <label className="block" htmlFor={`task-note-${wo.work_order_id}`}>
                              Verification note
                            </label>
                            <input type="text" name="reason" required minLength={3}
                              id={`task-note-${wo.work_order_id}`} className="input" />
                            <button className="btn btn-ghost" disabled={submitting}
                              type="submit">Verify work task</button>
                          </form>
                        )}
                      {wo.task_state && !wo.task_state.transfer_frozen
                        && !["completed", "cancelled"].includes(wo.task_state.status)
                        && canAct && session?.role === "supervisor" && (
                          <form className="mt-2 space-y-2 border-t border-brand-100 pt-2" onSubmit={(event) => {
                            event.preventDefault();
                            const form = new FormData(event.currentTarget);
                            void runAction(
                              `/staff/work-orders/${wo.work_order_id}`,
                              {
                                action: "transfer",
                                department_code: String(form.get("department_code") || "").trim(),
                                reason: String(form.get("reason") || "").trim(),
                              },
                              "Work order transfer submitted.",
                              undefined,
                              "PATCH",
                            );
                          }}>
                            <div className="grid gap-2 sm:grid-cols-2">
                              <input type="text" name="department_code" required minLength={2}
                                placeholder="Target dept code (e.g. d002)" className="input" />
                              <input type="text" name="reason" required minLength={3}
                                placeholder="Hand-off reason" className="input" />
                            </div>
                            <button className="btn btn-ghost" disabled={submitting}
                              type="submit">Transfer task</button>
                          </form>
                        )}
                    </li>
                  ))}
                </ul>
              )}
              {webhookDeliveries.length > 0 && (
                <div className="mt-3 text-[14px] text-iron">
                  Latest message to the department: {humanize(webhookDeliveries[0].delivery_status)}
                  {webhookDeliveries[0].is_simulated && " (simulated, no real system was contacted)"}
                  {webhookDeliveries[0].error_code && `: ${humanize(webhookDeliveries[0].error_code)}`}
                </div>
              )}
              <div className="mt-4">
                <Link
                  href={`/track/${complaintId}/trace`}
                  className="text-link text-[13px] font-semibold"
                >
                  Open public read-only trace →
                </Link>
              </div>
              {session?.accessToken && (
                <EscalationPanel
                  endpoint={`/staff/complaints/${complaintId}/escalations`}
                  token={session.accessToken}
                  staffView={true}
                  onUnauthorized={logout}
                />
              )}
            </section>

            {/* An administrator may look at a case. Only its officers and supervisors act on it. */}
            {canAct && (<section>
              <SectionTitle>Other actions</SectionTitle>
              {session?.role === "supervisor" && (
                <div className="mt-3 mb-4">
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => {
                      if (!session?.accessToken) return;
                      void (async () => {
                        setSubmitting(true);
                        setError(null);
                        try {
                          const res = await apiFetch<{
                            assigned: boolean;
                            assigned_officer_id: string | null;
                            explanation: string;
                          }>(`/staff/complaints/${complaintId}/auto-assign`, {
                            method: "POST",
                            token: session.accessToken,
                          });
                          setFeedback(res.explanation);
                          await loadDetail();
                        } catch (err) {
                          setError(err instanceof ApiError ? err.message : "Auto-assign failed.");
                        } finally {
                          setSubmitting(false);
                        }
                      })();
                    }}
                    className="btn btn-primary w-full"
                  >
                    Deterministic Auto-Assign (Workload-Aware)
                  </button>
                </div>
              )}
              <div className="mt-3 divide-y divide-brand-200 border-y border-brand-200">
                <Disclosure title="Assign to a department" group="actions">
                  <form
                    className="space-y-4"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void runAction(
                        `/complaints/${complaintId}/assign`,
                        { department_code: deptInput, officer_id: officerInput.trim() || null },
                        "The complaint was assigned.",
                      );
                    }}
                  >
                    <Field id="dept" label="Department">
                      <MasterSelect
                        id="dept"
                        required
                        empty="Choose a department"
                        options={departments.map((d) => [d.department_code, d.department_name])}
                        value={deptInput}
                        onChange={setDeptInput}
                      />
                    </Field>
                    <Field id="officer" label="Officer ID (optional)">
                      <input
                        id="officer"
                        type="text"
                        value={officerInput}
                        onChange={(e) => setOfficerInput(e.target.value)}
                        className="input"
                      />
                    </Field>
                    <button type="submit" disabled={submitting} className="btn btn-primary">
                      Assign
                    </button>
                  </form>
                </Disclosure>

                <Disclosure title="Ask the citizen a question" group="actions">
                  <form
                    className="space-y-4"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void runAction(
                        `/complaints/${complaintId}/request-clarification`,
                        { question: clarificationInput.trim() },
                        "Your question was sent to the citizen.",
                        () => setClarificationInput(""),
                      );
                    }}
                  >
                    <Field id="question" label="Your question" hint="The citizen reads this.">
                      <textarea
                        id="question"
                        rows={3}
                        required
                        minLength={5}
                        value={clarificationInput}
                        onChange={(e) => setClarificationInput(e.target.value)}
                        className="input"
                      />
                    </Field>
                    <button type="submit" disabled={submitting} className="btn btn-primary">
                      Send question
                    </button>
                  </form>
                </Disclosure>

                <Disclosure title="Add a staff note" group="actions">
                  <form
                    className="space-y-4"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void runAction(
                        `/complaints/${complaintId}/notes`,
                        { body: noteInput.trim() },
                        "Your note was saved.",
                        () => setNoteInput(""),
                      );
                    }}
                  >
                    <Field id="note" label="Note" hint="Only staff can read this.">
                      <textarea
                        id="note"
                        rows={3}
                        required
                        minLength={3}
                        value={noteInput}
                        onChange={(e) => setNoteInput(e.target.value)}
                        className="input"
                      />
                    </Field>
                    <button type="submit" disabled={submitting} className="btn btn-primary">
                      Save note
                    </button>
                  </form>
                </Disclosure>

                <Disclosure title="Group as an incident" group="actions">
                  <form
                    className="space-y-4"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void runAction(
                        "/incidents",
                        {
                          title: incidentTitle.trim(),
                          category_code: detail.category_code,
                          jurisdiction: incidentJurisdiction.trim(),
                          locality: detail.location,
                          initial_complaint_id: detail.complaint_id,
                          linking_reason: "Officer grouped incident from detail console.",
                        },
                        "A new incident was made with this complaint in it.",
                        () => setIncidentTitle(""),
                      );
                    }}
                  >
                    <Field
                      id="incidentTitle"
                      label="Incident name"
                      hint="For example: Water leak, Shivaji Nagar"
                    >
                      <input
                        id="incidentTitle"
                        type="text"
                        required
                        minLength={5}
                        value={incidentTitle}
                        onChange={(e) => setIncidentTitle(e.target.value)}
                        className="input"
                      />
                    </Field>
                    <Field id="incidentArea" label="Area">
                      <input
                        id="incidentArea"
                        type="text"
                        required
                        value={incidentJurisdiction}
                        onChange={(e) => setIncidentJurisdiction(e.target.value)}
                        className="input"
                      />
                    </Field>
                    <button type="submit" disabled={submitting} className="btn btn-primary">
                      Make incident
                    </button>
                  </form>
                </Disclosure>

                <Disclosure title="Change status" group="actions">
                  <form
                    className="space-y-4"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void runAction(
                        `/complaints/${complaintId}/status`,
                        { status: statusInput, reason: statusReason.trim() },
                        "The status was changed.",
                        () => setStatusReason(""),
                      );
                    }}
                  >
                    <Field
                      id="newStatus"
                      label="New status"
                      hint="Confidential cases need a supervisor to mark them resolved."
                    >
                      <select
                        id="newStatus"
                        value={statusInput}
                        onChange={(e) => setStatusInput(e.target.value as ComplaintStatus)}
                        className="input"
                      >
                        <option value="under_review">Under review</option>
                        <option value="resolved">Resolved</option>
                        <option value="reopened">Reopened</option>
                        <option value="closed">Closed</option>
                      </select>
                    </Field>
                    <Field id="reason" label="Reason">
                      <input
                        id="reason"
                        type="text"
                        required
                        minLength={3}
                        value={statusReason}
                        onChange={(e) => setStatusReason(e.target.value)}
                        className="input"
                      />
                    </Field>
                    <button type="submit" disabled={submitting} className="btn btn-primary">
                      Change status
                    </button>
                  </form>
                </Disclosure>

                <Disclosure title="Escalate to a supervisor" group="actions">
                  <form
                    className="space-y-4"
                    onSubmit={(e) => {
                      e.preventDefault();
                      void runAction(
                        `/complaints/${complaintId}/escalate`,
                        { reason: escalationInput.trim() },
                        "The complaint was sent to a supervisor.",
                        () => setEscalationInput(""),
                      );
                    }}
                  >
                    <Field id="escalation" label="Why does a supervisor need to see it?">
                      <textarea
                        id="escalation"
                        rows={3}
                        required
                        minLength={5}
                        value={escalationInput}
                        onChange={(e) => setEscalationInput(e.target.value)}
                        className="input"
                      />
                    </Field>
                    <button type="submit" disabled={submitting} className="btn btn-primary">
                      Escalate
                    </button>
                  </form>
                </Disclosure>
              </div>
            </section>)}
          </div>
        </div>
        </div>
      )}
    </AppShell>
  );
}
