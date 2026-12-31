"use client";

import React, { useState } from "react";
import { FlaskConical, LockKeyhole } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { KpiRow, Panel, PillGroup } from "@/components/ui";
import { AUDIT_ACTION, EXAMPLE_AUDIT, type AuditActor } from "@/lib/audit-example";
import { formatDateTime, humanize } from "@/lib/format";

const ACTORS = [
  ["all", "Everyone"],
  ["user", "People"],
  ["system", "Rules and timers"],
  ["ai_system", "AI"],
] as const;

export default function AuditPage() {
  const [actor, setActor] = useState<AuditActor | "all">("all");
  const rows = EXAMPLE_AUDIT.filter((row) => actor === "all" || row.actor_type === actor);
  const count = (type: AuditActor) => EXAMPLE_AUDIT.filter((row) => row.actor_type === type).length;

  return (
    <AppShell
      allowedRoles={["collector"]}
      title="Audit overview"
      subtitle="Who did what, and whether a person, a fixed rule or the AI did it. Nobody can change a record here."
    >
      <p
        role="note"
        className="flex items-start gap-3 rounded-panel border border-warn/40 px-4 py-3 text-[15px] leading-6 text-warn"
      >
        <FlaskConical aria-hidden className="mt-0.5 size-5 shrink-0" />
        <span>
          <span className="font-semibold">Example data.</span> This page is not connected yet. Every figure and record
          below is made up.
        </span>
      </p>

      <KpiRow
        label="Example figures"
        items={[
          { label: "Records", value: EXAMPLE_AUDIT.length, note: "Example, one day" },
          { label: "By people", value: count("user"), note: "Example. Staff and citizens" },
          { label: "By rules and timers", value: count("system"), note: "Example. No AI involved" },
          { label: "By the AI", value: count("ai_system"), note: "Example. The AI only suggests" },
          {
            label: "On sensitive cases",
            value: EXAMPLE_AUDIT.filter((row) => row.sensitive).length,
            note: "Example. Details stay hidden",
          },
        ]}
      />

      <Panel title="Example records" note="Newest first">
        <div className="mb-4 flex">
          <PillGroup label="Done by" options={ACTORS} value={actor} onChange={setActor} />
        </div>
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Example audit records">
          <table className="data-table min-w-[640px]">
            <thead>
              <tr>
                <th scope="col">What happened</th>
                <th scope="col">Done by</th>
                <th scope="col">Case</th>
                <th scope="col">Time</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <th scope="row">{AUDIT_ACTION[row.action] ?? humanize(row.action)}</th>
                  <td>{row.actor}</td>
                  <td className="whitespace-nowrap">
                    {row.complaint_id ?? "No case"}
                    {row.sensitive && (
                      <span className="mt-0.5 flex items-center gap-1.5 text-[13px] text-iron">
                        <LockKeyhole aria-hidden className="size-3.5" />
                        Sensitive
                      </span>
                    )}
                  </td>
                  <td className="whitespace-nowrap text-iron">{formatDateTime(row.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </AppShell>
  );
}
