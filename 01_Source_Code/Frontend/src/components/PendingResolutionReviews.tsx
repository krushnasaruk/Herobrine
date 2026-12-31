"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { ApiError, apiFetch } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { Notice, SectionTitle } from "@/components/ui";

interface PendingReviewPage {
  available: boolean;
  items: { complaint_id: string; submitted_at: string }[];
  next_after: number | null;
}

export default function PendingResolutionReviews() {
  const { session, logout, eventSeq } = useAuth();
  const [page, setPage] = useState<PendingReviewPage | null>(null);
  const [history, setHistory] = useState<number[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async (after = 0) => {
    if (!session?.accessToken) return;
    setLoading(true);
    setError("");
    try {
      const result = await apiFetch<PendingReviewPage>(`/staff/resolution-reviews?after=${after}`, {
        token: session.accessToken,
        onUnauthorized: logout,
      });
      setPage(result);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load pending verifications.");
    } finally {
      setLoading(false);
    }
  }, [session?.accessToken, logout]);

  const current = history.at(-1) ?? 0;
  useEffect(() => { void load(current); }, [load, current, eventSeq]);

  if (page?.available === false) return null;

  return (
    <section className="space-y-3 text-[14px]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <SectionTitle>Pending resolution verification</SectionTitle>
        <button type="button" className="btn btn-ghost" disabled={loading} onClick={() => void load(current)}>
          Refresh
        </button>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {loading && <p role="status">Loading verifications…</p>}
      {!loading && page?.items.length === 0 && <p>No reviews to show on this page.</p>}
      {page && page.items.length > 0 && (
        <ul className="divide-y divide-brand-100">
          {page.items.map((item) => (
            <li key={item.complaint_id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <Link className="text-link font-medium tabular-nums" href={`/dashboard/complaints/${item.complaint_id}`}>
                {item.complaint_id}
              </Link>
              <span>{formatDateTime(item.submitted_at)}</span>
            </li>
          ))}
        </ul>
      )}
      <div className="flex gap-2">
        {history.length > 0 && (
          <button
            type="button"
            className="btn btn-ghost"
            disabled={loading}
            onClick={() => setHistory((previous) => previous.slice(0, -1))}
          >
            Previous
          </button>
        )}
        {page?.next_after != null && (
          <button
            type="button"
            className="btn btn-ghost"
            disabled={loading}
            onClick={() => {
              const next = page.next_after;
              if (next != null) setHistory((previous) => [...previous, next]);
            }}
          >
            Next
          </button>
        )}
      </div>
    </section>
  );
}
