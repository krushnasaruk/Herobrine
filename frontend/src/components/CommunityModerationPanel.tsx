"use client";

import { useCallback, useEffect, useState } from "react";
import { CommunityPhoto } from "@/components/CommunityPhoto";
import { Notice, SectionTitle } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { humanize } from "@/lib/format";

interface ModerationItem {
  id: string;
  kind: string;
  text: string | null;
  state: "pending" | "active";
}

const REASONS = [
  { value: "public_safe", label: "Publicly safe" },
  { value: "identity_risk", label: "Identity or PII risk" },
  { value: "spam", label: "Spam or irrelevant" },
  { value: "insufficient_evidence", label: "Insufficient evidence" },
] as const;

export function CommunityModerationPanel() {
  const { session, logout } = useAuth();
  const [items, setItems] = useState<ModerationItem[]>([]);
  const [reasonById, setReasonById] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!session?.accessToken) return;
    try {
      const rows = await apiFetch<ModerationItem[]>("/community/moderation", {
        token: session.accessToken,
        onUnauthorized: logout,
      });
      setItems(rows);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load moderation queue.");
    }
  }, [session?.accessToken, logout]);

  useEffect(() => {
    void load();
  }, [load]);

  const decide = async (itemId: string, decision: "approve" | "hide" | "dismiss") => {
    if (!session?.accessToken || busy) return;
    const reason = reasonById[itemId] ?? (decision === "approve" ? "public_safe" : "spam");
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await apiFetch(`/community/moderation/${itemId}`, {
        method: "PATCH",
        token: session.accessToken,
        onUnauthorized: logout,
        body: { decision, reason },
      });
      setNotice(`Moderation decision '${decision}' recorded with reason '${reason}'.`);
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save moderation decision.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="space-y-4">
      <SectionTitle>Community moderation queue</SectionTitle>
      <p className="text-[14px] text-iron">
        Citizen comments, photos and false-report flags stay hidden from the public feed until an
        administrator reviews them. Reject photos that show faces, number plates or homes; a rejected
        photo is deleted. Decisions are audited and never close the underlying grievance.
      </p>
      {error && <Notice tone="error">{error}</Notice>}
      {notice && <Notice tone="success">{notice}</Notice>}
      {items.length === 0 ? (
        <p className="text-[14px] text-iron">Nothing is waiting for review.</p>
      ) : (
        <ul className="divide-y divide-brand-200 rounded-control border border-brand-200 bg-white">
          {items.map((item) => {
            const selectedReason = reasonById[item.id] ?? "public_safe";
            return (
              <li key={item.id} className="space-y-3 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold">
                    {humanize(item.kind)}{item.state === "active" && " (published)"}
                  </span>
                  <span className="text-sm text-iron tabular-nums">{item.id.slice(0, 8)}</span>
                </div>
                {item.kind === "photo" ? (
                  <CommunityPhoto path={`/community/moderation/${item.id}/photo`}
                    token={session?.accessToken} alt={`Resident photo ${item.id.slice(0, 8)} for review`} />
                ) : (
                  <p className="whitespace-pre-wrap text-[14px]">
                    {item.text || "No text supplied."}
                  </p>
                )}
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="Moderation reason"
                    className="input max-w-[220px]"
                    value={selectedReason}
                    disabled={busy}
                    onChange={(e) =>
                      setReasonById((prev) => ({ ...prev, [item.id]: e.target.value }))
                    }
                  >
                    {REASONS.map((r) => (
                      <option key={r.value} value={r.value}>
                        {r.label}
                      </option>
                    ))}
                  </select>
                  {item.state === "pending" && item.kind !== "flag" && (
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={busy}
                      onClick={() => void decide(item.id, "approve")}
                    >
                      Approve
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn btn-ghost"
                    disabled={busy}
                    onClick={() => void decide(item.id, "hide")}
                  >
                    Hide
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost"
                    disabled={busy}
                    onClick={() => void decide(item.id, "dismiss")}
                  >
                    Dismiss
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
