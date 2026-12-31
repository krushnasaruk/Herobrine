"use client";

import { useRef, useState } from "react";
import { StaffPhoto } from "@/components/StaffPhoto";
import { Notice, SectionTitle } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { placeHeaders, readPlace } from "@/lib/place";

interface EvidenceItem {
  evidence_id: string;
  filename: string;
  media_type: string;
  byte_count: number;
  uploaded_at?: string;
  role?: string;
  verification?: {
    provenance?: string;
    claimed_capture_time?: string | null;
    claimed_location?: string | null;
    device_location?: string | null;
    device_location_accuracy_m?: number | null;
  } | null;
}

export interface ExecutionWorkspace {
  available: boolean;
  evidence: EvidenceItem[];
  latest_review: {
    review_id: string;
    submitted_by: string;
    resolution_summary: string;
    evidence_ids: string[];
    decision: "approved" | "changes_requested" | null;
    reviewed_by?: string | null;
    remarks: string | null;
    policy_version?: string | null;
    work_performed?: string | null;
    completion_at?: string | null;
    assessment?: {
      observation: string;
      inconsistencies: string[];
      matching_evidence: string[];
      missing?: string[];
      /** What the next photo must have. */
      resend?: string[];
      metadata_warnings?: string[];
      uncertainty: string;
      recommended_action?: string;
      details?: string[];
      verdict?: "matched" | "suspicious" | "uncertain" | null;
      override_reason?: string | null;
      policy_decision?: "auto_accepted" | "supervisor_review_required" | null;
      baseline_source?: "repair_before" | "citizen_original" | "none" | null;
    } | null;
  } | null;
}

const VERDICT = {
  matched: "Photos match. A person must still confirm the repair.",
  suspicious: "Suspicious. Check the originals before you decide.",
  uncertain: "Uncertain. Ask for more evidence if you cannot tell.",
};

/** The system, not a person, asked for the proof again. */
export const askedBySystem = (review: ExecutionWorkspace["latest_review"]): boolean =>
  review?.decision === "changes_requested" && review.reviewed_by === "system:proof_check";

