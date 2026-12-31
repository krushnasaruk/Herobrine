"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { LocalPhoto, SpotPhoto, type SpotPhotoValue } from "@/components/SpotPhoto";
import { Field, Notice, PillGroup } from "@/components/ui";
import { useCategoryNames, useCitizenProfile } from "@/lib/citizen";
import { useCitizenLanguage } from "@/lib/citizenLanguage";
import { takeReportStart } from "@/lib/reportStart";
import { readOfflineDraft, removeOfflineDraft, saveOfflineDraft } from "@/lib/offlineDrafts";
import { isConnectionError, useAutoResend } from "@/lib/autoResend";
import { PolicyQuestionInputs } from "@/components/PolicyQuestions";
import type { PolicyAnswer, RuntimePolicyField } from "@/lib/types";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { loadCachedCategories } from "@/lib/masterLists";
import { SpeechTranscriptionResult, WebChatResponse } from "@/lib/types";

type FormLanguage = "en" | "hi" | "mr";

interface CategoryOption {
  category_code: string;
  labels: Record<FormLanguage, string>;
  is_sensitive: boolean | null;
  requires_identity_hiding?: boolean | null;
}

interface AITriageDraftResponse {
  execution_id: string;
  suggested_category_code: string | null;
  location: {
    landmark: string | null;
    locality: string | null;
    taluka: string | null;
    jurisdiction: string | null;
  } | null;
  clarification: { question: string } | null;
}

interface CreatedComplaint {
  complaint_id: string;
  is_public?: boolean;
  photoLost?: boolean;
}

const LANGUAGES: Array<[FormLanguage, string]> = [
  ["en", "English"],
  ["hi", "हिन्दी"],
  ["mr", "मराठी"],
];
const URGENCY = [
  ["low", "Low"],
  ["normal", "Normal"],
  ["high", "High"],
  ["urgent", "Urgent"],
] as const;

