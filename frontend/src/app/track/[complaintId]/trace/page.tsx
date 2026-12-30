"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { PublicFrame } from "@/components/PublicFrame";
import { Notice } from "@/components/ui";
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
    <PublicFrame
      back={{ href: `/track/${complaintId}`, label: "Back to complaint tracking" }}
      title={
        <>
          Complaint trace <span>{complaintId}</span>
        </>
      }
      subtitle="Each recorded decision on this complaint. Read-only, with personal details removed."
    >        {error && (
          <Notice tone="error">{error}</Notice>
        )}

        {!trace && !error && <p className="text-[17px] text-iron">Loading public trace…</p>}

        {trace && (
          <div className="space-y-8">
            <section className="grid gap-4 panel sm:grid-cols-2 lg:grid-cols-4">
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
              <section className="panel">
                <h2 className="text-[17px] font-semibold tracking-[-0.015em]">What the rules decided</h2>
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

            <section className="panel">
              <h2 className="text-[17px] font-semibold tracking-[-0.015em]">Audit timeline ({trace.ai_audit_events.length})</h2>
              {trace.ai_audit_events.length === 0 ? (
                <p className="mt-3 text-[16px] text-iron">No audit events recorded yet.</p>
              ) : (
                <ol className="mt-4 space-y-4 border-l-2 border-brand-200 pl-5">
                  {trace.ai_audit_events.map((ev, idx) => (
                    <li key={`${ev.timestamp}-${idx}`}>
                      <div className="flex flex-wrap items-baseline gap-2">
                        <span className="font-semibold">{humanize(ev.action)}</span>
                        <span className="rounded-control bg-surface px-2 py-0.5 text-[13px] font-medium text-iron">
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

            <section className="panel">
              <h2 className="text-[17px] font-semibold tracking-[-0.015em]">
                AI runs ({trace.executions.length})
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
                      className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-brand-100 p-3 text-[14px]"
                    >
                      <div>
                        <div className="font-semibold">{formatDateTime(ex.started_at)}</div>
                        <div className="text-iron">{ex.span_count} recorded steps</div>
                      </div>
                      <div className="text-right">
                        <span className="rounded-control bg-surface px-2 py-0.5 font-semibold">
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
    </PublicFrame>
  );
}