export default function ExecutionReview({
  workspace, path, token, actorId, canReview, canUpload, onChange, onUnauthorized,
}: {
  workspace: ExecutionWorkspace;
  path: string;
  token: string;
  actorId: string;
  canReview: boolean;
  canUpload: boolean;
  onChange: () => Promise<void>;
  onUnauthorized: () => void;
}) {
  const [role, setRole] = useState("general");
  const [file, setFile] = useState<File | null>(null);
  const uploadId = useRef<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const [remarks, setRemarks] = useState("");
  const [photoMayBePublic, setPhotoMayBePublic] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const review = workspace.latest_review;
  const pending = review?.decision === null;

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not complete this request.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="space-y-4">
      <SectionTitle>Evidence and verification</SectionTitle>
      <p className="text-iron">
        Evidence files are staff-only. Once a file is added, a different supervisor
        checks the fix, unless every automatic check of a routine case passes.
      </p>
      {error && <Notice tone="error">{error}</Notice>}

      {workspace.evidence.length > 0 && (
        <ul className="divide-y divide-brand-100">
          {workspace.evidence.map((item) => (
            <li key={item.evidence_id} className="flex items-center gap-4 py-2">
              {item.media_type.startsWith("image/") && (
                <StaffPhoto
                  path={`${path}/evidence/${item.evidence_id}`}
                  type={item.media_type}
                  alt={item.filename}
                  token={token}
                  className="size-20 shrink-0"
                />
              )}
              <span className="min-w-0 flex-1 break-all">
                {item.filename} ({Math.ceil(item.byte_count / 1024)} KB) {item.role?.replaceAll("_", " ")}
                {item.verification?.provenance && (
                  <span className="ml-2 text-xs text-iron">
                    · {item.verification.provenance.replaceAll("_", " ")}
                  </span>
                )}
                {item.verification?.claimed_capture_time && (
                  <span className="ml-2 text-xs text-iron">
                    · captured {item.verification.claimed_capture_time}
                  </span>
                )}
                {item.verification?.device_location && (
                  <span className="ml-2 text-xs text-iron">
                    · place of the phone {item.verification.device_location}
                    {item.verification.device_location_accuracy_m != null &&
                      `, exact to ${Math.round(item.verification.device_location_accuracy_m)} m`}
                  </span>
                )}
                {item.verification?.claimed_location && (
                  <span className="ml-2 text-xs text-iron">
                    · loc {item.verification.claimed_location}
                  </span>
                )}
              </span>
              <button
                type="button"
                className="btn btn-ghost shrink-0"
                disabled={busy}
                onClick={() => void run(async () => {
                  const blob = await apiFetch<Blob>(`${path}/evidence/${item.evidence_id}`, {
                    token, responseType: "blob", onUnauthorized,
                  });
                  const url = URL.createObjectURL(blob);
                  const link = document.createElement("a");
                  link.href = url;
                  link.download = item.filename;
                  link.click();
                  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
                })}
              >
                Download<span className="sr-only"> {item.filename}</span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {canUpload && !pending && workspace.evidence.length < 20 && (
        <form
          className="space-y-2"
          onSubmit={(event) => {
            event.preventDefault();
            const id = uploadId.current;
            if (!file || !id || busy) return;
            void run(async () => {
              if (file.size > 5 * 1024 * 1024) {
                setError("Evidence cannot exceed 5 MiB.");
                return;
              }
              // A photo of the repair needs its place. The server says so when it is missing.
              const place = role === "repair_after" ? await readPlace().catch(() => null) : null;
              await apiFetch(`${path}/evidence/${id}?role=${encodeURIComponent(role)}`, {
                method: "PUT",
                token,
                body: file,
                onUnauthorized,
                headers: {
                  "Content-Type": file.type,
                  "X-Evidence-Filename": encodeURIComponent(file.name),
                  ...(place ? placeHeaders(place) : {}),
                },
              });
              setFile(null);
              if (fileInput.current) fileInput.current.value = "";
              await onChange();
            });
          }}
        >
          <label className="block font-semibold">
            Evidence role
            <select className="input" value={role} onChange={(event) => {
              setRole(event.target.value);
              uploadId.current = crypto.randomUUID();
            }}>
              <option value="general">General evidence</option>
              <option value="repair_before">Before repair photo</option>
              <option value="repair_after">After repair photo</option>
              <option value="officer_note">Officer note</option>
            </select>
          </label>
          <label className="block font-semibold" htmlFor="execution-file">Add a JPEG, PNG, or PDF</label>
          <input
            id="execution-file"
            type="file"
            ref={fileInput}
            accept="image/jpeg,image/png,application/pdf"
            required
            className="input"
            disabled={busy}
            onChange={(event) => {
              setFile(event.currentTarget.files?.[0] ?? null);
              uploadId.current = crypto.randomUUID();
            }}
          />
          <button type="submit" className="btn btn-ghost" disabled={busy || !file}>Upload evidence</button>
        </form>
      )}

      {review && (
        <div className="space-y-3 rounded-control border border-brand-100 p-4">
          <h3 className="font-semibold">
            {review.decision === "approved"
              ? review.assessment?.policy_decision === "auto_accepted"
                ? "Routine completion verified automatically"
                : "Verification approved"
              : review.decision === "changes_requested"
                ? askedBySystem(review)
                  ? "The system asked for better proof"
                  : "Changes requested"
                : "Waiting for supervisory review"}
          </h3>
          <p className="whitespace-pre-wrap">{review.resolution_summary}</p>
          {review.work_performed && (
            <p className="text-sm text-iron">Work performed: {review.work_performed}</p>
          )}
          <p className="text-sm text-iron">
            {review.evidence_ids.length} evidence {review.evidence_ids.length === 1 ? "file" : "files"} submitted.
          </p>
          {review.assessment && (
            <div className="space-y-1 text-sm">
              {review.assessment.verdict && (
                <p className="font-semibold">{VERDICT[review.assessment.verdict]}</p>
              )}
              {review.assessment.baseline_source && (
                <p className="text-iron">
                  Comparison baseline:{" "}
                  {review.assessment.baseline_source === "citizen_original"
                    ? "Citizen problem photo"
                    : review.assessment.baseline_source === "repair_before"
                      ? "Before-repair photo"
                      : "None"}
                </p>
              )}
              <p>{review.assessment.observation}</p>
              {(review.assessment.details ?? []).map((line) => <p key={line}>{line}</p>)}
              {/* Reviews stored before the sentences existed only have the codes. */}
              {!review.assessment.details?.length && [
                ...review.assessment.inconsistencies,
                ...review.assessment.matching_evidence,
                ...(review.assessment.missing ?? []).map((m) => `missing_${m}`),
                ...(review.assessment.metadata_warnings ?? []),
              ].map(
                (issue) => <p key={issue}>{issue.replaceAll("_", " ")}</p>,
              )}
              {review.policy_version && <p className="text-iron">Policy version: {review.policy_version}</p>}
              {review.assessment.override_reason && (
                <p className="text-iron">Override reason: {review.assessment.override_reason}</p>
              )}
              <p>{review.assessment.uncertainty}</p>
            </div>
          )}
          {review.remarks && <p className="whitespace-pre-wrap">{review.remarks}</p>}
          {pending && canReview && review.submitted_by !== actorId && (
            <form
              className="space-y-2"
              onSubmit={(event) => {
                event.preventDefault();
                if (busy) return;
                const submitter = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
                const decision = submitter?.value;
                if (decision !== "approved" && decision !== "changes_requested") return;
                void run(async () => {
                  await apiFetch(`${path}/reviews/${review.review_id}/decision`, {
                    method: "PUT",
                    token,
                    body: { decision, remarks, photo_may_be_public: photoMayBePublic },
                    onUnauthorized,
                  });
                  setRemarks("");
                  setPhotoMayBePublic(false);
                  await onChange();
                });
              }}
            >
              <label className="block font-semibold" htmlFor="verification-remarks">Review remarks</label>
              <textarea
                id="verification-remarks"
                className="input"
                required
                minLength={3}
                maxLength={1500}
                value={remarks}
                onChange={(event) => setRemarks(event.target.value)}
              />
              <label className="flex items-start gap-2">
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={photoMayBePublic}
                  onChange={(event) => setPhotoMayBePublic(event.target.checked)}
                />
                <span>
                  Neighbours may see the photo of the fix. It shows no faces, number plates or
                  documents.
                </span>
              </label>
              <div className="flex flex-wrap gap-2">
                <button type="submit" className="btn btn-primary" value="approved" disabled={busy}>
                  Approve and send to citizen
                </button>
                <button type="submit" className="btn btn-ghost" value="changes_requested" disabled={busy}>
                  Request changes
                </button>
              </div>
            </form>
          )}
        </div>
      )}
    </section>
  );
}
