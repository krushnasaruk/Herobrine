"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Flag } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { StatusBadge } from "@/components/StatusBadge";
import { ListSkeleton, Notice } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, plural, shortCategory } from "@/lib/format";
import { RankedComplaint } from "@/lib/types";

const LIMIT = 100;

export default function TopVotedPage() {
  const { session, logout, eventSeq } = useAuth();
  const [items, setItems] = useState<RankedComplaint[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!session?.accessToken) return;
    try {
      const res = await apiFetch<{ items: RankedComplaint[] }>(`/staff/community/top?limit=${LIMIT}`, {
        onCached: (previous) => setItems(previous.items),
        token: session.accessToken,
        onUnauthorized: logout,
      });
      setItems(res.items);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not load the list. Please try again.");
    }
  }, [session?.accessToken, logout]);

  useEffect(() => {
    void load();
  }, [load, eventSeq]);

  return (
    <AppShell
      allowedRoles={["officer", "supervisor", "admin"]}
      title="Top voted"
      subtitle="Open complaints that neighbours voted for in the app. Votes are a hint. They never change the urgency or close a case."
    >
      {error && (
        <Notice tone="error" onRetry={() => void load()}>
          {error}
        </Notice>
      )}

      {!items ? (
        !error && <ListSkeleton rows={6} label="Loading complaints" />
      ) : (
        <section>
          <h2 role="status" className="text-[20px] leading-7 font-semibold tracking-[-0.02em]">
            {items.length === LIMIT ? `Top ${LIMIT} complaints` : plural(items.length, "complaint")}
          </h2>
          {items.length === 0 ? (
            <p className="mt-3 max-w-[60ch] text-[16px] leading-6 text-iron">
              No open complaint is shared yet. They appear here when citizens share a complaint with their area.
            </p>
          ) : (
            <div className="mt-4 overflow-x-auto" tabIndex={0} role="region" aria-label="Top voted complaints">
              <table className="data-table min-w-[900px]">
                <thead>
                  <tr>
                    <th scope="col">Rank</th>
                    <th scope="col">Complaint</th>
                    <th scope="col">Votes</th>
                    <th scope="col">Village or town</th>
                    <th scope="col">Department</th>
                    <th scope="col">Status</th>
                    <th scope="col">Sent</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((row, i) => (
                    <tr key={row.complaint_id}>
                      <td className="text-[17px] font-semibold text-iron tabular-nums">{i + 1}</td>
                      <td>
                        <Link
                          href={`/dashboard/complaints/${row.complaint_id}`}
                          className="text-[15px] font-semibold underline-offset-4 hover:underline"
                        >
                          {shortCategory(row.category_label)}
                        </Link>
                        <p className="line-clamp-2 max-w-[48ch] text-iron">{row.description}</p>
                        <div className="text-iron">{row.complaint_id}</div>
                        {row.photo_flags > 0 && (
                          <div className="mt-1 inline-flex items-center gap-1.5 font-semibold text-danger">
                            <Flag aria-hidden className="size-4" />
                            Photo flagged {plural(row.photo_flags, "time")}
                          </div>
                        )}
                      </td>
                      <td className="whitespace-nowrap">
                        <div className="text-[17px] font-bold tabular-nums">{row.score}</div>
                        <div className="text-iron">
                          {row.upvotes} up, {row.downvotes} down
                        </div>
                      </td>
                      <td>{row.area_name}</td>
                      <td>{row.department_name ?? "None yet"}</td>
                      <td>
                        <StatusBadge value={row.status} />
                      </td>
                      <td className="whitespace-nowrap">{formatDate(row.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </AppShell>
  );
}
