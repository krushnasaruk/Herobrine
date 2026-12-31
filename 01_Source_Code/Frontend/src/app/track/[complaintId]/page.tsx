"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams, useSearchParams } from "next/navigation";
import { CheckCircle2, Hourglass, type LucideIcon, Wrench } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { CommunityPhoto } from "@/components/CommunityPhoto";
import { Progress } from "@/components/Progress";
import { Field, ListSkeleton, Notice, SectionTitle } from "@/components/ui";
import { EscalationPanel } from "@/components/EscalationPanel";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useCategoryNames } from "@/lib/citizen";
import { useCitizenLanguage } from "@/lib/citizenLanguage";
import {
  CHANNEL_LABEL,
  LANGUAGE_LABEL,
  UPDATE_LABEL,
  citizenConfirmed,
  citizenProgress,
  humanize,
} from "@/lib/format";
import { PendingPolicyQuestions } from "@/components/PolicyQuestions";
import { CitizenComplaintDetail, CitizenComplaintSummary, IncidentProofRecord } from "@/lib/types";

interface Sharing {
  is_public: boolean;
  upvotes: number;
  downvotes: number;
  has_photo: boolean;
}

const MY_UPDATE_LABEL: Record<string, string> = {
  ...UPDATE_LABEL,
  clarification_response: "Your answer",
  resolution_dispute: "You said it is not fixed",
};

const WORK_STATE: Record<string, [LucideIcon, string, string]> = {
  completed: [CheckCircle2, "text-ok", "Finished"],
  blocked: [Hourglass, "text-warn", "Waits for another department to finish first"],
  other: [Wrench, "text-brand", "At work"],
};

