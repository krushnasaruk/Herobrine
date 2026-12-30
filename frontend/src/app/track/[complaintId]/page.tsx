"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { Progress } from "@/components/Progress";
import { Field, ListSkeleton, Notice, SectionTitle } from "@/components/ui";
import { EscalationPanel } from "@/components/EscalationPanel";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import {
  CHANNEL_LABEL,
  LANGUAGE_LABEL,
  UPDATE_LABEL,
  citizenConfirmed,
  citizenProgress,
  formatDate,
  formatDateTime,
  humanize,
  shortCategory,
} from "@/lib/format";
import { PendingPolicyQuestions } from "@/components/PolicyQuestions";
import { CitizenComplaintDetail, CitizenComplaintSummary, IncidentProofRecord } from "@/lib/types";

const MY_UPDATE_LABEL: Record<string, string> = {
  ...UPDATE_LABEL,
  clarification_response: "Your answer",
  resolution_dispute: "You said it is not fixed",
};

export default function CitizenComplaintDetailPage() {
  const params = useParams<{ complaintId: string }>();
  const complaintId = String(params.complaintId || "");
  const { session, logout, eventSeq } = useAuth();

  const [detail, setDetail] = useState<CitizenComplaintDetail | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [clarificationText, setClarificationText] = useState("");
  const [disputeReason, setDisputeReason] = useState("");
  const [disputing, setDisputing] = useState(false);
  const [fbRating, setFbRating] = useState(5);
  const [fbComment, setFbComment] = useState("");
  const [fbSubmitted, setFbSubmitted] = useState<{ rating: number; comment: string | null } | null>(
    null,
  );
  const [citizenProofs, setCitizenProofs] = useState<IncidentProofRecord[]>([]);
  const [proofFile, setProofFile] = useState<File | null>(null);
  const [proofCaption, setProofCaption] = useState("");

  const loadDetail = useCallback(async () => {
    if (!session?.accessToken || !complaintId) return;
    try {
      const res = await apiFetch<CitizenComplaintDetail>(`/citizen/complaints/${complaintId}`, {
        token: session.accessToken,
        onUnauthorized: logout,
      });
      setDetail(res);
      setError(null);
      apiFetch<IncidentProofRecord[]>(`/citizen/complaints/${complaintId}/proofs`, {
        token: session.accessToken,
      })
        .then((items) => setCitizenProofs(items))
        .catch(() => {});
      if (res.status === "resolved" || res.status === "closed") {
        apiFetch<{ rating: number; comment: string | null } | null>(
          `/citizen/complaints/${complaintId}/feedback`,
          { token: session.accessToken },
        )
          .then((fb) => {
            if (fb) setFbSubmitted(fb);
          })
          .catch(() => {});
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not load this complaint. Please try again.");
    }
  }, [session?.accessToken, complaintId, logout]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail, eventSeq]);

  const submitClarification = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!session?.accessToken || submitting) return;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      await apiFetch(`/citizen/complaints/${complaintId}/clarify`, {
        method: "POST",
        token: session.accessToken,
        body: { response_text: clarificationText },
        onUnauthorized: logout,
      });
      setClarificationText("");
      setNotice("Your answer was sent to the officer.");
      await loadDetail();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Your answer was not sent. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  const confirmResolution = async () => {
    if (!session?.accessToken || submitting) return;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiFetch<CitizenComplaintSummary>(`/citizen/complaints/${complaintId}/resolution/confirm`, {
        method: "POST",
        token: session.accessToken,
        onUnauthorized: logout,
      });
      setNotice(
        res.status === "resolved"
          ? "Thank you. This complaint is now closed as fixed."
          : "Thank you. Your answer is saved.",
      );
      await loadDetail();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Your reply was not saved. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  const disputeResolution = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!session?.accessToken || submitting) return;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      await apiFetch(`/citizen/complaints/${complaintId}/resolution/dispute`, {
        method: "POST",
        token: session.accessToken,
        body: { reason: disputeReason },
        onUnauthorized: logout,
      });
      setDisputeReason("");
      setDisputing(false);
      setNotice("Your complaint is open again. An officer will look at it.");
      await loadDetail();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Your reply was not saved. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  const shownStatus = detail && citizenConfirmed(detail) ? "fix_confirmed" : (detail?.status ?? "");
  const question = detail?.updates.findLast((u) => u.entry_type === "clarification_request");

  const disputeForm = (
    <form onSubmit={disputeResolution} className="mt-6 max-w-[680px]">
      <Field id="disputeReason" label="What is still wrong?" hint="An officer reads this and looks again.">
        <textarea
          id="disputeReason"
          rows={3}
          required
          minLength={5}
          autoFocus
          value={disputeReason}
          onChange={(e) => setDisputeReason(e.target.value)}
          className="input"
        />
      </Field>
      <div className="mt-4 flex flex-wrap gap-3">
        <button type="submit" disabled={submitting} className="btn btn-primary">
          {submitting ? "Sending" : "Send and reopen"}
        </button>
        <button
          type="button"
          disabled={submitting}
          onClick={() => setDisputing(false)}
          className="btn text-link cursor-pointer"
        >
          Cancel
        </button>
      </div>
    </form>
  );

  return (
    <AppShell
      allowedRoles={["student"]}
      back={{ href: "/track", label: "My complaints" }}
      title={detail ? shortCategory(detail.category_label) : "Your complaint"}
      subtitle={
        <span className="tabular-nums">
          {complaintId}
          {detail && `, sent ${formatDate(detail.created_at)}`}
        </span>
      }
      lead={
        detail && (
          <div className="max-w-[900px]">
            <Progress status={shownStatus} />
            <p className="mt-4 text-[18px] leading-7">{citizenProgress(shownStatus).next}</p>
          </div>
        )
      }
    >
      {detail?.effective_policy && session?.accessToken && (
        <PendingPolicyQuestions key={detail.effective_policy.version} effective={detail.effective_policy}
          complaintId={complaintId} token={session.accessToken} onSave={loadDetail} />
      )}
      {error && (
        <Notice tone="error" onRetry={detail ? undefined : () => void loadDetail()}>
          {error}
        </Notice>
      )}
      {notice && <Notice tone="success">{notice}</Notice>}

      {!detail ? (
        !error && <ListSkeleton label="Loading your complaint" />
      ) : (
        <>
          {detail.status === "clarification_requested" && (
            <section className="rounded-[4px] bg-brand-pale p-6 md:p-9">
              <h2 className="text-[28px] leading-9 font-bold tracking-tight">
                The officer has a question
              </h2>
              {question && (
                <p className="mt-3 max-w-[65ch] text-[20px] leading-8 whitespace-pre-wrap">
                  {question.body}
                </p>
              )}
              <form onSubmit={submitClarification} className="mt-6 max-w-[680px]">
                <Field id="answer" label="Your answer">
                  <textarea
                    id="answer"
                    rows={3}
                    required
                    minLength={2}
                    value={clarificationText}
                    onChange={(e) => setClarificationText(e.target.value)}
                    className="input"
                  />
                </Field>
                <button type="submit" disabled={submitting} className="btn btn-primary mt-4">
                  {submitting ? "Sending" : "Send answer"}
                </button>
              </form>
            </section>
          )}

          {detail.status === "resolution_proposed" && (
            <section className="rounded-[4px] bg-brand-pale p-6 md:p-9">
              <h2 className="text-[28px] leading-9 font-bold tracking-tight">Is it really fixed?</h2>
              <p className="mt-3 max-w-[65ch] text-[20px] leading-8 whitespace-pre-wrap">
                {detail.resolution_summary || "The officer says the problem is fixed."}
              </p>
              {disputing ? (
                disputeForm
              ) : (
                <div className="mt-6 grid max-w-[680px] gap-3 sm:grid-cols-2">
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => void confirmResolution()}
                    className="btn btn-primary min-h-[56px]"
                  >
                    Yes, it is fixed
                  </button>
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => setDisputing(true)}
                    className="btn btn-nav min-h-[56px]"
                  >
                    No, it is not fixed
                  </button>
                </div>
              )}
            </section>
          )}

          <div className="grid gap-x-20 gap-y-12 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
            <section>
              <SectionTitle>What has happened</SectionTitle>
              {detail.updates.length === 0 ? (
                <p className="mt-4 max-w-[60ch] text-[18px] leading-7 text-iron">
                  Your complaint is waiting for an officer to read it. Their questions and the fix
                  will appear here.
                </p>
              ) : (
                <ol className="mt-5 border-l-2 border-brand-200">
                  {detail.updates.map((u) => (
                    <li key={u.id} className="pb-7 pl-6 last:pb-0">
                      <h3 className="text-[18px] font-semibold">
                        {MY_UPDATE_LABEL[u.entry_type] ?? humanize(u.entry_type)}
                      </h3>
                      <p className="text-[15px] text-iron">{formatDateTime(u.created_at)}</p>
                      <p className="mt-2 max-w-[65ch] text-[17px] leading-7 whitespace-pre-wrap">
                        {u.body}
                      </p>
                    </li>
                  ))}
                </ol>
              )}

              {(detail.status === "resolved" || detail.status === "closed") && (
                <div className="mt-10 rounded-[4px] border border-brand-200 bg-brand-50/40 p-6">
                  <h3 className="text-[20px] font-bold">Rate your resolution experience</h3>
                  <p className="mt-1 text-[15px] text-iron">
                    Optional feedback after closure. To reopen an unresolved issue, use &ldquo;No,
                    it is not fixed&rdquo; below.
                  </p>
                  {fbSubmitted ? (
                    <p className="mt-3 text-[16px] font-semibold text-brand-700">
                      Thank you! You rated this {fbSubmitted.rating}/5
                      {fbSubmitted.comment ? ` — "${fbSubmitted.comment}"` : "."}
                    </p>
                  ) : (
                    <form
                      className="mt-4 space-y-4"
                      onSubmit={(e) => {
                        e.preventDefault();
                        if (!session?.accessToken || submitting) return;
                        void (async () => {
                          setSubmitting(true);
                          setError(null);
                          try {
                            const saved = await apiFetch<{ rating: number; comment: string | null }>(
                              `/citizen/complaints/${complaintId}/feedback`,
                              {
                                method: "POST",
                                token: session.accessToken,
                                body: { rating: fbRating, comment: fbComment.trim() || null },
                              },
                            );
                            setFbSubmitted(saved);
                            setNotice("Thank you for your feedback!");
                          } catch (err) {
                            setError(
                              err instanceof ApiError ? err.message : "Could not save feedback.",
                            );
                          } finally {
                            setSubmitting(false);
                          }
                        })();
                      }}
                    >
                      <div className="flex flex-wrap gap-2">
                        {[1, 2, 3, 4, 5].map((n) => (
                          <button
                            key={n}
                            type="button"
                            onClick={() => setFbRating(n)}
                            className={`rounded px-3.5 py-2 text-[15px] font-semibold ${
                              fbRating === n ? "bg-brand text-white" : "bg-white text-ink border border-brand-200"
                            }`}
                          >
                            {n} ★
                          </button>
                        ))}
                      </div>
                      <textarea
                        rows={2}
                        value={fbComment}
                        onChange={(e) => setFbComment(e.target.value)}
                        placeholder="Optional feedback comment…"
                        className="input text-[16px]"
                      />
                      <button type="submit" disabled={submitting} className="btn btn-primary">
                        {submitting ? "Submitting…" : "Submit feedback"}
                      </button>
                    </form>
                  )}
                </div>
              )}

              {detail.status === "resolved" && (
                <div className="mt-10 border-t border-brand-200 pt-6">
                  <h3 className="text-[20px] font-bold">Has the problem come back?</h3>
                  {disputing ? (
                    disputeForm
                  ) : (
                    <button
                      type="button"
                      onClick={() => setDisputing(true)}
                      className="btn btn-ghost mt-4"
                    >
                      No, it is not fixed
                    </button>
                  )}
                </div>
              )}
            </section>

            <section>
              <SectionTitle>What you told us</SectionTitle>
              <p className="mt-4 text-[18px] leading-7 whitespace-pre-wrap">{detail.description}</p>
              <dl className="mt-6 space-y-4 text-[17px]">
                {(
                  [
                    ["Place", detail.location],
                    ["Urgency", humanize(detail.urgency)],
                    [
                      "Department",
                      detail.assigned_department_name ||
                        (detail.assigned_department_code
                          ? detail.assigned_department_code.toUpperCase()
                          : "Awaiting assignment"),
                    ],
                    [
                      "Expected SLA",
                      detail.sla_due_at
                        ? `${formatDate(detail.sla_due_at)} (${detail.sla_hours ?? 168}h target)`
                        : "Calculated on assignment",
                    ],
                    ["Sent from", CHANNEL_LABEL[detail.originating_channel]],
                    ["Language", LANGUAGE_LABEL[detail.language]],
                  ] as const
                ).map(([term, value]) => (
                  <div key={term}>
                    <dt className="text-[15px] text-iron">{term}</dt>
                    <dd className="font-semibold first-letter:uppercase">{value}</dd>
                  </div>
                ))}
              </dl>
              <div className="mt-6 border-t border-brand-200 pt-5 space-y-4">
                <h3 className="text-[18px] font-bold">
                  Attached incident proofs ({citizenProofs.length})
                </h3>
                {citizenProofs.length > 0 ? (
                  <ul className="space-y-2 text-[15px]">
                    {citizenProofs.map((p) => (
                      <li key={p.proof_id} className="rounded border border-brand-100 bg-brand-50/40 p-3">
                        <div className="font-semibold">
                          {humanize(p.media_kind)} · {p.filename} ({Math.max(1, Math.round(p.byte_count / 1024))} KB)
                        </div>
                        <div className="mt-0.5 text-iron">{p.decoded_analysis.summary}</div>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-[15px] text-iron">
                    No media proofs uploaded yet. You can attach a photo, video, or audio recording below or via Telegram <code>/proof {complaintId}</code>.
                  </p>
                )}
                {detail.status !== "closed" && detail.status !== "rejected" && citizenProofs.length < 5 && (
                  <form
                    className="space-y-2.5"
                    onSubmit={(e) => {
                      e.preventDefault();
                      if (!session?.accessToken || !proofFile || submitting) return;
                      void (async () => {
                        setSubmitting(true);
                        setError(null);
                        try {
                          const form = new FormData();
                          form.append("file", proofFile);
                          if (proofCaption.trim()) form.append("caption", proofCaption.trim());
                          await apiFetch(`/complaints/${encodeURIComponent(complaintId)}/proofs`, {
                            method: "POST",
                            token: session.accessToken,
                            body: form,
                            onUnauthorized: logout,
                          });
                          setProofFile(null);
                          setProofCaption("");
                          setNotice("Proof uploaded and decoded for the reviewing officer.");
                          await loadDetail();
                        } catch (err) {
                          setError(err instanceof ApiError ? err.message : "Could not upload proof.");
                        } finally {
                          setSubmitting(false);
                        }
                      })();
                    }}
                  >
                    <input
                      type="file"
                      accept="image/jpeg,image/png,image/webp,video/mp4,video/webm,video/quicktime,audio/*"
                      required
                      disabled={submitting}
                      onChange={(e) => setProofFile(e.currentTarget.files?.[0] ?? null)}
                      className="input text-[15px]"
                    />
                    <input
                      type="text"
                      value={proofCaption}
                      disabled={submitting}
                      onChange={(e) => setProofCaption(e.target.value)}
                      placeholder="Optional caption"
                      maxLength={300}
                      className="input text-[15px]"
                    />
                    <button type="submit" disabled={!proofFile || submitting} className="btn btn-ghost text-[15px]">
                      {submitting ? "Uploading…" : "Attach proof"}
                    </button>
                  </form>
                )}
              </div>

              <div className="mt-6 border-t border-brand-200 pt-5">
                <Link
                  href={`/track/${complaintId}/trace`}
                  className="text-link inline-flex items-center text-[16px] font-semibold"
                >
                  View public AI &amp; policy trace →
                </Link>
              </div>
              {session?.accessToken && (
                <EscalationPanel
                  endpoint={`/citizen/complaints/${complaintId}/escalations`}
                  token={session.accessToken}
                  staffView={false}
                  onUnauthorized={logout}
                />
              )}
            </section>
          </div>
        </>
      )}
    </AppShell>
  );
}
