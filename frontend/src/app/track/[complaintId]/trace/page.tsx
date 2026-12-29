"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { apiFetch, ApiError } from "@/lib/api";
import { formatDateTime, humanize } from "@/lib/format";
import { PublicComplaintTraceResponse } from "@/lib/types";

export default function PublicComplaintTracePage() {
  const params = useParams<{ complaintId: string }>();
  const complaintId = String(params.complaintId || "");
  const [trace, setTrace] = useState<PublicComplaintTraceResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!complaintId) return;
    apiFetch<PublicComplaintTraceResponse>(
      `/observability/public/complaints/${encodeURIComponent(complaintId)}`,
    )
      .then((res) => {
        setTrace(res);
        setError(null);
      })
      .catch((err) => {
        setError(
          err instanceof ApiError ? err.message : "Could not load public trace for this complaint.",
        );
      });
  }, [complaintId]);

  return (
    <div className="min-h-[100dvh] bg-white text-ink">
      <header className="border-b border-brand-100 bg-white">
        <div className="page-width flex flex-wrap items-center justify-between gap-4 py-4">
          <Link href="/" className="text-2xl font-bold tracking-tight">
            TakrarSetu
          </Link>
          <span className="rounded bg-brand-50 px-3 py-1 text-[14px] font-semibold text-brand-700">
            Public Read-Only Trace (PII Redacted)
          </span>
        </div>
      </header>

      <main className="page-width py-10">
        <div className="mb-6">
          <Link href={`/track/${complaintId}`} className="text-link text-[15px] font-medium">
            ← Back to complaint tracking
          </Link>
          <h1 className="mt-2 text-3xl font-bold tracking-tight">
            Complaint Trace: <span className="tabular-nums">{complaintId}</span>
          </h1>
          <p className="mt-1 text-[16px] text-iron">
            Decision-level observability and deterministic policy audit trail. Personal identifiers
            are redacted.
          </p>
        </div>

        {error && (
          <div className="rounded border border-red-200 bg-red-50 p-4 text-[16px] text-red-800">
            {error}
          </div>
        )}

        {!trace && !error && <p className="text-[17px] text-iron">Loading public trace…</p>}

        {trace && (
          <div className="space-y-8">
            <section className="grid gap-4 rounded border border-brand-100 bg-brand-50/40 p-6 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <div className="text-[14px] text-iron">Status</div>
                <div className="text-[18px] font-semibold">{humanize(trace.status)}</div>
              </div>
              <div>
                <div className="text-[14px] text-iron">Category</div>
                <div className="text-[18px] font-semibold">{trace.category_label}</div>
              </div>
              <div>
                <div className="text-[14px] text-iron">Department</div>
                <div className="text-[18px] font-semibold">
                  {trace.assigned_department_code
                    ? trace.assigned_department_code.toUpperCase()
                    : "Pending routing"}
                </div>
              </div>
              <div>
                <div className="text-[14px] text-iron">Updated</div>
                <div className="text-[18px] font-semibold">{formatDateTime(trace.updated_at)}</div>
              </div>
            </section>

            {trace.policy_summary && (
              <section className="rounded border border-brand-100 p-6">
                <h2 className="text-xl font-bold">Deterministic Policy Gate</h2>
                <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                  <div>
                    <div className="text-[14px] text-iron">Route Type</div>
                    <div className="font-semibold">{humanize(trace.policy_summary.route_type)}</div>
                  </div>
                  <div>
                    <div className="text-[14px] text-iron">Sensitive Case</div>
                    <div className="font-semibold">
                      {trace.policy_summary.is_sensitive ? "Yes (Protected)" : "No"}
                    </div>
                  </div>
                  <div>
                    <div className="text-[14px] text-iron">Identity Hiding</div>
                    <div className="font-semibold">
                      {trace.policy_summary.identity_hiding_required ? "Enforced" : "Standard"}
                    </div>
                  </div>
                  <div>
                    <div className="text-[14px] text-iron">Human Review</div>
                    <div className="font-semibold">
                      {trace.policy_summary.requires_human_review ? "Required" : "Eligible Auto"}
                    </div>
                  </div>
                </div>
                {trace.policy_summary.reason_code && (
                  <p className="mt-4 text-[15px] text-iron">
                    {humanize(trace.policy_summary.reason_code)}
                  </p>
                )}
              </section>
            )}

            <section className="rounded border border-brand-100 p-6">
              <h2 className="text-xl font-bold">Audit Timeline ({trace.ai_audit_events.length})</h2>
              {trace.ai_audit_events.length === 0 ? (
                <p className="mt-3 text-[16px] text-iron">No audit events recorded yet.</p>
              ) : (
                <ol className="mt-4 space-y-4 border-l-2 border-brand-200 pl-5">
                  {trace.ai_audit_events.map((ev, idx) => (
                    <li key={`${ev.timestamp}-${idx}`}>
                      <div className="flex flex-wrap items-baseline gap-2">
                        <span className="font-semibold">{humanize(ev.action)}</span>
                        <span className="rounded bg-brand-50 px-2 py-0.5 text-[13px] font-medium text-brand-700">
                          {ev.actor_type.toUpperCase()}
                        </span>
                      </div>
                      <div className="text-[13px] text-iron">{formatDateTime(ev.timestamp)}</div>
                      <p className="mt-1 text-[15px]">{humanize(ev.reason_code)}</p>
                    </li>
                  ))}
                </ol>
              )}
            </section>

            <section className="rounded border border-brand-100 p-6">
              <h2 className="text-xl font-bold">
                AI Execution Spans ({trace.executions.length})
              </h2>
              {trace.executions.length === 0 ? (
                <p className="mt-3 text-[16px] text-iron">
                  No execution trace spans recorded for this ticket yet.
                </p>
              ) : (
                <div className="mt-4 space-y-3">
                  {trace.executions.map((ex, index) => (
                    <div
                      key={`${ex.started_at}-${index}`}
                      className="flex flex-wrap items-center justify-between gap-3 rounded border border-brand-100 p-3 text-[14px]"
                    >
                      <div>
                        <div className="font-semibold">{formatDateTime(ex.started_at)}</div>
                        <div className="text-iron">{ex.span_count} recorded steps</div>
                      </div>
                      <div className="text-right">
                        <span className="rounded bg-brand-50 px-2 py-0.5 font-semibold">
                          {humanize(ex.status)}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        )}
      </main>
    </div>
  );
}
