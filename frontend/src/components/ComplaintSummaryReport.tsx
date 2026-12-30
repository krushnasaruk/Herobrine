"use client";

import React from "react";
import { CheckCircle2, FileText, Printer, ShieldAlert, Sparkles } from "lucide-react";
import { RiskBadge, StatusBadge } from "@/components/StatusBadge";
import { CHANNEL_LABEL, LANGUAGE_LABEL, formatDateTime, humanize } from "@/lib/format";
import type { ComplaintSummaryReport } from "@/lib/types";

export function ComplaintSummaryReportPanel({
  report,
  departmentLabel,
  onJumpToWorkspace,
}: {
  report: ComplaintSummaryReport;
  departmentLabel: string;
  onJumpToWorkspace?: () => void;
}) {
  const totalProofs = report.proof_counts.total ?? 0;
  const photos = report.proof_counts.photo ?? 0;
  const videos = report.proof_counts.video ?? 0;
  const audios = report.proof_counts.audio ?? 0;

  return (
    <section
      aria-label="Complaint summary report"
      className="rounded-[4px] border border-brand-200 bg-brand-50/50 p-6 md:p-7"
    >
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-brand-200 pb-5">
        <div>
          <div className="flex flex-wrap items-center gap-2.5 text-[14px] font-semibold tracking-wide text-iron uppercase">
            <FileText className="size-4" />
            <span>Executive Incident Summary Report</span>
            <span>·</span>
            <span className="tabular-nums">{report.complaint_id}</span>
          </div>
          <h2 className="mt-1.5 text-[24px] leading-8 font-bold tracking-tight text-ink">
            {report.executive_headline}
          </h2>
          <p className="mt-1 text-[15px] text-iron">
            Filed via {CHANNEL_LABEL[report.originating_channel] ?? report.originating_channel} in{" "}
            {LANGUAGE_LABEL[report.language] ?? report.language} ·{" "}
            {formatDateTime(report.created_at)} · Reporter: {report.masked_citizen_ref}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 print:hidden">
          <button
            type="button"
            onClick={() => window.print()}
            className="btn btn-ghost flex items-center gap-2 text-[15px]"
          >
            <Printer className="size-4" />
            Print Brief
          </button>
          {onJumpToWorkspace && (
            <button
              type="button"
              onClick={onJumpToWorkspace}
              className="btn btn-primary text-[15px]"
            >
              Open Resolution Workspace →
            </button>
          )}
        </div>
      </div>

      <div className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-[4px] bg-white p-4 border border-brand-100">
          <div className="text-[13px] font-semibold text-iron uppercase">Operational Status</div>
          <div className="mt-1.5 flex items-center gap-2">
            <StatusBadge value={report.status} />
          </div>
          <div className="mt-1 text-[14px] text-iron">{departmentLabel}</div>
        </div>

        <div className="rounded-[4px] bg-white p-4 border border-brand-100">
          <div className="text-[13px] font-semibold text-iron uppercase">Priority &amp; SLA Risk</div>
          <div className="mt-1.5 text-[18px] font-bold tabular-nums">
            {report.priority_score !== null ? `${report.priority_score} / 100` : "Standard"}
            <span className="ml-2 text-[15px] font-normal text-iron">
              ({humanize(report.urgency)})
            </span>
          </div>
          <div className="mt-1 text-[14px] text-iron">
            {report.sla_risk_level ? (
              <>
                Risk: <RiskBadge value={report.sla_risk_level} />
                {report.sla_breach_probability !== null &&
                  ` (${Math.round(report.sla_breach_probability * 100)}%)`}
              </>
            ) : (
              `Target SLA: ${report.sla_days ?? 7} days`
            )}
          </div>
        </div>

        <div className="rounded-[4px] bg-white p-4 border border-brand-100">
          <div className="text-[13px] font-semibold text-iron uppercase">Citizen Proofs</div>
          <div className="mt-1.5 text-[18px] font-bold tabular-nums">
            {totalProofs} {totalProofs === 1 ? "file" : "files"}
          </div>
          <div className="mt-1 text-[14px] text-iron">
            {totalProofs > 0
              ? `${photos} photo · ${videos} video · ${audios} audio`
              : "No media proofs attached"}
          </div>
        </div>

        <div className="rounded-[4px] bg-white p-4 border border-brand-100">
          <div className="text-[13px] font-semibold text-iron uppercase">Execution &amp; Precedents</div>
          <div className="mt-1.5 text-[18px] font-bold tabular-nums">
            {report.active_work_order_count} active / {report.completed_work_order_count} done
          </div>
          <div className="mt-1 text-[14px] text-iron">
            {report.linked_incident_reference
              ? `Incident ${report.linked_incident_reference}`
              : `${report.similar_historical_count} RAG precedent(s)`}
          </div>
        </div>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
        <div className="space-y-4">
          <div>
            <h3 className="flex items-center gap-2 text-[16px] font-semibold text-ink">
              <Sparkles className="size-4 text-brand" />
              Synthesized Situation Summary
            </h3>
            <p className="mt-1.5 text-[16px] leading-7 text-ink">{report.executive_summary}</p>
          </div>

          <div className="rounded-[4px] border border-brand-100 bg-white p-4">
            <h3 className="flex items-center gap-2 text-[15px] font-semibold text-ink">
              <ShieldAlert className="size-4" />
              Deterministic Policy Verdict
            </h3>
            <p className="mt-1 text-[15px] leading-6 text-iron">{report.policy_verdict}</p>
            {report.historical_precedent_note && (
              <p className="mt-2 border-t border-brand-100 pt-2 text-[14px] leading-6 text-iron">
                <strong>Historical Case Memory:</strong> {report.historical_precedent_note}
              </p>
            )}
          </div>

          {report.decoded_proof_highlights.length > 0 && (
            <div>
              <h3 className="text-[15px] font-semibold text-ink">
                AI Agent Decoded Proof Findings
              </h3>
              <ul className="mt-1.5 list-disc space-y-1 pl-5 text-[15px] leading-6 text-iron">
                {report.decoded_proof_highlights.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <div className="rounded-[4px] border border-brand-200 bg-white p-5">
          <h3 className="flex items-center gap-2 text-[16px] font-bold text-ink">
            <CheckCircle2 className="size-4 text-brand" />
            Recommended Officer Action Plan
          </h3>
          <ol className="mt-3 list-decimal space-y-2 pl-5 text-[15px] leading-6 text-ink">
            {report.recommended_officer_next_steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
          {report.dispute_count > 0 && (
            <p className="mt-3 rounded bg-red-50 p-2.5 text-[14px] font-semibold text-danger">
              Reopened {report.dispute_count} time(s) by citizen dispute — verify field repair
              before re-proposing resolution.
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