export default function CitizenComplaintDetailPage() {
  const params = useParams<{ complaintId: string }>();
  const complaintId = String(params.complaintId || "");
  const { session, logout, eventSeq } = useAuth();
  const { t, day, dayAndTime } = useCitizenLanguage();
  const { categoryName } = useCategoryNames();
  const [sharing, setSharing] = useState<Sharing | null>(null);

  const [detail, setDetail] = useState<CitizenComplaintDetail | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [clarificationText, setClarificationText] = useState("");
  const [disputeReason, setDisputeReason] = useState("");
  // "No" was already said in the message that the problem is solved.
  const [disputing, setDisputing] = useState(useSearchParams().get("fixed") === "no");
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
        onCached: setDetail,
        token: session.accessToken,
        onUnauthorized: logout,
      });
      setDetail(res);
      setError(null);
      apiFetch<Sharing>(`/citizen/complaints/${complaintId}/community`, { token: session.accessToken })
        .then(setSharing)
        .catch(() => {});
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
      <Field id="disputeReason" label={t("What is still wrong?")} hint={t("We send this to the department and reopen the complaint.")}>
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
          {t(submitting ? "Sending" : "Reopen the complaint")}
        </button>
        <button
          type="button"
          disabled={submitting}
          onClick={() => setDisputing(false)}
          className="btn text-link cursor-pointer"
        >
          {t("Cancel")}
        </button>
      </div>
    </form>
  );

  return (
    <AppShell
      allowedRoles={["student"]}
      back={{ href: "/track/complaints", label: t("My complaints") }}
      title={detail ? categoryName(detail.category_code, detail.category_label) : t("Your complaint")}
      subtitle={
        <span>
          {complaintId}
          {detail && ` · ${t("Sent")} ${day(detail.created_at)}`}
        </span>
      }
      lead={
        detail && (
          <div className="max-w-[900px]">
            <Progress status={shownStatus} />
            <p className="mt-4 text-[16px] leading-7">{t(citizenProgress(shownStatus).next)}</p>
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
          {t(error)}
        </Notice>
      )}
      {notice && <Notice tone="success">{t(notice)}</Notice>}

      {!detail ? (
        !error && <ListSkeleton label={t("Loading")} />
      ) : (
        <>
          {detail.status === "clarification_requested" && (
            <section className="rounded-panel bg-brand-pale p-6 md:p-9">
              <h2 className="text-[24px] leading-8 font-semibold tracking-[-0.025em]">
                {t("The officer has a question for you.")}
              </h2>
              {question && (
                <p className="mt-3 max-w-[65ch] text-[18px] leading-8 whitespace-pre-wrap">
                  {question.body}
                </p>
              )}
              <form onSubmit={submitClarification} className="mt-6 max-w-[680px]">
                <Field id="answer" label={t("Your answer")}>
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
                  {t(submitting ? "Sending" : "Send answer")}
                </button>
              </form>
            </section>
          )}

          {detail.status === "resolution_proposed" && (
            <section className="rounded-panel bg-brand-pale p-6 md:p-9">
              <h2 className="text-[24px] leading-8 font-semibold tracking-[-0.025em]">{t("Is the problem fixed?")}</h2>
              <p className="mt-3 max-w-[65ch] text-[18px] leading-8 whitespace-pre-wrap">
                {detail.resolution_summary || t("The officer says the problem is fixed.")}
              </p>
              <p className="mt-2 max-w-[65ch] text-[15px] leading-6 text-iron">
                {t("Please look at the place first. If you say no, we ask why and reopen it.")}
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
                    {t("Yes, it is fixed")}
                  </button>
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => setDisputing(true)}
                    className="btn btn-nav min-h-[56px]"
                  >
                    {t("No, it is not fixed")}
                  </button>
                </div>
              )}
            </section>
          )}

          <div className="grid gap-x-20 gap-y-12 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
            <section>
              <SectionTitle>{t("Updates")}</SectionTitle>
              {detail.updates.length === 0 ? (
                <p className="mt-4 max-w-[60ch] text-[16px] leading-7 text-iron">
                  {t("Your complaint is waiting for an officer to read it. Their questions and the fix will appear here.")}
                </p>
              ) : (
                <ol className="mt-5 border-l-2 border-brand-200">
                  {detail.updates.map((u) => (
                    <li key={u.id} className="pb-7 pl-6 last:pb-0">
                      <h3 className="text-[16px] font-semibold">
                        {t(MY_UPDATE_LABEL[u.entry_type] ?? humanize(u.entry_type))}
                      </h3>
                      <p className="text-[15px] text-iron">{dayAndTime(u.created_at)}</p>
                      <p className="mt-2 max-w-[65ch] text-[16px] leading-7 whitespace-pre-wrap">
                        {u.body}
                      </p>
                    </li>
                  ))}
                </ol>
              )}

              {(detail.status === "resolved" || detail.status === "closed") && (
                <div className="mt-10 rounded-panel border border-brand-200 bg-surface p-6">
                  <h3 className="text-[20px] font-semibold tracking-[-0.02em]">{t("How well was it fixed?")}</h3>
                  <p className="mt-1 text-[15px] text-iron">
                    {t("Your rating is optional and does not reopen the complaint.")}
                  </p>
                  {fbSubmitted ? (
                    <p className="mt-3 text-[16px] font-semibold text-iron">
                      {t("Thank you. Your rating: {} of 5", fbSubmitted.rating)}
                      {fbSubmitted.comment && `. "${fbSubmitted.comment}"`}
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
                            className={`rounded-control px-3.5 py-2 text-[15px] font-semibold ${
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
                        aria-label={t("Your comment")}
                        placeholder={t("Your comment")}
                        className="input text-[16px]"
                      />
                      <button type="submit" disabled={submitting} className="btn btn-primary">
                        {t(submitting ? "Sending" : "Send rating")}
                      </button>
                    </form>
                  )}
                </div>
              )}

              {detail.status === "resolved" && (
                <div className="mt-10 border-t border-brand-200 pt-6">
                  <h3 className="text-[20px] font-semibold tracking-[-0.02em]">{t("Has the problem come back?")}</h3>
                  {disputing ? (
                    disputeForm
                  ) : (
                    <button
                      type="button"
                      onClick={() => setDisputing(true)}
                      className="btn btn-ghost mt-4"
                    >
                      {t("No, it is not fixed")}
                    </button>
                  )}
                </div>
              )}
            </section>

            <section>
              {(detail.work.length > 0 || session?.accessToken) && (
                <div className="mb-8 space-y-6 empty:hidden">
                  {session?.accessToken && (
                    <EscalationPanel
                      key={eventSeq}
                      endpoint={`/citizen/complaints/${complaintId}/escalations`}
                      token={session.accessToken}
                      staffView={false}
                      onUnauthorized={logout}
                    />
                  )}
                  {detail.work.length > 0 && (
                    <section className="space-y-4 rounded-panel border border-brand-200 p-5 text-[15px] leading-6">
                      <SectionTitle>{t("Who works on it")}</SectionTitle>
                      <ol className="space-y-4">
                        {detail.work.map((part, i) => {
                          const [Icon, tone, label] = WORK_STATE[part.state] ?? WORK_STATE.other;
                          return (
                            <li key={`${part.department_name}-${i}`} className="flex items-start gap-3">
                              <Icon aria-hidden className={`mt-0.5 size-5 shrink-0 ${tone}`} />
                              <span>
                                <span className="font-semibold">{t(part.department_name)}</span>
                                <span className="block text-iron">
                                  {t(label)}
                                  {part.due_at && part.state !== "completed" && `. ${t("Until {}", day(part.due_at))}`}
                                </span>
                              </span>
                            </li>
                          );
                        })}
                      </ol>
                    </section>
                  )}
                </div>
              )}
              <SectionTitle>{t("What you wrote")}</SectionTitle>
              <p className="mt-4 text-[16px] leading-7 whitespace-pre-wrap">{detail.description}</p>
              {sharing?.has_photo && (
                <CommunityPhoto
                  path={`/citizen/complaints/${complaintId}/photo`}
                  token={session?.accessToken}
                  alt={t("Your photo")}
                  className="mt-4 max-h-96 w-full rounded-panel bg-surface object-contain"
                />
              )}
              <dl className="mt-6 space-y-4 text-[16px]">
                {(
                  [
                    ["Place", detail.location],
                    [
                      "Support",
                      !sharing
                        ? "–"
                        : sharing.is_public
                          ? `${t("Upvote")} ${sharing.upvotes} · ${t("Downvote")} ${sharing.downvotes}`
                          : t("Private, not in the area feed"),
                    ],
                    ["Urgency", t(humanize(detail.urgency))],
                    [
                      "Department",
                      t(
                        detail.assigned_department_name ||
                          detail.assigned_department_code?.toUpperCase() ||
                          "Not chosen yet",
                      ),
                    ],
                    ["First deadline", detail.sla_due_at ? day(detail.sla_due_at) : t("No date yet")],
                    ["Sent from", t(CHANNEL_LABEL[detail.originating_channel])],
                    ["Language", t(LANGUAGE_LABEL[detail.language])],
                  ] as const
                ).map(([term, value]) => (
                  <div key={term}>
                    <dt className="text-[15px] text-iron">{t(term)}</dt>
                    <dd className="font-semibold first-letter:uppercase">{value}</dd>
                  </div>
                ))}
              </dl>
              <div className="mt-6 border-t border-brand-200 pt-5 space-y-4">
                <h3 className="text-[16px] font-semibold tracking-[-0.02em]">
                  {t("Attached files")} ({citizenProofs.length})
                </h3>
                {citizenProofs.length > 0 ? (
                  <ul className="space-y-2 text-[15px]">
                    {citizenProofs.map((p) => (
                      <li key={p.proof_id} className="rounded-control border border-brand-100 bg-surface p-3">
                        <div className="font-semibold">
                          {humanize(p.media_kind)} · {p.filename} ({Math.max(1, Math.round(p.byte_count / 1024))} KB)
                        </div>
                        <div className="mt-0.5 text-iron">{p.decoded_analysis.summary}</div>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-[15px] text-iron">
                    {t("You can add a photo, video or voice recording for the officer.")}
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
                          setNotice("The file was sent to the officer.");
                          await loadDetail();
                        } catch (err) {
                          setError(err instanceof ApiError ? err.message : "The file was not sent. Please try again.");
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
                      aria-label={t("Choose a file")}
                      disabled={submitting}
                      onChange={(e) => setProofFile(e.currentTarget.files?.[0] ?? null)}
                      className="input text-[15px]"
                    />
                    <input
                      type="text"
                      value={proofCaption}
                      disabled={submitting}
                      onChange={(e) => setProofCaption(e.target.value)}
                      aria-label={t("What the file shows")}
                      placeholder={t("What the file shows")}
                      maxLength={300}
                      className="input text-[15px]"
                    />
                    <button type="submit" disabled={!proofFile || submitting} className="btn btn-ghost text-[15px]">
                      {t(submitting ? "Sending" : "Send file")}
                    </button>
                  </form>
                )}
              </div>

            </section>
          </div>
        </>
      )}
    </AppShell>
  );
}
