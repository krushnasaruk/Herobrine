"use client";

import React, { useState } from "react";
import { X } from "lucide-react";
import { Field, Notice } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { plural } from "@/lib/format";

const MAX_FILES = 10;
const MAX_BYTES = 5 * 1024 * 1024;
const TYPES = ["image/jpeg", "image/png", "application/pdf"];
const PHOTOS = "image/jpeg,image/png";

type ProofRole = "repair_before" | "repair_after" | "general";
interface ProofFile {
  id: string;
  role: ProofRole;
  file: File;
}

const INPUTS: Array<{ role: ProofRole; label: string; hint: string; accept: string }> = [
  { role: "repair_after", label: "Photos after the work", hint: "JPEG or PNG", accept: PHOTOS },
  { role: "repair_before", label: "Photos before the work", hint: "Needed for some types, such as potholes", accept: PHOTOS },
  { role: "general", label: "Other files", hint: "PDF, JPEG or PNG", accept: TYPES.join(",") },
];

/** Photos, files and a text about the finished work, sent together to a supervisor. */
export function ProofForm({
  path,
  token,
  saved,
  onSent,
  onUnauthorized,
}: {
  path: string;
  token: string;
  /** Files that are stored already, from an earlier try. */
  saved: number;
  onSent: () => Promise<void>;
  onUnauthorized: () => void;
}) {
  const [files, setFiles] = useState<ProofFile[]>([]);
  const [text, setText] = useState("");
  const [workPerformed, setWorkPerformed] = useState("");
  const [completionAt, setCompletionAt] = useState(() => new Date().toISOString().slice(0, 16));
  const [geo, setGeo] = useState<{
    latitude: number;
    longitude: number;
    accuracyM: number;
    capturedAt: string;
  } | null>(null);
  const [locationSource, setLocationSource] = useState<"none" | "device_only" | "manual_confirmed">("none");
  const [geoBusy, setGeoBusy] = useState(false);
  const [reviewId] = useState(() => crypto.randomUUID());
  const [progress, setProgress] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const captureLocation = () => {
    if (typeof navigator === "undefined" || !("geolocation" in navigator)) {
      setError("Location is unavailable on this browser. Confirm manually if you are at the site.");
      return;
    }
    setGeoBusy(true);
    setError(null);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setGeo({
          latitude: pos.coords.latitude,
          longitude: pos.coords.longitude,
          accuracyM: pos.coords.accuracy,
          capturedAt: new Date(pos.timestamp || Date.now()).toISOString(),
        });
        setLocationSource("device_only");
        setGeoBusy(false);
      },
      () => {
        setError("Could not read GPS location. Confirm manually if you completed work at the site.");
        setGeoBusy(false);
      },
      { enableHighAccuracy: true, timeout: 10_000, maximumAge: 60_000 },
    );
  };

  const add = (role: ProofRole, chosen: File[]) => {
    const bad = chosen.find((f) => f.size > MAX_BYTES || f.size === 0 || !TYPES.includes(f.type));
    if (bad) {
      setError(`${bad.name} was not added. Use a JPEG, PNG or PDF of at most 5 MB.`);
      return;
    }
    if (saved + files.length + chosen.length > MAX_FILES) {
      setError(`One case can have ${MAX_FILES} files.`);
      return;
    }
    setError(null);
    setFiles((now) => [...now, ...chosen.map((file) => ({ id: crypto.randomUUID(), role, file }))]);
  };

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    if (progress) return;
    if (saved + files.length === 0) {
      setError("Add at least one photo or file as proof.");
      return;
    }
    setError(null);
    try {
      const completionIso = completionAt ? new Date(completionAt).toISOString() : undefined;
      // The ID stays with its file, so a second try after a lost connection stores it once.
      for (const [i, { id, role, file }] of files.entries()) {
        setProgress(`Sending file ${i + 1} of ${files.length}`);
        const headers: Record<string, string> = {
          "Content-Type": file.type,
          "X-Evidence-Filename": encodeURIComponent(file.name),
          "X-Location-Source": locationSource,
        };
        if (geo) {
          headers["X-Device-Latitude"] = geo.latitude.toFixed(6);
          headers["X-Device-Longitude"] = geo.longitude.toFixed(6);
          headers["X-Device-Accuracy-M"] = geo.accuracyM.toFixed(1);
          headers["X-Device-Captured-At"] = geo.capturedAt;
          headers["X-Location-Consent"] = "true";
        }
        if (workPerformed.trim()) {
          headers["X-Work-Performed"] = encodeURIComponent(workPerformed.trim());
        }
        if (completionIso) {
          headers["X-Completion-At"] = completionIso;
        }
        await apiFetch(`${path}/evidence/${id}?role=${role}`, {
          method: "PUT",
          token,
          body: file,
          onUnauthorized,
          headers,
        });
      }
      setProgress("Submitting verification");
      await apiFetch(`${path}/reviews/${reviewId}`, {
        method: "PUT",
        token,
        body: {
          resolution_summary: text.trim(),
          work_performed: workPerformed.trim() || undefined,
          completion_at: completionIso,
        },
        onUnauthorized,
      });
      await onSent();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "The connection was lost. Your files and text are still here. Please try again.",
      );
    } finally {
      setProgress(null);
    }
  };

  return (
    <form onSubmit={(e) => void send(e)} className="space-y-6">
      <Field
        id="done"
        label="What did you do?"
        hint="The citizen reads this text. Do not write names or phone numbers."
      >
        <textarea
          id="done"
          rows={4}
          required
          minLength={5}
          maxLength={3000}
          value={text}
          onChange={(e) => setText(e.target.value)}
          className="input"
        />
      </Field>
      <div className="grid gap-4 md:grid-cols-2">
        <Field
          id="work-performed"
          label="Repair action performed (optional)"
          hint="Short note for verification and audit trail."
        >
          <input
            id="work-performed"
            type="text"
            maxLength={500}
            value={workPerformed}
            onChange={(e) => setWorkPerformed(e.target.value)}
            placeholder="e.g. Replaced damaged valve and tested flow"
            className="input"
          />
        </Field>
        <Field id="completion-at" label="Completion time">
          <input
            id="completion-at"
            type="datetime-local"
            value={completionAt}
            onChange={(e) => setCompletionAt(e.target.value)}
            className="input"
          />
        </Field>
      </div>
      <div className="rounded-control border border-brand-100 p-4">
        <p className="text-[14px] font-semibold">Site location metadata (recommended)</p>
        <p className="mt-1 text-[13px] text-iron">
          {geo
            ? `GPS captured (${geo.latitude.toFixed(5)}, ${geo.longitude.toFixed(5)}, ±${Math.round(geo.accuracyM)} m).`
            : locationSource === "manual_confirmed"
              ? "Marked as manually confirmed at the site."
              : "Attach live GPS coordinates or confirm on-site completion so routine verification can run automatically."}
        </p>
        <div className="mt-3 flex flex-wrap gap-3">
          <button
            type="button"
            disabled={Boolean(progress) || geoBusy}
            onClick={captureLocation}
            className="btn btn-ghost"
          >
            {geoBusy ? "Reading GPS" : geo ? "Refresh GPS location" : "Capture site GPS"}
          </button>
          <button
            type="button"
            disabled={Boolean(progress)}
            onClick={() => {
              setGeo(null);
              setLocationSource((cur) => (cur === "manual_confirmed" ? "none" : "manual_confirmed"));
            }}
            className="btn btn-ghost"
          >
            {locationSource === "manual_confirmed" ? "Clear manual check" : "Confirm site manually"}
          </button>
        </div>
      </div>
      <div className="grid gap-5 md:grid-cols-3">
        {INPUTS.map(({ role, label, hint, accept }) => (
          <div key={role} className="min-w-0">
            <Field id={role} label={label} hint={hint}>
              <input
                id={role}
                type="file"
                multiple
                accept={accept}
                disabled={Boolean(progress)}
                onChange={(e) => {
                  add(role, Array.from(e.currentTarget.files ?? []));
                  e.currentTarget.value = "";
                }}
                className="input"
              />
            </Field>
            <ul className="mt-2 text-[14px]">
              {files
                .filter((f) => f.role === role)
                .map((f) => (
                  <li key={f.id} className="flex items-center gap-1">
                    <span className="min-w-0 flex-1 truncate">{f.file.name}</span>
                    <button
                      type="button"
                      disabled={Boolean(progress)}
                      aria-label={`Remove ${f.file.name}`}
                      onClick={() => setFiles((now) => now.filter((x) => x.id !== f.id))}
                      className="icon-btn"
                    >
                      <X aria-hidden className="size-4" />
                    </button>
                  </li>
                ))}
            </ul>
          </div>
        ))}
      </div>
      {saved > 0 && (
        <p className="text-[14px] text-iron">
          {plural(saved, "file")} from before {saved === 1 ? "is" : "are"} sent again with the new ones.
        </p>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      <button type="submit" disabled={Boolean(progress)} className="btn btn-primary">
        {progress ?? "Send the proof"}
      </button>
      <p className="text-[14px] leading-6 text-iron">
        Verified routine completion photos move straight to citizen confirmation; exceptions go to a supervisor first. Only authorized staff inspect private files.
      </p>
    </form>
  );
}