// Only has to be unique per citizen. crypto.randomUUID is missing on plain http.
const newSubmissionKey = () => `web-${Date.now()}-${Math.random().toString(36).slice(2)}`;
const newChatId = () => `webchat-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
const CHAT_ID_KEY = "takrarsetu.chat";
const CHAT_WELCOME =
  "Namaskar! Describe your civic grievance in English, Hindi, or Marathi, or upload a voice note.";

const INTAKE_MODES = [
  ["form", "Form"],
  ["chat", "Guided chat and voice"],
] as const;

export default function CitizenSubmitGrievancePage() {
  const { session, logout } = useAuth();
  const { language: pageLanguage, t, dayAndTime } = useCitizenLanguage();
  const { categoryName } = useCategoryNames();
  const { profile, hasAccount, error: profileError } = useCitizenProfile();
  const [photo, setPhoto] = useState<SpotPhotoValue | null>(null);
  const [share, setShare] = useState(true);
  // What neighbours will read: the server hides numbers and addresses in it.
  const [publicText, setPublicText] = useState<string | null>(null);
  const [previewFailed, setPreviewFailed] = useState(false);
  const [previewTry, setPreviewTry] = useState(0);
  const [language, setLanguage] = useState<FormLanguage>("en");
  const [categoryCode, setCategoryCode] = useState("");
  const [categories, setCategories] = useState<CategoryOption[]>([]);
  const [urgency, setUrgency] = useState<(typeof URGENCY)[number][0]>("normal");
  const [location, setLocation] = useState("");
  const [description, setDescription] = useState("");
  const [aiDraft, setAiDraft] = useState<AITriageDraftResponse | null>(null);
  const [reviewStep, setReviewStep] = useState(false);
  // The same key on a retry returns the first complaint instead of filing a second one.
  const submissionKey = useRef("");
  const [created, setCreated] = useState<CreatedComplaint | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [intakeMode, setIntakeMode] = useState<"form" | "chat">("form");
  // Kept for this tab, so reloading the page continues the same conversation.
  const chatSessionId = useRef("");
  // Sent only after the citizen picked a language; otherwise the reply follows what they write.
  const [chatLanguage, setChatLanguage] = useState<FormLanguage | null>(null);
  const [editing, setEditing] = useState<{
    category: string;
    description: string;
    location: string;
  } | null>(null);
  const [chatInput, setChatInput] = useState("");
  const [chatMessages, setChatMessages] = useState<Array<{ role: "citizen" | "assistant"; text: string }>>([
    { role: "assistant", text: CHAT_WELCOME },
  ]);
  const [chatState, setChatState] = useState<WebChatResponse | null>(null);
  const [transcribing, setTranscribing] = useState(false);
  const voiceInputRef = useRef<HTMLInputElement | null>(null);

  const token = session?.accessToken;
  useEffect(() => {
    if (!token) return;
    let active = true;
    loadCachedCategories(token)
      .then((items) => {
        if (active) setCategories(items as unknown as CategoryOption[]);
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof ApiError ? err.message : "We could not load the list of problem types. Please reload the page.");
        }
      });
    return () => {
      active = false;
    };
  }, [token]);

  const [policyFields, setPolicyFields] = useState<RuntimePolicyField[]>([]);
  const [policyAnswers, setPolicyAnswers] = useState<Record<string, PolicyAnswer>>({});
  useEffect(() => {
    if (!categoryCode) return;
    const controller = new AbortController();
    void apiFetch<RuntimePolicyField[]>(`/policy/questions/${encodeURIComponent(categoryCode)}`, {
      signal: controller.signal,
    }).then(setPolicyFields).catch(() => {
      if (!controller.signal.aborted) setPolicyFields([]);
    });
    return () => controller.abort();
  }, [categoryCode]);

  const [restoredDraftKey, setRestoredDraftKey] = useState("");
  const [storageFailed, setStorageFailed] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [chatWaiting, setChatWaiting] = useState(false);
  const offlineKey = `web-report:${session?.actorId || "anonymous"}`;
  useEffect(() => {
    let active = true;
    void readOfflineDraft<{
      description: string; location: string; category: string;
      submissionKey: string; reviewStep?: boolean; waiting?: boolean;
      policyAnswers?: Record<string, PolicyAnswer>;
      language?: FormLanguage; urgency?: (typeof URGENCY)[number][0];
      photo?: SpotPhotoValue | null; share?: boolean;
    }>(offlineKey).then((saved) => {
      if (!active) return;
      const started = takeReportStart();
      // Words just typed on the dashboard start a new report, unless one still waits to be sent.
      if (started && !saved?.waiting) {
        setDescription(started);
        setLanguage(pageLanguage);
      } else if (saved) {
        setDescription(saved.description);
        setLocation(saved.location);
        setCategoryCode(saved.category);
        submissionKey.current = saved.submissionKey;
        setReviewStep(Boolean(saved.reviewStep && saved.submissionKey));
        // The citizen already pressed "Send report" before the connection was lost.
        setWaiting(Boolean(saved.waiting && saved.reviewStep && saved.submissionKey));
        setPolicyAnswers(saved.policyAnswers ?? {});
        setLanguage(saved.language ?? "en");
        setUrgency(saved.urgency ?? "normal");
        setPhoto(saved.photo ?? null);
        setShare(saved.share ?? true);
      } else {
        setLanguage(pageLanguage);
      }
      setRestoredDraftKey(offlineKey);
    });
    return () => { active = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the page language is only the first choice
  }, [offlineKey]);
  useEffect(() => {
    if (restoredDraftKey !== offlineKey || created) return;
    if (!description && !location && !categoryCode) return;
    let active = true;
    void saveOfflineDraft(offlineKey, {
      description, location, category: categoryCode,
      submissionKey: submissionKey.current, reviewStep, policyAnswers, language, urgency, waiting, photo, share,
    }).then((saved) => {
      if (active) setStorageFailed(!saved);
    });
    return () => { active = false; };
  }, [restoredDraftKey, offlineKey, description, location, categoryCode, reviewStep,
    created, policyAnswers, language, urgency, waiting, photo, share]);

  useEffect(() => {
    if (!token) return;
    const stored = sessionStorage.getItem(CHAT_ID_KEY);
    chatSessionId.current = stored ?? newChatId();
    sessionStorage.setItem(CHAT_ID_KEY, chatSessionId.current);
    if (!stored) return;
    let active = true;
    apiFetch<WebChatResponse>(`/intake/web/session/${encodeURIComponent(stored)}`, { token })
      .then((res) => {
        if (!active || res.state === "idle" || res.state === "completed") return;
        setChatState(res);
        setChatMessages([
          { role: "assistant", text: CHAT_WELCOME },
          ...(res.draft?.description
            ? [{ role: "citizen" as const, text: res.draft.description }]
            : []),
          { role: "assistant", text: res.reply },
        ]);
      })
      .catch(() => undefined); // nothing to restore; the citizen simply starts again
    return () => {
      active = false;
    };
  }, [token]);

  const selectedCategory = categories.find((c) => c.category_code === categoryCode);
  const sensitive = Boolean(selectedCategory?.is_sensitive || selectedCategory?.requires_identity_hiding);
  const area = profile?.area;
  // The server takes a complaint from an account only with a photo and its exact place,
  // except for confidential types. Someone who signed in with a code has no such rule.
  const needsPhoto = hasAccount && !sensitive;
  const isPublic = needsPhoto && share;
  const trimmedText = description.trim();

  useEffect(() => {
    if (!reviewStep || !isPublic || !token) return;
    const controller = new AbortController();
    setPublicText(null);
    setPreviewFailed(false);
    apiFetch<{ description: string }>("/community/preview", {
      method: "POST", token, body: { description: trimmedText }, signal: controller.signal,
    })
      .then((res) => setPublicText(res.description))
      .catch(() => {
        if (!controller.signal.aborted) setPreviewFailed(true);
      });
    return () => controller.abort();
  }, [reviewStep, isPublic, token, trimmedText, previewTry]);
  const suggestedCategory = categories.find(
    (c) => c.category_code === aiDraft?.suggested_category_code,
  );

  const handleVoiceUpload = async (file: File, target: "form" | "chat") => {
    setTranscribing(true);
    setError(null);
    try {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("language_hint", language);
      const res = await apiFetch<SpeechTranscriptionResult>("/intake/voice/transcribe", {
        method: "POST",
        body: formData,
      });
      if (res.is_mock) {
        // A demo transcript is not what the citizen said, so it must never enter the complaint.
        setError("Voice notes are not available right now. Please type your complaint.");
        return;
      }
      if (target === "chat") {
        setChatInput(res.transcript);
      } else {
        setDescription((prev) => (prev.trim() ? `${prev.trim()}\n${res.transcript}` : res.transcript));
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not transcribe voice note.");
    } finally {
      setTranscribing(false);
    }
  };

  const sendChatAction = async (action: "message" | "confirm" | "reset" | "edit") => {
    if (busy || !token) return;
    const msg = chatInput.trim();
    if (action === "message" && !msg) return;
    setBusy(true);
    setError(null);
    try {
      if (action === "message") {
        setChatMessages((prev) => [...prev, { role: "citizen", text: msg }]);
        setChatInput("");
      }
      const res = await apiFetch<WebChatResponse>("/intake/web/chat", {
        method: "POST",
        token,
        onUnauthorized: logout,
        body: {
          session_id: chatSessionId.current,
          action,
          message: action === "message" ? msg : undefined,
          language: chatLanguage ?? undefined,
          ...(action === "edit" ? changedFields() : {}),
        },
      });
      setChatState(res);
      setChatWaiting(false);
      setEditing(null);
      if (action === "reset") {
        setChatMessages([{ role: "assistant", text: res.reply }]);
      } else {
        setChatMessages((prev) => [...prev, { role: "assistant", text: res.reply }]);
      }
      if (res.complaint_id) {
        setCreated({ complaint_id: res.complaint_id });
      }
    } catch (err) {
      if (action === "message") {
        setChatInput(msg);
        // Show the message once: it is back in the input for the citizen to send again.
        setChatMessages((prev) => prev.slice(0, -1));
      }
      const lost = action === "confirm" && isConnectionError(err);
      setChatWaiting(lost);
      if (lost) return;
      setError(err instanceof ApiError ? err.message : "Chat intake request failed.");
    } finally {
      setBusy(false);
    }
  };

  /** An account complaint needs a photo, so the checked chat answers continue in the form. */
  const continueInForm = () => {
    const draft = chatState?.draft;
    if (!draft) return;
    setDescription(draft.description ?? "");
    setLocation(draft.location ?? "");
    setCategoryCode(draft.category_code ?? "");
    setUrgency(URGENCY.find(([value]) => value === draft.urgency)?.[0] ?? "normal");
    setLanguage(chatState.language);
    setReviewStep(false);
    setIntakeMode("form");
  };

  // Unchanged text keeps its AI reading, so only real changes are sent.
  const changedFields = () => {
    const draft = chatState?.draft;
    const text = editing?.description.trim();
    const place = editing?.location.trim();
    return {
      category_code:
        editing && editing.category !== draft?.category_code ? editing.category : undefined,
      description: text && text !== draft?.description ? text : undefined,
      location: place && place !== draft?.location ? place : undefined,
    };
  };

  const runAiAssist = async () => {
    if (!session?.accessToken || description.trim().length < 10) {
      setError("Write at least 10 characters first, then we can suggest a type.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await apiFetch<AITriageDraftResponse>("/ai/triage", {
        method: "POST",
        token: session.accessToken,
        onUnauthorized: logout,
        body: JSON.stringify({
          message: description.trim(),
          language_hint: language,
          known_location: location.trim() || null,
        }),
      });
      setAiDraft(res);
      const place = [res.location?.landmark, res.location?.locality, res.location?.taluka]
        .filter(Boolean)
        .join(", ");
      if (place && !location.trim()) {
        setLocation(place);
      }
      const suggested = res.suggested_category_code;
      if (suggested && categories.some((c) => c.category_code === suggested)) {
        setCategoryCode(suggested);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not suggest a type. Please choose one yourself.");
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const missing = !hasAccount
      ? null
      : !profile
        ? "We could not load your account. Please try again."
        : !area
          ? "Choose your area on the account page first."
          : needsPhoto && !photo?.place
            ? "Add a photo with its exact place first."
            : null;
    setError(missing);
    if (missing) {
      setReviewStep(false);
      return;
    }
    if (!reviewStep) {
      submissionKey.current ||= newSubmissionKey();
      setReviewStep(true);
      return;
    }
    void sendReport();
  };

  const sendReport = async () => {
    if (!session?.accessToken || busy) return;
    setBusy(true);
    setError(null);
    setStorageFailed(!(await saveOfflineDraft(offlineKey, {
      description, location, category: categoryCode, submissionKey: submissionKey.current,
      reviewStep, policyAnswers, language, urgency, waiting: true, photo, share,
    })));
    const answers = Object.fromEntries(policyFields.map(({ field_id }) =>
      [field_id, policyAnswers[field_id]]).filter(([, value]) => value != null));
    try {
      // The agents read the saved text in the background, so the citizen never waits for the AI.
      let result: CreatedComplaint;
      if (hasAccount) {
        const form = new FormData();
        const fields: Record<string, string> = {
          category_code: categoryCode, description: trimmedText, urgency, language,
          idempotency_key: submissionKey.current, is_public: String(isPublic), location: location.trim(),
          policy_answers: JSON.stringify(answers),
        };
        if (needsPhoto && photo?.place) {
          fields.latitude = String(photo.place.latitude);
          fields.longitude = String(photo.place.longitude);
          fields.accuracy_m = String(photo.place.accuracy);
          fields.captured_at = photo.takenAt;
          form.append("photo", photo.image, "photo.jpg");
        }
        Object.entries(fields).forEach(([name, value]) => form.append(name, value));
        result = await apiFetch<CreatedComplaint>("/community/complaints", {
          method: "POST", token: session.accessToken, onUnauthorized: logout, body: form,
        });
      } else {
        const { complaint_id } = await apiFetch<{ complaint_id: string }>("/complaints", {
          method: "POST",
          token: session.accessToken,
          onUnauthorized: logout,
          body: {
            originating_channel: "web",
            channel_user_ref: session.actorId,
            language,
            category_code: categoryCode,
            policy_answers: answers,
            description: trimmedText,
            location: location.trim(),
            urgency,
            confirmed_by_submitter: true,
            idempotency_key: submissionKey.current,
          },
        });
        result = { complaint_id };
        if (photo && !sensitive) {
          // The complaint is saved by now, so a lost photo must not look like a lost complaint.
          const form = new FormData();
          form.append("file", photo.image, "photo.jpg");
          await apiFetch(`/complaints/${complaint_id}/proofs`, {
            method: "POST", token: session.accessToken, body: form,
          }).catch(() => { result.photoLost = true; });
        }
      }
      setWaiting(false);
      setCreated(result);
      void removeOfflineDraft(offlineKey);
    } catch (err) {
      const lost = isConnectionError(err);
      setWaiting(lost);
      if (lost) return;
      setError(err instanceof ApiError ? err.message : "Your report was not sent. Nothing you wrote is lost. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  // The same key or chat makes a repeat return the first complaint, never a second one.
  useAutoResend(waiting && !created && Boolean(token), sendReport);
  useAutoResend(chatWaiting && !created && Boolean(token), () => sendChatAction("confirm"));

  if (created) {
    return (
      <AppShell
        allowedRoles={["student"]}
        title={t("Your complaint is sent")}
        subtitle={t("Keep this number. You need it to follow your complaint.")}
        lead={
          <p className="text-[40px] leading-[48px] font-semibold tracking-[-0.03em]">
            {created.complaint_id}
          </p>
        }
      >
        <div>
          <p className="max-w-[60ch] text-[16px] leading-7">
            {created.is_public
              ? t("People in {} can now vote on it.", area?.name ?? "")
              : t("It is private. Only officers can see it.")}{" "}
            {t("An officer will read it next.")}
          </p>
          {created.photoLost && (
            <div className="mt-5 max-w-[680px]">
              <Notice tone="error">
                {t("Your complaint is saved, but the photo was not sent. Add it on the complaint page.")}
              </Notice>
            </div>
          )}
          <div className="mt-7 flex flex-wrap gap-3">
            <Link href={`/track/${created.complaint_id}`} className="btn btn-primary">
              {t("Follow my complaint")}
            </Link>
            <button
              type="button"
              onClick={() => {
                setCreated(null);
                submissionKey.current = "";
                setPolicyAnswers({});
                setReviewStep(false);
                setDescription("");
                setLocation("");
                setCategoryCode("");
                setUrgency("normal");
                setAiDraft(null);
                setPhoto(null);
                setShare(true);
                setChatState(null);
                setChatMessages([{ role: "assistant", text: CHAT_WELCOME }]);
                chatSessionId.current = newChatId();
                sessionStorage.setItem(CHAT_ID_KEY, chatSessionId.current);
              }}
              className="btn btn-ghost"
            >
              {t("Report another problem")}
            </button>
          </div>
        </div>
      </AppShell>
    );
  }

  return (
    <AppShell
      allowedRoles={["student"]}
      title={t(reviewStep ? "Check before you send" : "Report a problem")}
      subtitle={t(
        reviewStep
          ? "Is everything right? You can still go back and change it."
          : "Write in Marathi, Hindi or English. District rules decide which department gets it.",
      )}
    >
      {storageFailed && (
        <Notice tone="error">{t("This browser could not save the draft. Keep this page open to retry.")}</Notice>
      )}
      {(waiting || chatWaiting) && (
        <p role="status" className="mb-5 rounded-control border border-brand-200 bg-surface p-4 text-[16px]">
          {t("No connection. Your report is saved on this device and is sent by itself when you are back online. Keep this page open, or open it again later.")}
        </p>
      )}
      {(error ?? profileError) && <Notice tone="error">{t(error ?? profileError ?? "")}</Notice>}

      <div className="mb-6 flex flex-wrap gap-3">
        <PillGroup
          label={t("How to report")}
          options={INTAKE_MODES.map(([key, name]) => [key, t(name)] as const)}
          value={intakeMode}
          onChange={setIntakeMode}
        />
        <input
          ref={voiceInputRef}
          type="file"
          accept="audio/*,.ogg,.mp3,.wav,.m4a,.webm"
          className="sr-only"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void handleVoiceUpload(f, intakeMode);
            e.target.value = "";
          }}
        />
      </div>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-x-14 gap-y-10 lg:grid-cols-[minmax(0,1.9fr)_minmax(0,1fr)]">
      {intakeMode === "chat" ? (
        <div className="panel max-w-[820px] space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-2">
              {LANGUAGES.map(([code, label]) => (
                <button
                  key={code}
                  type="button"
                  onClick={() => {
                    setLanguage(code);
                    setChatLanguage(code);
                  }}
                  aria-pressed={chatLanguage === code}
                  lang={code}
                  className="pill"
                >
                  {label}
                </button>
              ))}
            </div>
            <button
              type="button"
              disabled={busy}
              onClick={() => void sendChatAction("reset")}
              className="text-[14px] font-medium text-iron hover:text-ink"
            >
              {t("Start over")}
            </button>
          </div>

          <div className="max-h-[420px] min-h-[220px] space-y-3 overflow-y-auto rounded-panel bg-surface p-4">
            {chatMessages.map((m, i) => (
              <div
                key={i}
                className={`w-fit max-w-[85%] rounded-panel px-4 py-3 text-[16px] leading-6 whitespace-pre-wrap ${
                  m.role === "citizen"
                    ? "ml-auto bg-ink text-white"
                    : "mr-auto border border-brand-100 bg-white text-ink"
                }`}
              >
                {t(m.text)}
              </div>
            ))}
            {busy && (
              <p role="status" className="text-[15px] text-iron">
                {t("Reading your message. This can take a minute or two.")}
              </p>
            )}
          </div>

          {chatState?.requires_confirmation && chatState.draft && (
            <div className="rounded-panel bg-brand-pale p-5 text-[16px]">
              <p className="font-semibold">{t("Is this right?")}</p>
              <p className="mt-1 text-[15px] text-iron">
                {t("Type of problem")}: {categoryName(chatState.draft.category_code ?? "", chatState.draft.category_label ?? "")} ·{" "}
                {t("Place")}: {chatState.draft.location} · {t("Urgency")}:{" "}
                {t(URGENCY.find(([value]) => value === chatState.draft?.urgency)?.[1] ?? "Normal")}
              </p>
              {editing && (
                <div className="mt-3 space-y-3">
                  <label className="block">
                    <span className="font-semibold">{t("Type of problem")}</span>
                    <select
                      value={editing.category}
                      onChange={(e) => setEditing({ ...editing, category: e.target.value })}
                      className="input mt-1 text-[16px]"
                    >
                      {categories.map((c) => (
                        <option key={c.category_code} value={c.category_code}>
                          {c.labels[chatState.language]}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block">
                    <span className="font-semibold">{t("What is wrong?")}</span>
                    <textarea
                      rows={3}
                      value={editing.description}
                      onChange={(e) => setEditing({ ...editing, description: e.target.value })}
                      className="input mt-1 text-[16px]"
                    />
                  </label>
                  <label className="block">
                    <span className="font-semibold">{t("Place")}</span>
                    <input
                      type="text"
                      value={editing.location}
                      onChange={(e) => setEditing({ ...editing, location: e.target.value })}
                      className="input mt-1 text-[16px]"
                    />
                  </label>
                </div>
              )}
              <div className="mt-3 flex flex-wrap gap-3">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    if (hasAccount && !editing) continueInForm();
                    else void sendChatAction(editing ? "edit" : "confirm");
                  }}
                  className="btn btn-primary"
                >
                  {t(editing ? "Save changes" : busy ? "Sending" : hasAccount ? "Correct, continue" : "Correct, send")}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    setEditing(
                      editing
                        ? null
                        : {
                            category: chatState.draft?.category_code ?? "",
                            description: chatState.draft?.description ?? "",
                            location: chatState.draft?.location ?? "",
                          },
                    )
                  }
                  className="btn btn-ghost"
                >
                  {t(editing ? "Cancel" : "Change something")}
                </button>
              </div>
            </div>
          )}

          <div className="flex flex-wrap gap-3">
            <input
              type="text"
              value={chatInput}
              onChange={(e) => setChatInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  void sendChatAction("message");
                }
              }}
              placeholder={t("What is wrong, and where?")}
              aria-label={t("Your message")}
              className="input min-w-0 flex-[1_1_240px] text-[16px]"
            />
            <button
              type="button"
              disabled={transcribing}
              onClick={() => voiceInputRef.current?.click()}
              className="btn btn-ghost"
            >
              {t(transcribing ? "Please wait" : "Add a voice note")}
            </button>
            <button
              type="button"
              disabled={busy || !chatInput.trim()}
              onClick={() => void sendChatAction("message")}
              className="btn btn-primary"
            >
              {t("Send")}
            </button>
          </div>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="max-w-[760px] text-[16px]">
          {reviewStep ? (
            <div className="space-y-8">
            {isPublic && (
              <section className="rounded-panel border border-brand bg-brand-pale p-5 md:p-6">
                <h2 className="text-[20px] leading-7 font-semibold tracking-[-0.02em]">{t("Neighbours will see")}</h2>
                {previewFailed ? (
                  <div className="mt-3">
                    <Notice tone="error" onRetry={() => setPreviewTry((n) => n + 1)}>
                      {t("This did not work")}
                    </Notice>
                  </div>
                ) : publicText === null ? (
                  <p role="status" className="mt-3 text-iron">{t("Loading")}</p>
                ) : (
                  <>
                    <p className="mt-3 font-semibold">{categoryName(categoryCode)}</p>
                    {photo && (
                      <LocalPhoto image={photo.image} alt={t("Your photo")} className="mt-3 max-h-72 rounded-control object-contain" />
                    )}
                    <p className="mt-3 leading-7 break-words whitespace-pre-wrap">{publicText}</p>
                    <p className="mt-2 text-[14px] text-iron">{area?.name}</p>
                    <p className="mt-4 border-t border-brand-200 pt-4 text-[14px] leading-6">
                      {publicText !== trimmedText && t("We hid a number or address you typed. ")}
                      {t("Remove any name or address. Take the photo again if it shows a face or number plate.")}
                    </p>
                  </>
                )}
              </section>
            )}
            <h2 className="text-[20px] leading-7 font-semibold tracking-[-0.02em]">
              {t(isPublic ? "What officers get" : "Only officers will see")}
            </h2>
            <dl className="space-y-6">
              {(
                [
                  ["What is wrong?", trimmedText],
                  ["Type of problem", categoryName(categoryCode)],
                  ["Place", location.trim()],
                  ...(photo && !sensitive
                    ? [["Photo", `${dayAndTime(photo.takenAt)} · ${t(photo.place ? "Location saved" : "Exact place not found")}`] as const]
                    : []),
                  ["Urgency", t(URGENCY.find(([value]) => value === urgency)?.[1] ?? "Normal")],
                  ["Language", LANGUAGES.find(([code]) => code === language)?.[1]],
                ] as const
              ).map(([term, value]) => (
                <div key={term}>
                  <dt className="text-[16px] text-iron">{t(term)}</dt>
                  <dd className="mt-1 text-[18px] leading-8 whitespace-pre-wrap">{value}</dd>
                </div>
              ))}
            </dl>
            </div>
          ) : (
            <div className="space-y-9">
              <fieldset>
                <legend className="mb-3 font-semibold">{t("Language of your complaint")}</legend>
                <div className="flex flex-wrap gap-3">
                  {LANGUAGES.map(([code, label]) => (
                    <label key={code} className="choice" lang={code}>
                      <input
                        type="radio"
                        name="language"
                        className="sr-only"
                        checked={language === code}
                        onChange={() => setLanguage(code)}
                      />
                      {label}
                    </label>
                  ))}
                </div>
              </fieldset>

              <div>
                <Field
                  id="description"
                  label={t("What is wrong?")}
                  hint={t("Say what happened and since when. Leave out names and phone numbers.")}
                >
                  <textarea
                    id="description"
                    rows={5}
                    required
                    minLength={10}
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    className="input text-[16px]"
                  />
                </Field>
                <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void runAiAssist()}
                    className="btn btn-ghost"
                  >
                    {t(busy ? "Please wait" : "Suggest the type for me")}
                  </button>
                  <button
                    type="button"
                    disabled={transcribing}
                    onClick={() => voiceInputRef.current?.click()}
                    className="btn btn-ghost"
                  >
                    {t(transcribing ? "Please wait" : "Add a voice note")}
                  </button>
                  <span className="text-[16px] text-iron">{t("AI reads your words. You decide.")}</span>
                </div>
                {aiDraft && (
                  <div role="status" className="mt-4 rounded-panel bg-surface p-5 text-[16px] leading-7">
                    <p>
                      <span className="font-semibold">{t("AI suggestion:")} </span>
                      {suggestedCategory
                        ? categoryName(suggestedCategory.category_code)
                        : t("No clear match. Please choose the type below.")}
                    </p>
                    {suggestedCategory && <p>{t("We filled it in below. Change it if it is wrong.")}</p>}
                    {aiDraft.clarification && (
                      <p className="mt-2">
                        <span className="font-semibold">{t("It would help to add:")} </span>
                        {aiDraft.clarification.question}
                      </p>
                    )}
                  </div>
                )}
              </div>

              <Field id="category" label={t("Type of problem")}>
                <select
                  id="category"
                  required
                  value={categoryCode}
                  onChange={(e) => setCategoryCode(e.target.value)}
                  className="input text-[16px]"
                >
                  <option value="" disabled>
                    {t("Choose")}
                  </option>
                  {categories.map((c) => (
                    <option key={c.category_code} value={c.category_code}>
                      {categoryName(c.category_code, c.labels.en)}
                    </option>
                  ))}
                </select>
              </Field>
              {sensitive ? (
                <div className="rounded-panel bg-surface p-5 text-[16px] leading-7">
                  <p className="font-semibold">{t("This stays confidential")}</p>
                  <p>
                    {t("An authorised officer reviews it. Your identity is hidden, and it is never closed automatically.")}{" "}
                    {t("Always private. No photo needed.")}
                  </p>
                </div>
              ) : (
                <div>
                  <h2 className="font-semibold">{t("Photo from the spot")}</h2>
                  <p className="mt-0.5 mb-3 text-[14px] leading-6 text-iron">
                    {t("Stand at the problem. We also save the place, which only officers see.")}
                  </p>
                  <SpotPhoto value={photo} onChange={setPhoto} placeRequired={hasAccount} />
                </div>
              )}

              <Field
                id="location"
                label={t("Where is it?")}
                hint={t("Street, landmark, village and taluka. For example: near the bus stand, Shivaji Nagar, Nanded")}
              >
                <input
                  id="location"
                  type="text"
                  required
                  minLength={2}
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                  className="input text-[16px]"
                />
              </Field>

              <PolicyQuestionInputs fields={policyFields} values={policyAnswers}
                onChange={(key, value) => setPolicyAnswers((previous) => ({ ...previous, [key]: value }))} />

              <fieldset>
                <legend className="mb-3 font-semibold">{t("How urgent is it?")}</legend>
                <div className="flex flex-wrap gap-3">
                  {URGENCY.map(([value, label]) => (
                    <label key={value} className="choice">
                      <input
                        type="radio"
                        name="urgency"
                        className="sr-only"
                        checked={urgency === value}
                        onChange={() => setUrgency(value)}
                      />
                      {t(label)}
                    </label>
                  ))}
                </div>
              </fieldset>

              {needsPhoto && (
                <div className="border-t border-brand-100 pt-6">
                  <label className="flex cursor-pointer items-start gap-4">
                    <input
                      type="checkbox"
                      className="mt-1 size-6 shrink-0 accent-brand"
                      checked={share}
                      onChange={(e) => setShare(e.target.checked)}
                    />
                    <span>
                      <span className="font-semibold">{t("Show in my area feed")}</span>
                      <span className="block text-[15px] leading-6 text-iron">
                        {t("Neighbours see your words and photo, and vote. Only officers see the location.")}
                      </span>
                    </span>
                  </label>
                </div>
              )}
            </div>
          )}

          <div className="mt-10 flex flex-wrap gap-3">
            <button
              type="submit"
              disabled={busy || (reviewStep && isPublic && publicText === null)}
              className="btn btn-primary"
            >
              {t(!reviewStep ? "Check my report" : busy ? "Sending" : "Send complaint")}
            </button>
            {reviewStep && (
              <button
                type="button"
                disabled={busy}
                onClick={() => setReviewStep(false)}
                className="btn btn-ghost"
              >
                {t("Change something")}
              </button>
            )}
          </div>
        </form>

      )}
        <aside className="space-y-10">
          <div className="rounded-panel bg-ink p-7 text-white">
            <h2 className="text-[20px] leading-7 font-semibold tracking-[-0.02em]">{t("Is someone in danger?")}</h2>
            <p className="mt-2 text-[16px] leading-7">
              {t("Do not wait for this form. Call the emergency number now.")}
            </p>
            <a href="tel:112" className="btn mt-5 rounded-panel bg-white text-ink focus-visible:outline-white">
              {t("Call 112")}
            </a>
          </div>
          <div>
            <h2 className="text-[20px] font-semibold tracking-[-0.02em]">{t("After you send it")}</h2>
            <ul className="mt-3 space-y-3 text-[16px] leading-7 text-iron">
              <li>{t("You get a complaint number.")}</li>
              <li>{t("An officer in the right department reads it.")}</li>
              <li>{t("You confirm or reject the fix before it closes.")}</li>
            </ul>
          </div>
        </aside>
      </div>
    </AppShell>
  );
}
