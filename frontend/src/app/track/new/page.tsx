"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { Field, Notice } from "@/components/ui";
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

interface ComplaintCreatedResponse {
  complaint_id: string;
  status: string;
  category_label: string;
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

export default function CitizenSubmitGrievancePage() {
  const { session, logout } = useAuth();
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
  const [created, setCreated] = useState<ComplaintCreatedResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [intakeMode, setIntakeMode] = useState<"form" | "chat">("chat");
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
    }>(offlineKey).then((saved) => {
      if (!active) return;
      if (saved) {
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
        setIntakeMode("form");
      }
      setRestoredDraftKey(offlineKey);
    });
    return () => { active = false; };
  }, [offlineKey]);
  useEffect(() => {
    if (restoredDraftKey !== offlineKey || created) return;
    if (!description && !location && !categoryCode) return;
    let active = true;
    void saveOfflineDraft(offlineKey, {
      description, location, category: categoryCode,
      submissionKey: submissionKey.current, reviewStep, policyAnswers, language, urgency, waiting,
    }).then((saved) => {
      if (active) setStorageFailed(!saved);
    });
    return () => { active = false; };
  }, [restoredDraftKey, offlineKey, description, location, categoryCode, reviewStep,
    created, policyAnswers, language, urgency, waiting]);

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
        setCreated({
          complaint_id: res.complaint_id,
          status: res.complaint_status ?? "awaiting_review",
          category_label: res.draft?.category_label ?? "Civic Grievance",
        });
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
      reviewStep, policyAnswers, language, urgency, waiting: true,
    })));
    try {
      // The agents read the saved text in the background, so the citizen never waits for the AI.
      const res = await apiFetch<ComplaintCreatedResponse>("/complaints", {
        method: "POST",
        token: session.accessToken,
        onUnauthorized: logout,
        body: JSON.stringify({
          originating_channel: "web",
          channel_user_ref: session.actorId,
          language,
          category_code: categoryCode,
          policy_answers: Object.fromEntries(policyFields.map(({ field_id }) =>
            [field_id, policyAnswers[field_id]]).filter(([, value]) => value != null)),
          description: description.trim(),
          location: location.trim(),
          urgency,
          confirmed_by_submitter: true,
          idempotency_key: submissionKey.current,
        }),
      });
      setWaiting(false);
      setCreated(res);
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
        title="We have your report"
        subtitle="Keep this number. You need it to follow your complaint."
        lead={
          <p className="text-[34px] leading-10 font-bold tracking-tight tabular-nums">
            {created.complaint_id}
          </p>
        }
      >
        <div>
          <p className="max-w-[60ch] text-[18px] leading-7">
            An officer will read it next. We tell you here when something changes.
          </p>
          <div className="mt-7 flex flex-wrap gap-3">
            <Link href={`/track/${created.complaint_id}`} className="btn btn-primary">
              Follow this complaint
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
                setChatState(null);
                setChatMessages([{ role: "assistant", text: CHAT_WELCOME }]);
                chatSessionId.current = newChatId();
                sessionStorage.setItem(CHAT_ID_KEY, chatSessionId.current);
              }}
              className="btn btn-ghost"
            >
              Report another problem
            </button>
          </div>
        </div>
      </AppShell>
    );
  }

  return (
    <AppShell
      allowedRoles={["student"]}
      title={reviewStep ? "Check before sending" : "Report a problem"}
      subtitle={
        reviewStep
          ? "Is everything right? You can still go back and change it."
          : "Write in English, Hindi or Marathi. District rules decide which department gets it."
      }
    >
      {storageFailed && (
        <Notice tone="error">This browser could not save the draft. Keep this page open to retry.</Notice>
      )}
      {(waiting || chatWaiting) && (
        <p role="status" className="mb-5 rounded border border-brand-200 bg-brand-50 p-4 text-[17px]">
          No connection. Your report is saved on this device and is sent by itself when you are
          back online. Keep this page open, or open it again later.
        </p>
      )}
      {error && <Notice tone="error">{error}</Notice>}

      <div className="mb-6 flex flex-wrap gap-3">
        <button
          type="button"
          onClick={() => setIntakeMode("chat")}
          className={`btn ${intakeMode === "chat" ? "btn-primary" : "btn-ghost"}`}
        >
          Guided Chat &amp; Voice
        </button>
        <button
          type="button"
          onClick={() => setIntakeMode("form")}
          className={`btn ${intakeMode === "form" ? "btn-primary" : "btn-ghost"}`}
        >
          Structured Form
        </button>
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

      {intakeMode === "chat" ? (
        <div className="max-w-[760px] space-y-5 rounded-[4px] border border-brand-100 bg-white p-6">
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
                  className={`rounded px-3 py-1.5 text-[15px] font-medium ${
                    chatLanguage === code ? "bg-brand text-white" : "bg-brand-50 text-ink"
                  }`}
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
              Start over
            </button>
          </div>

          <div className="max-h-[380px] space-y-3 overflow-y-auto rounded bg-brand-50/40 p-4">
            {chatMessages.map((m, i) => (
              <div
                key={i}
                className={`rounded p-3.5 text-[16px] leading-6 whitespace-pre-wrap ${
                  m.role === "citizen"
                    ? "ml-8 bg-brand text-white"
                    : "mr-8 border border-brand-100 bg-white text-ink"
                }`}
              >
                {m.text}
              </div>
            ))}
            {busy && (
              <p role="status" className="text-[15px] text-iron">
                Reading your message. This can take a minute or two.
              </p>
            )}
          </div>

          {chatState?.requires_confirmation && chatState.draft && (
            <div className="rounded border border-brand-200 bg-brand-50 p-4 text-[16px]">
              <p className="font-bold">Structured Draft Ready</p>
              <p className="mt-1 text-[15px] text-iron">
                Category: {chatState.draft.category_label || chatState.draft.category_code} ·
                Location: {chatState.draft.location} · Urgency: {chatState.draft.urgency}
              </p>
              {editing && (
                <div className="mt-3 space-y-3">
                  <label className="block">
                    <span className="font-semibold">Type of problem</span>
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
                    <span className="font-semibold">What is wrong</span>
                    <textarea
                      rows={3}
                      value={editing.description}
                      onChange={(e) => setEditing({ ...editing, description: e.target.value })}
                      className="input mt-1 text-[16px]"
                    />
                  </label>
                  <label className="block">
                    <span className="font-semibold">Place</span>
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
                  onClick={() => void sendChatAction(editing ? "edit" : "confirm")}
                  className="btn btn-primary"
                >
                  {editing ? "Save changes" : busy ? "Submitting…" : "Confirm & Submit Grievance"}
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
                  {editing ? "Cancel" : "Change something"}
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
              placeholder="Describe your issue (location, what happened)…"
              className="input flex-1 text-[16px]"
            />
            <button
              type="button"
              disabled={transcribing}
              onClick={() => voiceInputRef.current?.click()}
              className="btn btn-ghost"
            >
              {transcribing ? "Transcribing…" : "Upload Voice"}
            </button>
            <button
              type="button"
              disabled={busy || !chatInput.trim()}
              onClick={() => void sendChatAction("message")}
              className="btn btn-primary"
            >
              Send
            </button>
          </div>
        </div>
      ) : (
      <div className="grid gap-x-20 gap-y-12 lg:grid-cols-[minmax(0,1.7fr)_minmax(0,1fr)]">
        <form onSubmit={handleSubmit} className="max-w-[760px] text-[18px]">
          {reviewStep ? (
            <dl className="space-y-6">
              {(
                [
                  ["What is wrong", description.trim()],
                  ["Type of problem", selectedCategory?.labels[language]],
                  ["Place", location.trim()],
                  ["Urgency", URGENCY.find(([value]) => value === urgency)?.[1]],
                  ["Language", LANGUAGES.find(([code]) => code === language)?.[1]],
                ] as const
              ).map(([term, value]) => (
                <div key={term}>
                  <dt className="text-[16px] text-iron">{term}</dt>
                  <dd className="mt-1 text-[20px] leading-8 whitespace-pre-wrap">{value}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <div className="space-y-9">
              <fieldset>
                <legend className="mb-3 font-semibold">Your language</legend>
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
                  label="What is wrong?"
                  hint="Say what happened and since when. Leave out names and phone numbers."
                >
                  <textarea
                    id="description"
                    rows={5}
                    required
                    minLength={10}
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    className="input text-[18px]"
                  />
                </Field>
                <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void runAiAssist()}
                    className="btn btn-ghost"
                  >
                    {busy ? "Reading" : "Suggest the type for me"}
                  </button>
                  <button
                    type="button"
                    disabled={transcribing}
                    onClick={() => voiceInputRef.current?.click()}
                    className="btn btn-ghost"
                  >
                    {transcribing ? "Transcribing…" : "Upload voice note"}
                  </button>
                  <span className="text-[16px] text-iron">AI reads your words. You decide.</span>
                </div>
                {aiDraft && (
                  <div role="status" className="mt-4 rounded-[4px] bg-brand-100 p-5 text-[17px] leading-7">
                    <p>
                      <span className="font-semibold">AI suggestion: </span>
                      {suggestedCategory?.labels[language] ??
                        "no clear match. Please choose the type below."}
                    </p>
                    {suggestedCategory && <p>We filled it in below. Change it if it is wrong.</p>}
                    {aiDraft.clarification && (
                      <p className="mt-2">
                        <span className="font-semibold">It would help to add: </span>
                        {aiDraft.clarification.question}
                      </p>
                    )}
                  </div>
                )}
              </div>

              <Field id="category" label="Type of problem">
                <select
                  id="category"
                  required
                  value={categoryCode}
                  onChange={(e) => setCategoryCode(e.target.value)}
                  className="input text-[18px]"
                >
                  <option value="" disabled>
                    Choose a type
                  </option>
                  {categories.map((c) => (
                    <option key={c.category_code} value={c.category_code}>
                      {c.labels[language]}
                    </option>
                  ))}
                </select>
              </Field>
              {selectedCategory?.is_sensitive && (
                <p className="rounded-[4px] bg-brand-100 p-5 text-[17px] leading-7">
                  This type is confidential. Your identity is hidden from the officer, and a person
                  always handles it.
                </p>
              )}

              <Field
                id="location"
                label="Where is it?"
                hint="Street, landmark, village and taluka. For example: near the bus stand, Shivaji Nagar, Nanded"
              >
                <input
                  id="location"
                  type="text"
                  required
                  minLength={2}
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                  className="input text-[18px]"
                />
              </Field>

              <PolicyQuestionInputs fields={policyFields} values={policyAnswers}
                onChange={(key, value) => setPolicyAnswers((previous) => ({ ...previous, [key]: value }))} />

              <fieldset>
                <legend className="mb-3 font-semibold">How urgent is it?</legend>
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
                      {label}
                    </label>
                  ))}
                </div>
              </fieldset>
            </div>
          )}

          <div className="mt-10 flex flex-wrap gap-3">
            <button type="submit" disabled={busy} className="btn btn-primary">
              {!reviewStep ? "Check my report" : busy ? "Sending" : "Send report"}
            </button>
            {reviewStep && (
              <button
                type="button"
                disabled={busy}
                onClick={() => setReviewStep(false)}
                className="btn btn-ghost"
              >
                Change something
              </button>
            )}
          </div>
        </form>

        <aside className="space-y-10">
          <div className="rounded-[4px] bg-brand-ink p-7 text-white">
            <h2 className="text-[24px] leading-8 font-bold tracking-tight">Is someone in danger?</h2>
            <p className="mt-2 text-[17px] leading-7">
              Do not wait for this form. Call the emergency number now.
            </p>
            <a href="tel:112" className="btn mt-5 rounded-[4px] bg-white text-brand-ink focus-visible:outline-white">
              Call 112
            </a>
          </div>
          <div>
            <h2 className="text-[22px] font-bold tracking-tight">After you send it</h2>
            <ul className="mt-3 space-y-3 text-[17px] leading-7 text-iron">
              <li>You get a complaint number.</li>
              <li>An officer in the right department reads it.</li>
              <li>You confirm or reject the fix before it closes.</li>
            </ul>
          </div>
        </aside>
      </div>
      )}
    </AppShell>
  );
}
