"use client";

import React, { useEffect, useRef, useState } from "react";
import { Download, Film, Image as ImageIcon, Mic, RefreshCw, ShieldCheck, Upload } from "lucide-react";
import { Notice, SectionTitle } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { formatDateTime, humanize } from "@/lib/format";
import type { IncidentProofRecord } from "@/lib/types";

const CONSISTENCY_BADGE: Record<string, string> = {
  consistent: "bg-ok/5 text-ok border-ok/40",
  mismatch: "bg-danger/5 text-danger border-danger/40",
  unclear: "bg-warn/5 text-warn border-warn/40",
  unverified: "bg-surface text-iron border-brand-200",
};

export function IncidentProofsPanel({
  complaintId,
  proofs,
  token,
  canUpload,
  readOnly = false,
  onChanged,
  onUnauthorized,
}: {
  complaintId: string;
  proofs: IncidentProofRecord[];
  token: string;
  canUpload: boolean;
  readOnly?: boolean;
  onChanged: () => Promise<void>;
  onUnauthorized: () => void;
}) {
  const [previewUrls, setPreviewUrls] = useState<Record<string, string>>({});
  const [mediaUrls, setMediaUrls] = useState<Record<string, string>>({});
  const [loadingMediaId, setLoadingMediaId] = useState<string | null>(null);
  const [redecodingId, setRedecodingId] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [caption, setCaption] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const createdUrlsRef = useRef<string[]>([]);

  useEffect(() => {
    let active = true;
    const loadPreviews = async () => {
      for (const item of proofs) {
        // Voice notes are small, so their player is ready without a click.
        if (item.media_kind === "audio" && item.byte_count < 2 * 1024 * 1024) {
          if (mediaUrls[item.proof_id]) continue;
          try {
            const sound = await apiFetch<Blob>(
              `/staff/complaints/${encodeURIComponent(complaintId)}/proofs/${item.proof_id}/media`,
              { token, responseType: "blob", onUnauthorized },
            );
            if (!active) return;
            const soundUrl = URL.createObjectURL(sound);
            createdUrlsRef.current.push(soundUrl);
            setMediaUrls((prev) => ({ ...prev, [item.proof_id]: soundUrl }));
          } catch {
            // The "Load Audio Player" button stays available.
          }
          continue;
        }
        if (!item.has_preview || previewUrls[item.proof_id]) continue;
        try {
          const blob = await apiFetch<Blob>(
            `/staff/complaints/${encodeURIComponent(complaintId)}/proofs/${item.proof_id}/preview`,
            { token, responseType: "blob", onUnauthorized },
          );
          if (!active) return;
          const url = URL.createObjectURL(blob);
          createdUrlsRef.current.push(url);
          setPreviewUrls((prev) => ({ ...prev, [item.proof_id]: url }));
        } catch {
          // Non-fatal preview fallback
        }
      }
    };
    void loadPreviews();
    return () => {
      active = false;
    };
  }, [complaintId, proofs, token, onUnauthorized, previewUrls, mediaUrls]);

  useEffect(() => {
    const urls = createdUrlsRef.current;
    return () => {
      for (const u of urls) {
        URL.revokeObjectURL(u);
      }
    };
  }, []);

  const loadFullMedia = async (item: IncidentProofRecord, download = false) => {
    setError(null);
    let url = mediaUrls[item.proof_id];
    if (!url) {
      setLoadingMediaId(item.proof_id);
      try {
        const blob = await apiFetch<Blob>(
          `/staff/complaints/${encodeURIComponent(complaintId)}/proofs/${item.proof_id}/media`,
          { token, responseType: "blob", onUnauthorized },
        );
        url = URL.createObjectURL(blob);
        createdUrlsRef.current.push(url);
        setMediaUrls((prev) => ({ ...prev, [item.proof_id]: url }));
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Could not load proof media.");
        return;
      } finally {
        setLoadingMediaId(null);
      }
    }
    if (download && url) {
      const a = document.createElement("a");
      a.href = url;
      a.download = item.filename;
      a.click();
    }
  };

  const handleRedecode = async (proofId: string) => {
    setRedecodingId(proofId);
    setError(null);
    setNotice(null);
    try {
      await apiFetch(
        `/staff/complaints/${encodeURIComponent(complaintId)}/proofs/${proofId}/redecode`,
        { method: "POST", token, onUnauthorized },
      );
      setNotice("AI agent re-decoded the proof against current complaint details.");
      await onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not re-decode proof.");
    } finally {
      setRedecodingId(null);
    }
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file || uploading) return;
    if (file.size > 15 * 1024 * 1024) {
      setError("Incident proof cannot exceed 15 MiB.");
      return;
    }
    setUploading(true);
    setError(null);
    setNotice(null);
    try {
      const form = new FormData();
      form.append("file", file);
      if (caption.trim()) form.append("caption", caption.trim());
      await apiFetch(`/complaints/${encodeURIComponent(complaintId)}/proofs`, {
        method: "POST",
        token,
        body: form,
        onUnauthorized,
      });
      setFile(null);
      setCaption("");
      if (fileInputRef.current) fileInputRef.current.value = "";
      setNotice("Incident proof uploaded and decoded by AI.");
      await onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to upload incident proof.");
    } finally {
      setUploading(false);
    }
  };

  const kindIcon = (kind: string) => {
    if (kind === "video") return <Film className="size-4 shrink-0" />;
    if (kind === "audio") return <Mic className="size-4 shrink-0" />;
    return <ImageIcon className="size-4 shrink-0" />;
  };

  return (
    <section className="space-y-5">
      <SectionTitle>Proof from the citizen ({proofs.length})</SectionTitle>
      <p className="text-[14px] text-iron">
        Photos, videos and voice notes. Speech is turned into text, and AI describes what a photo
        or video shows. Check the original before you act.
      </p>

      {error && <Notice tone="error">{error}</Notice>}
      {notice && <Notice tone="success">{notice}</Notice>}

      {proofs.length === 0 ? (
        <p className="rounded-panel border border-brand-100 bg-surface p-4 text-[14px] text-iron">
          No citizen photos, videos, or audio proofs are attached to this complaint yet. Citizens
          can send media during Telegram intake or afterwards with{" "}
          <code className="font-mono">/proof {complaintId}</code>.
        </p>
      ) : (
        <ul className="space-y-5">
          {proofs.map((item, idx) => {
            const analysis = item.decoded_analysis;
            const tech = analysis.technical;
            const fullUrl = mediaUrls[item.proof_id];
            const thumbUrl = previewUrls[item.proof_id];
            const badgeClass =
              CONSISTENCY_BADGE[analysis.consistency_with_complaint] ??
              CONSISTENCY_BADGE.unverified;

            return (
              <li
                key={item.proof_id}
                className="rounded-panel border border-brand-200 bg-white p-5 space-y-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2 font-semibold text-ink">
                      {kindIcon(item.media_kind)}
                      <span>
                        Proof #{idx + 1}: {humanize(item.media_kind)} — {item.filename}
                      </span>
                      <span
                        className={`rounded-control border px-2 py-0.5 text-[12px] font-semibold ${badgeClass}`}
                      >
                        {humanize(analysis.consistency_with_complaint)}
                      </span>
                      {analysis.severity_indicator !== "unknown" && (
                        <span className="rounded-control bg-page px-2 py-0.5 text-[12px] font-semibold text-ink">
                          Severity: {humanize(analysis.severity_indicator)}
                        </span>
                      )}
                    </div>
                    <p className="mt-0.5 text-[14px] text-iron">
                      Via {humanize(item.originating_channel)} ·{" "}
                      {Math.max(1, Math.round(item.byte_count / 1024))} KB ·{" "}
                      {formatDateTime(item.uploaded_at)} · SHA-256{" "}
                      <code className="font-mono">{item.sha256.slice(0, 12)}…</code>
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {!fullUrl && (
                      <button
                        type="button"
                        disabled={loadingMediaId === item.proof_id}
                        onClick={() => void loadFullMedia(item, false)}
                        className="btn btn-primary text-[14px]"
                      >
                        {loadingMediaId === item.proof_id
                          ? "Loading…"
                          : item.media_kind === "photo"
                            ? "View Full Photo"
                            : item.media_kind === "video"
                              ? "Load Video Player"
                              : "Load Audio Player"}
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={loadingMediaId === item.proof_id}
                      onClick={() => void loadFullMedia(item, true)}
                      className="btn btn-ghost flex items-center gap-1.5 text-[14px]"
                    >
                      <Download className="size-3.5" />
                      Download
                    </button>
                    {!readOnly && (<button
                      type="button"
                      disabled={redecodingId === item.proof_id}
                      onClick={() => void handleRedecode(item.proof_id)}
                      className="btn btn-ghost flex items-center gap-1.5 text-[14px]"
                    >
                      <RefreshCw className="size-3.5" />
                      {redecodingId === item.proof_id ? "Decoding…" : "Re-decode"}
                    </button>)}
                  </div>
                </div>

                {/* Inline Media Preview / Player */}
                {item.media_kind !== "audio" && (fullUrl || thumbUrl) && (
                  <div className="rounded-panel bg-surface p-3">
                    {item.media_kind === "photo" && (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={fullUrl || thumbUrl}
                        alt={`Citizen proof ${item.filename}`}
                        className="max-h-96 rounded-control border border-brand-100 object-contain"
                      />
                    )}
                    {item.media_kind === "video" &&
                      (fullUrl ? (
                        <video
                          src={fullUrl}
                          poster={thumbUrl}
                          controls
                          preload="metadata"
                          className="max-h-96 w-full rounded-control border border-brand-100 bg-black"
                        />
                      ) : (
                        thumbUrl && (
                          <div className="space-y-1.5">
                            {/* eslint-disable-next-line @next/next/no-img-element */}
                            <img
                              src={thumbUrl}
                              alt={`Extracted video keyframe for ${item.filename}`}
                              className="max-h-64 rounded-control border border-brand-100 object-contain"
                            />
                            <p className="text-[13px] text-iron">
                              Extracted video keyframe preview — click &ldquo;Load Video
                              Player&rdquo; to watch full clip.
                            </p>
                          </div>
                        )
                      ))}
                  </div>
                )}
                {item.media_kind === "audio" && fullUrl && (
                  <div className="rounded-panel bg-surface p-3">
                    <audio src={fullUrl} controls className="w-full" />
                  </div>
                )}

                {item.caption && (
                  <p className="text-[13px] text-ink">
                    <strong>Citizen caption:</strong> {item.caption}
                  </p>
                )}

                {/* Agent Decoded Findings */}
                <div className="rounded-panel bg-surface p-4 space-y-2 text-[13px]">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-ink">{item.media_kind === "audio" ? "Recording" : "What the AI sees"}</span>
                    <span className="text-[13px] text-iron">
                      Mode: {humanize(analysis.decode_mode)}
                      {analysis.model ? ` (${analysis.model})` : ""}
                    </span>
                  </div>
                  {!(item.media_kind === "audio" && analysis.transcript) && (
                    <p className="text-ink leading-6">{analysis.summary}</p>
                  )}

                  {analysis.transcript && (
                    <div className="rounded-control bg-white p-3 border border-brand-100">
                      <div className="text-[13px] font-semibold text-iron uppercase">
                        What the citizen said, as text
                        {analysis.detected_language ? ` (${analysis.detected_language})` : ""}
                      </div>
                      <p className="mt-1 whitespace-pre-wrap text-ink">{analysis.transcript}</p>
                    </div>
                  )}

                  {analysis.extracted_visible_text && (
                    <p className="text-[14px] text-iron">
                      <strong>Visible Text (OCR):</strong> {analysis.extracted_visible_text}
                    </p>
                  )}

                  {analysis.detected_elements.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {analysis.detected_elements.map((tag) => (
                        <span
                          key={tag}
                          className="rounded-control bg-white px-2.5 py-0.5 text-[13px] font-medium text-iron border border-brand-200"
                        >
                          {humanize(tag)}
                        </span>
                      ))}
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1 pt-1 text-[13px] text-iron">
                    {tech.width && tech.height && (
                      <span>
                        Dimensions: {tech.width}×{tech.height}px
                      </span>
                    )}
                    {tech.duration_seconds !== null && (
                      <span>Duration: {tech.duration_seconds}s</span>
                    )}
                    {tech.video_codec && <span>Video: {tech.video_codec}</span>}
                    {tech.audio_codec && <span>Audio: {tech.audio_codec}</span>}
                    {analysis.prompt_injection_filtered && (
                      <span className="flex items-center gap-1 font-semibold text-warn">
                        <ShieldCheck className="size-3.5" />
                        Untrusted instructions neutralized
                      </span>
                    )}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}

      {canUpload && proofs.length < 5 && (
        <form
          onSubmit={(e) => void handleUpload(e)}
          className="rounded-panel border border-brand-200 bg-surface p-4 space-y-3"
        >
          <h3 className="flex items-center gap-2 text-[14px] font-semibold">
            <Upload className="size-4" />
            Attach Incident Proof (Photo, Video, or Audio)
          </h3>
          <div className="grid gap-3 sm:grid-cols-2">
            <input
              ref={fileInputRef}
              type="file"
              accept="image/jpeg,image/png,image/webp,video/mp4,video/webm,video/quicktime,audio/*"
              required
              disabled={uploading}
              onChange={(e) => setFile(e.currentTarget.files?.[0] ?? null)}
              className="input text-[13px]"
            />
            <input
              type="text"
              value={caption}
              disabled={uploading}
              onChange={(e) => setCaption(e.target.value)}
              placeholder="Optional context note or caption"
              maxLength={500}
              className="input text-[13px]"
            />
          </div>
          <button type="submit" disabled={!file || uploading} className="btn btn-ghost text-[13px]">
            {uploading ? "Uploading & Decoding…" : "Upload & Decode Proof"}
          </button>
        </form>
      )}
    </section>
  );
}
