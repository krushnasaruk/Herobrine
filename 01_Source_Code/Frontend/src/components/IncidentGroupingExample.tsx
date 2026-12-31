"use client";

import React, { useState } from "react";
import { Facts, SectionTitle } from "@/components/ui";
import {
  FIRST_REPORT,
  LATER_REPORTS,
  MATCH_PARTS,
  RESULT_NAMES,
  matchScore,
  percent,
} from "@/lib/grouping-example";

/** Made-up complaints that show how the duplicate check decides. Nothing here is stored. */
export function IncidentGroupingExample() {
  const [selectedId, setSelectedId] = useState(LATER_REPORTS[0].id);
  const report = LATER_REPORTS.find((item) => item.id === selectedId) ?? LATER_REPORTS[0];
  const total = matchScore(report.parts);
  const joined = LATER_REPORTS.filter((item) => item.result === "joined");

  return (
    <div className="space-y-12">
      <p className="max-w-[72ch] rounded-control bg-brand-pale px-5 py-4 text-[15px] leading-6">
        This is an example with made-up complaints. The scores were recorded by running them through
        the same duplicate check that real complaints go through.
      </p>

      <section aria-labelledby="how-title" className="max-w-[72ch]">
        <h2 id="how-title" className="text-[24px] leading-8 font-semibold tracking-[-0.02em]">
          How complaints are grouped
        </h2>
        <ol className="mt-4 list-decimal space-y-2 pl-5 text-[16px] leading-6">
          <li>A new complaint is compared with earlier ones on four things: meaning, place, time and type.</li>
          <li>Each gets a score. Together they make one match score out of 100%.</li>
          <li>
            A match of 80% or more, with the same place and type, within 7 days, and a meaning score of
            at least 84%, joins the incident automatically.
          </li>
          <li>If it is close but not certain, or the complaint is sensitive, an officer decides.</li>
        </ol>
        <p className="mt-4 text-[16px] leading-6 text-iron">
          Nothing is merged or deleted. Every citizen keeps their own complaint, number and updates.
        </p>
      </section>

      <section aria-labelledby="example-incident">
        <SectionTitle>
          <span id="example-incident">Example incident</span>
        </SectionTitle>
        <div className="panel mt-4">
          <h3 className="text-[20px] leading-7 font-semibold">Water supply, Vazirabad Chowk, Nanded</h3>
          <p className="mt-1 text-[15px] text-iron">
            {joined.length + 1} complaints, one repair job for the water department
          </p>
          <ul className="mt-4 divide-y divide-brand-100 border-t border-brand-100">
            <li className="py-3 text-[15px] leading-6">
              <strong>First report.</strong> {FIRST_REPORT.text}
            </li>
            {joined.map((item) => (
              <li key={item.id} className="py-3 text-[15px] leading-6">
                <strong>Joined, {percent(matchScore(item.parts))} match.</strong> {item.text}
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section aria-labelledby="try-title">
        <SectionTitle>
          <span id="try-title">What happens when the next complaint arrives</span>
        </SectionTitle>
        <p className="mt-2 text-[15px] text-iron">
          Choose a complaint to see how it compares with the first report.
        </p>
        <div className="mt-5 grid grid-cols-[minmax(0,1fr)] gap-x-14 gap-y-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
          <ul aria-label="Example complaints" className="divide-y divide-brand-100 self-start border-y border-brand-100">
            {LATER_REPORTS.map((item) => {
              const current = item.id === report.id;
              return (
                <li key={item.id}>
                  <button
                    type="button"
                    aria-pressed={current}
                    onClick={() => setSelectedId(item.id)}
                    className={`w-full cursor-pointer border-l-[3px] px-5 py-4 text-left text-[14px] leading-6 ${
                      current ? "border-brand bg-brand-pale" : "border-transparent hover:bg-surface"
                    }`}
                  >
                    <span className="block text-[16px] font-semibold" lang={item.lang}>
                      {item.text}
                    </span>
                    <span className="block text-iron">
                      {item.place}. {RESULT_NAMES[item.result]}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>

          <div aria-live="polite">
            <h3 className="text-[24px] leading-8 font-semibold tracking-[-0.02em]">
              {RESULT_NAMES[report.result]}
            </h3>
            <p className="mt-2 max-w-[60ch] text-[16px] leading-6">{report.why}</p>
            {report.english && <p className="mt-2 text-[15px] text-iron">In English: {report.english}</p>}
            <dl className="mt-6 space-y-4">
              {MATCH_PARTS.map((part) => (
                <div key={part.key}>
                  <div className="flex items-baseline justify-between gap-4 text-[15px]">
                    <dt>
                      <span className="font-semibold">{part.name}</span>{" "}
                      <span className="text-iron">counts for {percent(part.weight)}</span>
                    </dt>
                    <dd className="font-semibold tabular-nums">{percent(report.parts[part.key])}</dd>
                  </div>
                  <div aria-hidden="true" className="mt-1.5 h-2 overflow-hidden rounded-full bg-brand-100">
                    <div
                      className="h-full rounded-full bg-brand"
                      style={{ width: percent(report.parts[part.key]) }}
                    />
                  </div>
                </div>
              ))}
            </dl>
            <div className="mt-6">
              <Facts
                items={[
                  ["Match score", percent(total)],
                  ["Needed", "80%"],
                  ["Result", RESULT_NAMES[report.result]],
                ]}
              />
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
