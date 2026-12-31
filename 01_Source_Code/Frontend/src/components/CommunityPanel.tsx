"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Notice, SectionTitle } from "@/components/ui";
import { API_BASE_URL, ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDateTime, plural } from "@/lib/format";
import { ComplaintCommunity } from "@/lib/types";

/** A plain <img> cannot send the sign-in token, and the page's security rules allow only data: images. */
async function loadPhoto(complaintId: string, token: string): Promise<string> {
  const res = await fetch(`${API_BASE_URL}/staff/complaints/${complaintId}/photo`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  if (!res.ok) throw new Error("photo");
  const blob = await res.blob();
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

/** The photo from the spot, where it was taken, and the neighbours' votes. */
export function CommunityPanel({
  complaintId,
  readOnly = false,
}: {
  complaintId: string;
  readOnly?: boolean;
}) {
  const { session, logout, eventSeq } = useAuth();
  const token = session?.accessToken;
  const [data, setData] = useState<ComplaintCommunity | null>(null);
  const [photoUrl, setPhotoUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    if (!token) return;
    try {
      setData(
        await apiFetch<ComplaintCommunity>(`/staff/complaints/${complaintId}/community`, {
          token,
          onUnauthorized: logout,
        }),
      );
      setError(null);
    } catch (err) {
      // 503: this server runs without PostgreSQL, so it has no photos or votes.
      if (err instanceof ApiError && err.status === 503) return;
      setError("We could not load the photo and votes. Please try again.");
    }
  }, [token, complaintId, logout]);

  useEffect(() => {
    void load();
  }, [load, eventSeq]);

  const hasPhoto = Boolean(data?.photo);
  useEffect(() => {
    if (!hasPhoto || !token) return;
    let active = true;
    loadPhoto(complaintId, token)
      .then((url) => active && setPhotoUrl(url))
      .catch(() => active && setError("We could not load the photo. Please try again."));
    return () => {
      active = false;
    };
  }, [hasPhoto, token, complaintId]);

  const setHidden = async (hidden: boolean) => {
    if (!token || saving) return;
    setSaving(true);
    try {
      await apiFetch(`/staff/complaints/${complaintId}/photo/visibility`, {
        method: "PUT",
        token,
        body: { hidden },
        onUnauthorized: logout,
      });
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "That did not work. Please try again.");
    } finally {
      setSaving(false);
    }
  };

  if (error) {
    return (
      <Notice tone="error" onRetry={() => void load()}>
        {error}
      </Notice>
    );
  }
  const photo = data?.photo;
  if (!data || (!data.is_public && !photo)) return null;

  return (
    <section>
      <SectionTitle>{photo ? "Photo from the spot" : "Neighbours' votes"}</SectionTitle>
      {photo && (
        <>
          {photoUrl ? (
            // eslint-disable-next-line @next/next/no-img-element -- needs the sign-in token
            <img
              src={photoUrl}
              alt="The problem, photographed by the citizen"
              className="mt-4 max-h-[520px] max-w-full rounded-panel"
            />
          ) : (
            <div className="skeleton mt-4 h-72" role="status" aria-label="Loading the photo" />
          )}
          <p className="mt-3">
            Taken {formatDateTime(photo.captured_at)} at{" "}
            <span className="font-semibold tabular-nums">
              {photo.latitude.toFixed(6)}, {photo.longitude.toFixed(6)}
            </span>
            , within {Math.ceil(photo.accuracy_m)} m.
          </p>
          <p className="text-[14px] text-iron">
            The phone reports the time and place. Neighbours do not see the location.
          </p>
        </>
      )}
      {data.is_public && (
        <p className="mt-3">
          Neighbours: <strong>{plural(data.upvotes, "upvote")}</strong>, {plural(data.downvotes, "downvote")}.
        </p>
      )}
      {data.fix_yes + data.fix_no > 0 && (
        <p className="mt-1">
          Is it really fixed? <strong>{plural(data.fix_yes, "neighbour")}</strong> said yes, {data.fix_no} said
          no. This is a hint, not a proof.
        </p>
      )}
      {photo && !readOnly && (data.is_public || photo.is_hidden) && (
        <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-3">
          <button
            type="button"
            disabled={saving}
            onClick={() => void setHidden(!photo.is_hidden)}
            className="btn btn-ghost"
          >
            {saving ? "Saving" : photo.is_hidden ? "Show photo to neighbours" : "Hide photo from neighbours"}
          </button>
          <span role="status" className={photo.flags > 0 && !photo.is_hidden ? "font-semibold text-danger" : "text-iron"}>
            {photo.is_hidden ? "Neighbours cannot see this photo. " : ""}
            {photo.flags > 0 ? `Flagged ${plural(photo.flags, "time")} by neighbours.` : ""}
          </span>
        </div>
      )}
    </section>
  );
}
