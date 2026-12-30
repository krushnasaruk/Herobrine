"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { ArrowUp, TriangleAlert } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { BarList } from "@/components/charts";
import { Facts, Field, KpiRow, KpiSkeleton, ListSkeleton, Notice, Panel, SectionTitle } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, formatDateTime, humanize, plural, shortCategory, STAFF_STATUS } from "@/lib/format";

interface Counts {
  total: number;
  open: number;
  late: number;
  escalated: number;
  reopened?: number;
}

interface DistrictCase {
  complaint_id: string;
  category_label: string;
  status: string;
  area: string;
  department_name: string;
  owner_id: string | null;
  level: number;
  due_at: string | null;
  late: boolean;
  sensitive: boolean;
  dispute_count?: number;
  pending_supervisor_review?: boolean;
}

interface Overview {
  scope: string;
  generated_at: string;
  totals: Counts;
  levels: Array<{ level: number; cases: number }>;
  areas: Array<Counts & { name: string }>;
  departments: Array<Counts & { name: string }>;
  attention: DistrictCase[];
  chain: Array<{ title: string; role: string; offices: number; people: number }>;
  pending_supervisor_reviews?: number;
  pending_sensitive_reviews?: number;
  repeatedly_reopened_count?: number;
  recurring_areas?: Array<Counts & { name: string }>;
  reopened_cases?: DistrictCase[];
}

interface CaseDetail extends DistrictCase {
  description: string;
  created_at: string;
  urgency: string;
  steps: Array<{
    level: number;
    trigger_reason: string;
    previous_owner: string | null;
    owner_id: string | null;
    due_at: string | null;
    created_at: string;
  }>;
  instructions: Array<{ author_actor_id: string; body: string; created_at: string }>;
}

