"use client";

import React from "react";
import Link from "next/link";
import { ArrowUp } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { CaseList, CasePanel, useCaseDesk } from "@/components/CaseDesk";
import { BarList } from "@/components/charts";
import { CountTable } from "@/components/CountTable";
import { KpiRow, KpiSkeleton, ListSkeleton, Notice, Panel, SectionTitle } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { criticalCases, matterTags } from "@/lib/collector";
import { plural } from "@/lib/format";
import { LEVELS } from "@/lib/roles";
import { useStaffData, type DistrictView, type TeamCases } from "@/lib/staffData";

export default function DistrictPage() {
  const { session } = useAuth();
  // The collector has own pages for the case lists and the talukas, so this page only sums them up.
  const collector = session?.role === "collector";
  const {
    data: view,
    error,
    load: loadView,
  } = useStaffData<DistrictView>("/district/overview", "We could not load the district. Please try again.");
  // Only the officer list of the assign form needs the team, so its error is not shown.
  const { data: team, load: loadTeam } = useStaffData<TeamCases>("/staff/team", "The team could not be loaded.");
  const load = () => {
    void loadView();
    void loadTeam();
  };

  const desk = useCaseDesk(load);
  const critical = collector ? { href: "/dashboard/critical", label: "See the cases" } : undefined;

  return (
    <AppShell
      allowedRoles={["authority_head", "collector"]}
      title={collector ? "District overview" : "District"}
      subtitle={
        view
          ? `${view.scope}. Which areas and departments are late, and which cases have moved up.`
          : "Which areas and departments are late, and which cases have moved up."
      }
    >
      {error && (
        <Notice tone="error" onRetry={load}>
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
              {
                label: "Late",
                value: view.totals.late,
                note: "Open past the deadline",
                alarm: view.totals.late > 0,
                link: critical,
              },
              { label: "Escalated", value: view.totals.escalated, note: "Open and moved to a higher level", link: critical },
              {
                label: "Human help queue",
                value: view.levels[3]?.cases ?? 0,
                note: "Every level was tried. Someone has to step in.",
                alarm: (view.levels[3]?.cases ?? 0) > 0,
                link: critical,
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

          {collector && (
            <div className="space-y-5">
              <CaseList
                title="Most urgent"
                empty="Nothing is critical now."
                items={criticalCases(view.attention, view.reopened_cases ?? [], team?.sensitive ?? []).slice(0, 5)}
                desk={desk}
                tags={matterTags}
              />
              <Link href="/dashboard/critical" className="btn btn-primary">
                All critical matters
              </Link>
              <CasePanel desk={desk} people={[]} />
            </div>
          )}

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
            <Panel
              title={collector ? "Areas with the most late cases" : "Talukas and towns"}
              note="From the chosen area, or the place the citizen wrote"
              action={
                collector && (
                  <Link href="/dashboard/talukas" className="text-link">
                    All talukas and map
                  </Link>
                )
              }
            >
              <CountTable rows={collector ? view.areas.slice(0, 5) : view.areas} label="Talukas and towns" />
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

          {!collector && (
            <>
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
              <CasePanel desk={desk} people={team?.people ?? []} />
            </>
          )}
        </>
      )}
    </AppShell>
  );
}
