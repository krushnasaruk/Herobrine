"use client";

import React, { useState } from "react";
import { AppShell } from "@/components/AppShell";
import { CountTable } from "@/components/CountTable";
import NandedTalukaMap from "@/components/NandedTalukaMap";
import { Facts, ListSkeleton, Notice, Panel, PillGroup } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { percent, shade, splitAreas, TALUKA_GRID } from "@/lib/collector";
import { formatDateTime, plural } from "@/lib/format";
import { useStaffData, type DistrictView } from "@/lib/staffData";

const MEASURES = [
  ["open", "Open"],
  ["late", "Late"],
  ["escalated", "Escalated"],
] as const;
type Measure = (typeof MEASURES)[number][0];

const SHADES = [
  "border-brand-100 bg-surface text-iron",
  "border-brand-100 bg-brand-pale text-ink",
  "border-brand/40 bg-brand/30 text-ink",
  "border-brand bg-brand text-white",
];
const share = (part: number, whole: number) => {
  const value = percent(part, whole);
  return value === null ? "None open" : `${value}%`;
};

export default function TalukasPage() {
  const { session, logout } = useAuth();
  const { data, error, load } = useStaffData<DistrictView>(
    "/district/overview",
    "We could not load the talukas. Please try again.",
  );
  const [measure, setMeasure] = useState<Measure>("late");
  const [chosen, setChosen] = useState<string | null>(null);

  const { talukas, others } = splitAreas(data?.areas ?? []);
  const max = Math.max(0, ...talukas.map((t) => t[measure]));
  const rows = [...talukas].sort((a, b) => b[measure] - a[measure] || b.open - a.open || a.name.localeCompare(b.name));
  const selected = rows.find((t) => t.name === chosen) ?? rows[0];
  const word = MEASURES.find(([key]) => key === measure)?.[1].toLowerCase();

  return (
    <AppShell
      allowedRoles={["collector"]}
      title="Talukas and map"
      subtitle={`Where problems pile up, and how each taluka keeps its deadlines.${
        data ? ` Figures from ${formatDateTime(data.generated_at)}.` : ""
      }`}
    >
      {session?.role === "collector" && (
        <NandedTalukaMap key={session.accessToken} token={session.accessToken} logout={logout} />
      )}

      {error && (
        <Notice tone="error" onRetry={() => void load()}>
          {error}
        </Notice>
      )}
      {!data ? (
        !error && <ListSkeleton rows={8} label="Loading talukas" />
      ) : (
        <>
          <div className="flex">
            <PillGroup label="Show" options={MEASURES} value={measure} onChange={setMeasure} />
          </div>

          <div className="grid grid-cols-[minmax(0,1fr)] gap-6 xl:grid-cols-[3fr_2fr]">
            <Panel
              title={`Taluka breakdown: ${word} complaints`}
              note="Choose a taluka to see its figures."
            >
              <div className="grid grid-cols-4 gap-1.5 md:gap-2.5">
                {TALUKA_GRID.map(({ name, row, column }) => {
                  const taluka = talukas.find((t) => t.name === name);
                  const value = taluka?.[measure] ?? 0;
                  return (
                    <button
                      key={name}
                      type="button"
                      aria-pressed={selected.name === name}
                      aria-label={`${name}, ${value} ${word}`}
                      onClick={() => setChosen(name)}
                      style={{ gridRow: row, gridColumn: column }}
                      className={`flex min-h-16 min-w-0 cursor-pointer flex-col justify-between rounded-control border px-1.5 py-2 text-left md:min-h-20 md:px-3 ${
                        SHADES[shade(value, max)]
                      } ${selected.name === name ? "ring-2 ring-ink ring-offset-2" : ""}`}
                    >
                      <span className="text-[11px] leading-4 font-medium md:text-[14px]">
                        {/* A soft hyphen lets the longest name break on a phone. */}
                        {name.replace("Himayatnagar", "Himayat\u00ADnagar")}
                      </span>
                      <span className="text-[18px] leading-6 font-semibold tabular-nums md:text-[22px]">{value}</span>
                    </button>
                  );
                })}
              </div>
              <ul className="mt-5 flex flex-wrap gap-x-5 gap-y-2 text-[13px] text-iron">
                {["None", "Few", "More", "Most"].map((label, i) => (
                  <li key={label} className="flex items-center gap-2">
                    <span aria-hidden className={`size-4 rounded-[4px] border ${SHADES[i]}`} />
                    {label}
                  </li>
                ))}
              </ul>
            </Panel>

            <Panel
              className="self-start"
              title={`${selected.name} taluka`}
              note={chosen || max === 0 ? "Choose a taluka on the map" : `Highest number of ${word} complaints`}
            >
              <div aria-live="polite">
                <Facts
                  items={[
                    ["Open", selected.open],
                    ["Late", selected.late],
                    ["Late share of open", share(selected.late, selected.open)],
                    ["Escalated", selected.escalated],
                    ["Finished", `${selected.total - selected.open} of ${selected.total}`],
                  ]}
                />
                <p className="mt-5 max-w-[60ch] text-[14px] leading-6 text-iron">
                  {selected.open === 0
                    ? "No complaint is open here."
                    : selected.open < 5
                      ? `Only ${plural(selected.open, "complaint is", "complaints are")} open here, so do not compare the share with larger talukas.`
                      : "Late means open past the deadline. Escalated means a higher level is responsible now."}
                </p>
              </div>
            </Panel>
          </div>

          <Panel title="Taluka performance" note={`Most ${word} first`}>
            <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Taluka performance">
              <table className="data-table min-w-[640px]">
                <thead>
                  <tr>
                    <th scope="col">Taluka</th>
                    <th scope="col">Open</th>
                    <th scope="col">Late</th>
                    <th scope="col">Late share of open</th>
                    <th scope="col">Escalated</th>
                    <th scope="col">Finished</th>
                    <th scope="col">All</th>
                  </tr>
                </thead>
                <tbody className="tabular-nums">
                  {rows.map((row) => (
                    <tr key={row.name} className={row.name === selected.name ? "bg-brand-pale" : ""}>
                      <th scope="row">{row.name}</th>
                      <td>{row.open}</td>
                      <td className={row.late ? "font-semibold text-danger" : ""}>{row.late}</td>
                      <td>{share(row.late, row.open)}</td>
                      <td>{row.escalated}</td>
                      <td>{row.total - row.open}</td>
                      <td>{row.total}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          {others.length > 0 && (
            <Panel title="Towns and unnamed places" note="Not on the map: towns have their own office, and some complaints name no known place">
              <CountTable rows={others} label="Towns and unnamed places" />
            </Panel>
          )}
        </>
      )}
    </AppShell>
  );
}
