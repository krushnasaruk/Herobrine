"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { PublicFrame } from "@/components/PublicFrame";
import { Notice } from "@/components/ui";
import { PolicyQuestionInputs } from "@/components/PolicyQuestions";
import { apiFetch } from "@/lib/api";
import { isConnectionError, useAutoResend } from "@/lib/autoResend";
import { readOfflineDraft, removeOfflineDraft, saveOfflineDraft } from "@/lib/offlineDrafts";
import type { PolicyAnswer, RuntimePolicyField } from "@/lib/types";

const PATH = "/intake/whatsapp-draft";
type QueuedPhoto = { id: string; file: File };
type Saved = {
  id: string;
  token: string;
  description: string;
  photos: QueuedPhoto[];
  category: string;
  location: string;
  geography: string;
  answers: Record<string, PolicyAnswer>;
};
type SimilarIssue = { incident_id: string; reference: string; reason: string };
const STORE = "verified-whatsapp-current";

export default function WhatsAppEvidencePage() {
  const [linkCode, setLinkCode] = useState("");
  const [draft, setDraft] = useState<Saved | null>(null);
  const [categories, setCategories] = useState<{category_code: string; category_name: string}[]>([]);
  const [units, setUnits] = useState<{id: string; name: string}[]>([]);
  const [fields, setFields] = useState<RuntimePolicyField[]>([]);
  const [receipt, setReceipt] = useState("");
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [storageFailed, setStorageFailed] = useState(false);
  const [geoStatus, setGeoStatus] = useState("");
  // null until the citizen asks for a check; an empty choice means "a new issue".
  const [similar, setSimilar] = useState<SimilarIssue[] | null>(null);
  const [sameIssue, setSameIssue] = useState("");

  useEffect(() => {
    const code = window.location.hash.slice(1);
    setLinkCode(code);
    void readOfflineDraft<Saved>(STORE).then((stored) => {
      if (!code && stored) setDraft(stored);
      setReady(true);
    });
    void apiFetch<{ items: typeof units }>("/policy/public-talukas")
      .then((result) => setUnits(result.items)).catch(() => undefined);
  }, []);

  useEffect(() => {
    let active = true;
    if (draft) void saveOfflineDraft(STORE, draft).then((saved) => {
      if (active) setStorageFailed(!saved);
    });
    return () => { active = false; };
  }, [draft]);

  const grant = draft?.token;
  useEffect(() => {
    if (!grant) return;
    const controller = new AbortController();
    void apiFetch<{ items: typeof categories }>(`${PATH}/categories`, {
      token: grant, signal: controller.signal,
    }).then((result) => setCategories(result.items)).catch((err: unknown) => {
      if (!controller.signal.aborted) {
        setError(err instanceof Error ? err.message : "Could not load complaint categories.");
      }
    });
    return () => controller.abort();
  }, [grant]);

  const category = draft?.category;
  const geography = draft?.geography;
  useEffect(() => {
    setSimilar(null);
    setSameIssue("");
  }, [category, geography]);
  useEffect(() => {
    if (!category) return;
    const controller = new AbortController();
    void apiFetch<RuntimePolicyField[]>(`/policy/questions/${encodeURIComponent(category)}`, {
      signal: controller.signal,
    }).then(setFields).catch(() => {
      if (!controller.signal.aborted) setFields([]);
    });
    return () => controller.abort();
  }, [category]);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (err) {
      const lost = isConnectionError(err);
      if (!lost) setWaiting(false);
      setError(lost ? "No connection. Your draft is saved on this device." : err instanceof Error ? err.message : "Could not complete the request. Try again.");
    } finally {
      setBusy(false);
    }
  }

  async function send() {
    if (!draft || busy) return;
    await run(async () => {
      setStorageFailed(!(await saveOfflineDraft(STORE, draft)));
      const registered = await apiFetch<{ complaint_id: string | null }>(PATH, {
        token: draft.token,
      });
      if (registered.complaint_id) {
        setReceipt(registered.complaint_id);
        setDraft(null);
        await removeOfflineDraft(STORE);
        return;
      }
      for (const photo of draft.photos) {
        await apiFetch(`${PATH}/evidence/${photo.id}`, {
          method: "PUT", token: draft.token, body: photo.file,
          headers: { "Content-Type": photo.file.type },
        });
      }
      const result = await apiFetch<{ complaint_id: string }>(`${PATH}/confirm`, {
        method: "POST", token: draft.token,
        body: {
          confirmed: true, category_code: draft.category, location: draft.location,
          administrative_unit_id: draft.geography || null,
          same_incident_id: sameIssue || null,
          answers: Object.fromEntries(fields.map(({ field_id }) =>
            [field_id, draft.answers[field_id]]).filter(([, value]) => value != null)),
        },
      });
      setReceipt(result.complaint_id);
      setDraft(null);
      await removeOfflineDraft(STORE);
    });
  }
  useAutoResend(Boolean(waiting && draft), send);

  if (!ready) return <main className="page-width py-10">Loading evidence draft…</main>;

  return (
    <PublicFrame title="WhatsApp complaint evidence">
      {error && <Notice tone="error">{error}</Notice>}
      {waiting && error && draft && (
        <p role="status">Keep this page open. The complaint is sent by itself when you are back online.</p>
      )}
      {storageFailed && !receipt && (
        <Notice tone="error">This browser could not save the draft. Keep this page open to retry.</Notice>
      )}
      {receipt ? (
        <>
          <Notice tone="success">Complaint {receipt} was recorded.</Notice>
          <Link className="text-link" href={`/track/${receipt}`}>Track your complaint</Link>
        </>
      ) : draft ? (
        <form className="max-w-xl space-y-5" onSubmit={(event) => {
          event.preventDefault();
          setWaiting(true);
          void send();
        }}>
          <p className="whitespace-pre-wrap">{draft.description}</p>
          <label className="block text-[15px] font-medium">
            Complaint category
            <select className="input mt-1.5" required value={draft.category}
              onChange={(event) => setDraft({ ...draft, category: event.target.value })}>
              <option value="">Choose a category</option>
              {categories.map(({ category_code, category_name }) =>
                <option key={category_code} value={category_code}>{category_name}</option>)}
            </select>
          </label>
          <label className="block text-[15px] font-medium">
            Taluka
            <select className="input mt-1.5" value={draft.geography}
              onChange={(event) => setDraft({ ...draft, geography: event.target.value })}>
              <option value="">Choose a taluka if known</option>
              {units.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
            </select>
          </label>
          <label className="block text-[15px] font-medium">
            Location or nearest landmark
            <input className="input mt-1.5" required minLength={2} value={draft.location}
              onChange={(event) => setDraft({ ...draft, location: event.target.value })} />
          </label>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => {
              if (!navigator.geolocation) {
                setGeoStatus("Location API unavailable; enter landmark manually.");
                return;
              }
              setGeoStatus("Requesting optional location…");
              navigator.geolocation.getCurrentPosition(
                (pos) => {
                  const approx = `GPS ~${pos.coords.latitude.toFixed(4)}, ${pos.coords.longitude.toFixed(4)}`;
                  setDraft((prev) => prev ? { ...prev, location: prev.location || approx } : prev);
                  setGeoStatus("Location captured locally (never shown publicly).");
                },
                () => setGeoStatus("Location permission denied; please confirm landmark manually."),
                { enableHighAccuracy: false, timeout: 6000 },
              );
            }}>Share optional location</button>
            {geoStatus && <span className="text-iron">{geoStatus}</span>}
          </div>
          {draft.category && draft.geography && (
            <div className="space-y-2 text-sm">
              <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => void run(async () => {
                const res = await apiFetch<{ candidates: SimilarIssue[] }>(
                  `${PATH}/duplicate-preview?category_code=${encodeURIComponent(draft.category)}&unit_id=${encodeURIComponent(draft.geography)}`,
                  { token: draft.token },
                );
                setSimilar(res.candidates);
                setSameIssue("");
              })}>Check for similar active incidents</button>
              {similar?.length === 0 && <p role="status">No similar open issue was found in this area.</p>}
              {similar && similar.length > 0 && (
                <fieldset className="space-y-2 rounded border border-brand-200 bg-white p-3">
                  <legend className="font-semibold">Is this one of the issues already reported?</legend>
                  <p className="text-iron">
                    Either way you get your own complaint ID, and you can dispute the repair yourself.
                  </p>
                  <label className="flex items-center gap-2">
                    <input type="radio" name="same-issue" checked={sameIssue === ""}
                      onChange={() => setSameIssue("")} />
                    No, or not sure. Send it as a new issue.
                  </label>
                  {similar.map((issue) => (
                    <label key={issue.incident_id} className="flex items-center gap-2">
                      <input type="radio" name="same-issue" checked={sameIssue === issue.incident_id}
                        onChange={() => setSameIssue(issue.incident_id)} />
                      Yes, the same as {issue.reference} (
                      {issue.reason === "exact_confirmed_area" ? "same words" : "similar words"}, same area)
                    </label>
                  ))}
                </fieldset>
              )}
            </div>
          )}
          <PolicyQuestionInputs fields={fields} values={draft.answers} onChange={(key, value) =>
            setDraft({ ...draft, answers: { ...draft.answers, [key]: value } })} />
          <label className="block text-[15px] font-medium">
            Add a private photo
            <input type="file" accept="image/jpeg,image/png" capture="environment"
              disabled={draft.photos.length >= 3 || busy}
              onChange={(event) => {
                const next = event.currentTarget.files?.[0];
                if (!next) return;
                if (next.size > 5 * 1024 * 1024) {
                  setError("Choose a photo of 5 MiB or smaller.");
                  return;
                }
                setDraft({ ...draft, photos: [...draft.photos, { id: crypto.randomUUID(), file: next }] });
              }} />
          </label>
          <p>{draft.photos.length} photos queued on this device</p>
          <button type="button" className="btn btn-ghost" disabled={busy}
            onClick={() => void run(async () => {
              const result = await apiFetch<{ access_token: string }>(`${PATH}/community-session`, {
                method: "POST", token: draft.token,
              });
              sessionStorage.setItem("takrarsetu.community.token", result.access_token);
              window.location.assign("/track/community");
            })}>Open civic community</button>
          <button type="submit" className="btn btn-primary" disabled={busy}>Confirm and send complaint</button>
        </form>
      ) : linkCode ? (
        <>
          <p>Open the evidence draft explicitly to verify ownership of the WhatsApp channel.</p>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void run(async () => {
            const result = await apiFetch<{ grant: string; description: string; draft_id: string }>(`${PATH}/redeem`, {
              method: "POST", body: { token: linkCode },
            });
            const previous = await readOfflineDraft<Saved>(STORE);
            const saved: Saved = {
              id: result.draft_id, token: result.grant, description: result.description, photos: [],
              category: "", location: "", geography: "", answers: {},
              ...(previous?.id === result.draft_id && { ...previous, token: result.grant }),
            };
            setStorageFailed(!(await saveOfflineDraft(STORE, saved)));
            setDraft(saved);
            setLinkCode("");
            window.history.replaceState(null, "", "/track/whatsapp-evidence");
          })}>Open verified draft</button>
        </>
      ) : <p>Send RESUME in WhatsApp to request a fresh link.</p>}
    </PublicFrame>
  );
}
