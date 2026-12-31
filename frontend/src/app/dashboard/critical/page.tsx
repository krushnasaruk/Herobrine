"use client";

import React, { useState } from "react";
import { AppShell } from "@/components/AppShell";
import { CaseList, CasePanel, useCaseDesk } from "@/components/CaseDesk";
import { KpiSkeleton, ListSkeleton, Notice, PillGroup } from "@/components/ui";
import { CASE_LIMIT, criticalCases, MATTERS, mattersOf, matterTags, type Matter } from "@/lib/collector";
import { useStaffData, type DistrictView, type TeamCases } from "@/lib/staffData";

const EXPLAIN: Record<Matter | "all", string> = {
  all: "The most serious first. A case is listed once, even when several reasons apply.",
  help: "Every level missed its deadline and nobody is responsible. An authority head has to take these.",
  sensitive: "Open a case to record whether you agree with how it is handled.",
  reopened: "Citizens said twice or more that the problem was not fixed.",
  late: "Open past the deadline.",
  raised: "A missed deadline or a dispute moved these to a higher level.",
};
const MATTER_LABEL = Object.fromEntries(MATTERS) as Record<Matter, string>;

export default function CriticalPage() {
  const district = useStaffData<DistrictView>(
    "/district/overview",
    "We could not load the late cases. Please try again.",
  );
  const team = useStaffData<TeamCases>("/staff/team", "We could not load the sensitive cases. Please try again.");
  const [matter, setMatter] = useState<Matter | "all">("all");

  const reload = () => {
    void district.load();
    void team.load();
  };
  const desk = useCaseDesk(reload);

  const lists = [
    district.data?.attention ?? [],
    district.data?.reopened_cases ?? [],
    team.data?.help_queue ?? [],
    team.data?.sensitive ?? [],
  ];
  const cases = criticalCases(...lists);
  const shown = matter === "all" ? cases : cases.filter((item) => mattersOf(item).includes(matter));
  const options: Array<readonly [Matter | "all", string]> = [
    ["all", `All ${cases.length}`],
    ...MATTERS.map(
      ([key, label]) => [key, `${label} ${cases.filter((item) => mattersOf(item).includes(key)).length}`] as const,
    ),
  ];
  const error = district.error ?? team.error;
  const loaded = district.data && team.data;

  return (
    <AppShell
      allowedRoles={["collector"]}
      title="Critical matters"
      subtitle="Cases that the levels below have not solved. You give instructions and sign off sensitive cases. You do not change cases yourself."
    >
      {error && (
        <Notice tone="error" onRetry={reload}>
          {error}
        </Notice>
      )}
      {!loaded ? (
        !error && (
          <>
            <KpiSkeleton count={1} />
            <ListSkeleton rows={6} label="Loading critical matters" />
          </>
        )
      ) : (
        <>
          <div className="flex">
            <PillGroup label="Reason" options={options} value={matter} onChange={setMatter} />
          </div>
          {lists.some((list) => list.length >= CASE_LIMIT) && (
            <p className="max-w-[75ch] text-[14px] leading-6 text-iron">
              There are more cases than this page can show. It lists the {CASE_LIMIT} most urgent of each kind, so the
              numbers above are not the full count.
            </p>
          )}
          <CasePanel desk={desk} people={[]} />
          <CaseList
            title={matter === "all" ? "All critical matters" : MATTER_LABEL[matter]}
            note={EXPLAIN[matter]}
            empty={matter === "all" ? "Nothing is critical now." : "No case for this reason."}
            items={shown}
            desk={desk}
            tags={matterTags}
          />
        </>
      )}
    </AppShell>
  );
}
