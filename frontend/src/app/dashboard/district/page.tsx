"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ArrowUp } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { CaseList, CasePanel, useCaseDesk, type DeskCase, type TeamMember } from "@/components/CaseDesk";
import { BarList } from "@/components/charts";
import { KpiRow, KpiSkeleton, ListSkeleton, Notice, Panel, SectionTitle } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { plural } from "@/lib/format";
import { LEVELS } from "@/lib/roles";

interface Counts {
  total: number;
  open: number;
  late: number;
  escalated: number;
  reopened?: number;
}

interface Overview {
  scope: string;
  generated_at: string;
  totals: Counts;
  levels: Array<{ level: number; cases: number }>;
  areas: Array<Counts & { name: string }>;
  departments: Array<Counts & { name: string }>;
  attention: DeskCase[];
  chain: Array<{ title: string; role: string; offices: number; people: number }>;
  pending_supervisor_reviews?: number;
  pending_sensitive_reviews?: number;
  repeatedly_reopened_count?: number;
  recurring_areas?: Array<Counts & { name: string }>;
  reopened_cases?: DeskCase[];
}

function CountTable({ rows, label }: { rows: Array<Counts & { name: string }>; label: string }) {
  if (rows.length === 0) return <p className="text-[15px] text-iron">No complaints yet.</p>;
  return (
    <div className="max-h-[480px] overflow-auto" tabIndex={0} role="region" aria-label={label}>
      <table className="data-table min-w-[420px]">
        <thead>
          <tr>
            <th scope="col">Name</th>
            <th scope="col">Open</th>
            <th scope="col">Late</th>
            <th scope="col">Escalated</th>
            <th scope="col">All</th>
          </tr>
        </thead>
        <tbody className="tabular-nums">
          {rows.map((row) => (
            <tr key={row.name}>
              <th scope="row">{row.name}</th>
              <td>{row.open}</td>
              <td className={row.late ? "font-semibold text-danger" : ""}>{row.late}</td>
              <td>{row.escalated}</td>
              <td>{row.total}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function DistrictPage() {
  const { session, logout, eventSeq } = useAuth();
  const token = session?.accessToken;
  const [view, setView] = useState<Overview | null>(null);
  const [people, setPeople] = useState<TeamMember[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    try {
      setView(
        await apiFetch<Overview>("/district/overview", { token, onUnauthorized: logout, onCached: setView }),
      );
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not load the district. Please try again.");
    }
    try {
      setPeople((await apiFetch<{ people: TeamMember[] }>("/staff/team", { token, onUnauthorized: logout })).people);
    } catch {
      // Only the officer list of the assign form needs it.
    }
  }, [token, logout]);

  useEffect(() => {
    void load();
  }, [load, eventSeq]);

  const desk = useCaseDesk(load);

  return (
    <AppShell
      allowedRoles={["authority_head", "collector"]}
      title="District"
      subtitle={
        view
          ? `${view.scope}. Which areas and departments are late, and which cases have moved up.`
          : "Which areas and departments are late, and which cases have moved up."
      }
    >
      {error && (
        <Notice tone="error" onRetry={() => void load()}>
          {error}
        </Notice>
      )}
      {!view ? (
        !error && (
          <>
            <KpiSkeleton count={4} />
            <ListSkeleton rows={6} label="Loading district" />
          </>
        )
      ) : (
        <>
          <KpiRow
            label="Key figures"
            items={[
              { label: "Open now", value: view.totals.open, note: `Of ${plural(view.totals.total, "complaint")} in total` },
              { label: "Late", value: view.totals.late, note: "Open past the deadline", alarm: view.totals.late > 0 },
              { label: "Escalated", value: view.totals.escalated, note: "Open and moved to a higher level" },
              {
                label: "Human help queue",
                value: view.levels[3]?.cases ?? 0,
                note: "Every level was tried. Someone has to step in.",
                alarm: (view.levels[3]?.cases ?? 0) > 0,
              },
              {
                label: "Pending supervisor checks",
                value: view.pending_supervisor_reviews ?? 0,
                note: `${plural(view.pending_sensitive_reviews ?? 0, "sensitive case")} open`,
                alarm: (view.pending_sensitive_reviews ?? 0) > 0,
              },
              {
                label: "Repeatedly reopened",
                value: view.repeatedly_reopened_count ?? 0,
                note: "Disputed by citizens twice or more",
                alarm: (view.repeatedly_reopened_count ?? 0) > 0,
              },
            ]}
          />

          <section>
            <SectionTitle>Who a case goes to</SectionTitle>
            <p className="mt-1.5 max-w-[75ch] text-[14px] leading-6 text-iron">
              A missed deadline moves a case from the officer to the supervisor, then to the authority head, then to
              the human help queue. The collector watches all of it and does not change cases.
            </p>
            <ol className="mt-5 grid gap-3 md:grid-cols-4">
              {view.chain.map((step, i) => (
                <li key={step.role} className="panel relative">
                  <p className="eyebrow">Step {i + 1}</p>
                  <p className="mt-2 text-[17px] font-semibold">{step.title}</p>
                  <p className="mt-1 text-[13px] text-iron">
                    {plural(step.offices, "office")}, {plural(step.people, "person", "people")} with a post
                  </p>
                  {i > 0 && <ArrowUp aria-hidden className="absolute top-4 right-4 size-4 text-iron md:rotate-90" />}
                </li>
              ))}
            </ol>
          </section>

          <div className="grid grid-cols-[minmax(0,1fr)] gap-6 xl:grid-cols-[3fr_2fr]">
            <Panel title="Talukas and towns" note="From the chosen area, or the place the citizen wrote">
              <CountTable rows={view.areas} label="Talukas and towns" />
            </Panel>
            <Panel title="Where open cases are" note="By escalation level">
              <BarList
                label="Open cases by level"
                items={view.levels
                  .map((step) => ({ key: String(step.level), label: LEVELS[step.level], value: step.cases }))
                  .sort((a, b) => b.value - a.value)}
              />
            </Panel>
          </div>

          <Panel title="Departments">
            <CountTable rows={view.departments} label="Departments" />
          </Panel>

          {view.recurring_areas && view.recurring_areas.length > 0 && (
            <Panel title="Recurring hotspots" note="Areas with repeated reopenings, escalations, or overdue queues">
              <CountTable rows={view.recurring_areas} label="Recurring hotspots" />
            </Panel>
          )}

          {view.reopened_cases && view.reopened_cases.length > 0 && (
            <CaseList
              title="Repeatedly reopened or escalated reviews"
              empty="None."
              items={view.reopened_cases}
              desk={desk}
            />
          )}
          <CaseList
            title="Cases that need attention"
            empty="Nothing is late or escalated."
            items={view.attention}
            desk={desk}
          />
          <CasePanel desk={desk} people={people} />
        </>
      )}
    </AppShell>
  );
}