const LEVELS = ["With the officer", "With a supervisor", "With a senior officer", "Needs a person to step in"];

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
  const [error, setError] = useState<string | null>(null);
  const [openCase, setOpenCase] = useState<CaseDetail | null>(null);
  const [caseError, setCaseError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [instruction, setInstruction] = useState("");
  const [sent, setSent] = useState(false);
  const caseRef = useRef<HTMLDivElement>(null);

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
  }, [token, logout]);

  useEffect(() => {
    void load();
  }, [load, eventSeq]);

  const showCase = async (complaintId: string) => {
    if (!token) return;
    setBusy(true);
    setCaseError(null);
    setSent(false);
    setInstruction("");
    try {
      setOpenCase(
        await apiFetch<CaseDetail>(`/district/complaints/${complaintId}`, { token, onUnauthorized: logout }),
      );
      requestAnimationFrame(() => caseRef.current?.scrollIntoView({ block: "start", behavior: "smooth" }));
    } catch (err) {
      setCaseError(err instanceof ApiError ? err.message : "We could not open this case. Please try again.");
    } finally {
      setBusy(false);
    }
  };

  const sendInstruction = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !openCase) return;
    setBusy(true);
    setCaseError(null);
    try {
      setOpenCase(
        await apiFetch<CaseDetail>(`/district/complaints/${openCase.complaint_id}/instructions`, {
          method: "POST",
          token,
          onUnauthorized: logout,
          body: { text: instruction },
        }),
      );
      setInstruction("");
      setSent(true);
    } catch (err) {
      setCaseError(err instanceof ApiError ? err.message : "The instruction was not sent. Please try again.");
    } finally {
      setBusy(false);
    }
  };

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
                label: "Needs a person",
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
              A late or disputed case moves up one step. The collector sees everything and gives
              instructions, but does not change cases directly.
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
            <section>
              <SectionTitle>Repeatedly reopened or escalated reviews</SectionTitle>
              <ul className="mt-3 divide-y divide-brand-100 border-y border-brand-100">
                {view.reopened_cases.map((item) => (
                  <li key={item.complaint_id} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 py-3.5">
                    <div className="min-w-0">
                      <p className="font-semibold">
                        {shortCategory(item.category_label)}
                        {item.dispute_count ? ` (${plural(item.dispute_count, "dispute")})` : ""}
                      </p>
                      <p className="text-[13px] leading-5 text-iron">
                        {item.complaint_id}, {item.area}, {item.department_name}.
                        {item.pending_supervisor_review ? " Waiting for supervisor check." : ""}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void showCase(item.complaint_id)}
                      className="btn btn-ghost"
                    >
                      Open
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section>
            <SectionTitle>Cases that need attention</SectionTitle>
            {view.attention.length === 0 ? (
              <p className="mt-3 text-[15px] text-iron">Nothing is late or escalated.</p>
            ) : (
              <ul className="mt-3 divide-y divide-brand-100 border-y border-brand-100">
                {view.attention.map((item) => (
                  <li key={item.complaint_id} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 py-3.5">
                    <div className="min-w-0">
                      <p className="font-semibold">{shortCategory(item.category_label)}</p>
                      <p className="text-[13px] leading-5 text-iron">
                        {item.complaint_id}, {item.area}, {item.department_name}. {LEVELS[item.level]}.
                      </p>
                    </div>
                    <div className="flex items-center gap-4">
                      {item.late && (
                        <span className="inline-flex items-center gap-1.5 text-[14px] font-medium text-danger">
                          <TriangleAlert aria-hidden className="size-4" />
                          Late
                        </span>
                      )}
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void showCase(item.complaint_id)}
                        className="btn btn-ghost"
                      >
                        Open
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <div ref={caseRef} className="scroll-mt-24 space-y-4">
            {caseError && <Notice tone="error">{caseError}</Notice>}
            {openCase && (
              <Panel
                title={openCase.complaint_id}
                note={`${openCase.category_label}. Reported ${formatDate(openCase.created_at)}`}
                action={
                  <button type="button" onClick={() => setOpenCase(null)} className="text-link min-h-9 cursor-pointer">
                    Close
                  </button>
                }
              >
                <p className="max-w-[75ch] text-[15px] leading-6">{openCase.description}</p>
                <div className="mt-5">
                  <Facts
                    items={[
                      ["Status", STAFF_STATUS[openCase.status] ?? humanize(openCase.status)],
                      ["Area", openCase.area],
                      ["Department", openCase.department_name],
                      ["Responsible", openCase.owner_id ?? "Nobody yet"],
                      ["Deadline", openCase.due_at ? formatDateTime(openCase.due_at) : "Not set"],
                    ]}
                  />
                </div>

                <h3 className="mt-6 text-[15px] font-semibold">Steps up</h3>
                {openCase.steps.length === 0 ? (
                  <p className="mt-1 text-[14px] text-iron">It has not moved up.</p>
                ) : (
                  <ol className="mt-2 space-y-2 text-[14px] leading-5">
                    {openCase.steps.map((step) => (
                      <li key={`${step.level}-${step.created_at}`}>
                        <span className="font-medium">{LEVELS[step.level]}</span>, {formatDateTime(step.created_at)}.{" "}
                        <span className="text-iron">
                          {humanize(step.trigger_reason)}. From {step.previous_owner ?? "nobody"} to{" "}
                          {step.owner_id ?? "the open queue"}.
                        </span>
                      </li>
                    ))}
                  </ol>
                )}

                {openCase.instructions.length > 0 && (
                  <>
                    <h3 className="mt-6 text-[15px] font-semibold">Instructions given</h3>
                    <ul className="mt-2 space-y-2 text-[14px] leading-5">
                      {openCase.instructions.map((note) => (
                        <li key={note.created_at}>
                          {note.body}{" "}
                          <span className="text-iron">
                            {note.author_actor_id}, {formatDateTime(note.created_at)}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </>
                )}

                <form onSubmit={sendInstruction} className="mt-6 max-w-[640px] space-y-3">
                  <Field
                    id="instruction"
                    label="Give an instruction"
                    hint={`Goes to ${openCase.owner_id ?? "the supervisors"} as an alert. The citizen does not see it.`}
                  >
                    <textarea
                      id="instruction"
                      rows={3}
                      required
                      minLength={10}
                      maxLength={1000}
                      value={instruction}
                      onChange={(e) => {
                        setInstruction(e.target.value);
                        setSent(false);
                      }}
                      className="input"
                    />
                  </Field>
                  <button type="submit" disabled={busy} className="btn btn-primary">
                    {busy ? "Please wait" : "Send instruction"}
                  </button>
                  {sent && <Notice tone="success">The instruction is on the case and the alert was sent.</Notice>}
                </form>
              </Panel>
            )}
          </div>
        </>
      )}
    </AppShell>
  );
}
