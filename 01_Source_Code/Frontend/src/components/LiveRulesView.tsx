"use client";

import { useState } from "react";
import { ArrowRight, Camera, Radio, UserCheck } from "lucide-react";
import { Disclosure, Field, ListSkeleton, Notice, SectionTitle } from "@/components/ui";
import { formatDateTime, humanize, plural } from "@/lib/format";
import { useLiveRules, type LiveRules } from "@/lib/useLiveRules";

/** The version in force, with a sign that the page follows it. */
export function LiveVersion({ rules, failed, changedFrom }: ReturnType<typeof useLiveRules>) {
  return (
    <section aria-label="Rules in force" className="rounded-panel bg-ink p-6 text-white md:p-8">
      <p className="flex items-center gap-2 text-[14px] font-medium">
        <Radio aria-hidden className={`size-4 ${failed ? "" : "motion-safe:animate-pulse"}`} />
        {failed ? "No connection. These may be old rules." : "Live. This page follows every change by itself."}
      </p>
      <div className="mt-4 flex flex-wrap items-end gap-x-12 gap-y-4">
        <p className="text-[64px] leading-none font-semibold tracking-[-0.05em]">{rules?.version ?? "…"}</p>
        {rules && (
          <p className="pb-1 text-[15px] leading-6">
            {rules.effective_at ? `In force since ${formatDateTime(rules.effective_at)}` : "The first rules of the prototype"}
            <br />
            {rules.categories.length > 0 &&
              `${plural(rules.categories.length, "type")} of problem, ${plural(rules.department_count, "department")}`}
          </p>
        )}
      </div>
      <div aria-live="polite">
        {changedFrom && rules && (
          <p className="mt-5 rounded-control bg-white px-4 py-3 text-[15px] font-semibold text-ink">
            The rules just changed from {changedFrom} to {rules.version}. Open complaints follow them already.
          </p>
        )}
      </div>
    </section>
  );
}

export function RuleChanges({ rules }: { rules: LiveRules }) {
  const [all, setAll] = useState(false);
  if (!rules.previous_version) {
    return <p className="text-[15px] text-iron">There is no earlier version to compare with.</p>;
  }
  if (rules.changes.length === 0) {
    return <p className="text-[15px] text-iron">Nothing differs from {rules.previous_version}.</p>;
  }
  const shown = all ? rules.changes : rules.changes.slice(0, 8);
  return (
    <>
      <ul className="divide-y divide-brand-100 border-y border-brand-100">
        {shown.map((change) => (
          <li
            key={`${change.category_code}-${change.field}`}
            className="grid gap-x-8 gap-y-1 py-3.5 text-[15px] leading-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]"
          >
            <p>
              <span className="font-semibold">{change.name}</span>
              <span className="block text-[14px] text-iron">{humanize(change.field)}</span>
            </p>
            <p className="flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1">
              {change.before && (
                <>
                  <del className="min-w-0 text-iron">{change.before}</del>
                  <ArrowRight aria-label="now" className="size-4 shrink-0 text-iron" />
                </>
              )}
              <ins className="min-w-0 rounded-control bg-brand-pale px-2 py-0.5 font-medium no-underline">{change.after}</ins>
            </p>
          </li>
        ))}
      </ul>
      {rules.changes.length > shown.length && (
        <button type="button" onClick={() => setAll(true)} className="btn btn-ghost mt-4">
          Show all {rules.changes.length} changes
        </button>
      )}
    </>
  );
}

export function LiveRulesView() {
  const live = useLiveRules();
  const { rules, failed } = live;
  const [search, setSearch] = useState("");
  const wanted = search.trim().toLowerCase();
  const found = (rules?.categories ?? []).filter((c) =>
    `${c.name} ${c.department_name}`.toLowerCase().includes(wanted),
  );

  return (
    <div className="space-y-12">
      <LiveVersion {...live} />
      {!rules ? (
        failed ? (
          <Notice tone="error">We could not load the rules. The page tries again by itself.</Notice>
        ) : (
          <ListSkeleton rows={6} label="Loading the rules" />
        )
      ) : (
        <>
          <section className="space-y-4">
            <SectionTitle>
              {rules.previous_version ? `What changed since ${rules.previous_version}` : "What changed"}
            </SectionTitle>
            <RuleChanges rules={rules} />
          </section>

          {rules.versions.length > 0 && (
            <section className="space-y-4">
              <SectionTitle>Versions</SectionTitle>
              <ol className="flex flex-wrap gap-3">
                {[...rules.versions].reverse().map((v) => (
                  <li
                    key={v.version}
                    className={`rounded-control border px-4 py-3 text-[14px] leading-5 ${
                      v.active ? "border-brand bg-brand-pale" : "border-brand-200"
                    }`}
                  >
                    <span className="block text-[17px] leading-6 font-semibold">{v.version}</span>
                    {v.active ? "In force" : "Kept for the record"}
                    <span className="block text-iron">{formatDateTime(v.effective_at)}</span>
                  </li>
                ))}
              </ol>
            </section>
          )}

          {rules.categories.length > 0 && (
            <section className="space-y-4">
              <SectionTitle>Rules for each type of problem</SectionTitle>
              <Field id="rule-search" label="Search" className="max-w-md">
                <input
                  id="rule-search"
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Type of problem or department"
                  className="input"
                />
              </Field>
              {found.length === 0 && <p className="text-[15px] text-iron">No rule matches this search.</p>}
              <div className="divide-y divide-brand-100 border-y border-brand-100">
                {found.map((c) => (
                  <Disclosure key={c.category_code} title={`${c.name}: ${c.department_name}, ${plural(c.sla_days, "day")}`}>
                    <ul className="space-y-1.5 text-[15px] leading-6">
                      <li>
                        Deadline: {plural(c.sla_days, "day")} after the complaint was sent. If it is missed, a supervisor
                        gets {c.escalation_hours[0]} hours more, then a senior officer {c.escalation_hours[1]} hours.
                      </li>
                      <li>
                        Questions: {c.questions.length > 0 ? c.questions.join("; ") : "none"}
                      </li>
                      <li className="flex items-start gap-2">
                        <Camera aria-hidden className="mt-1 size-4 shrink-0 text-brand" />
                        {[
                          c.needs_photo && "The officer must send a photo with its place and time.",
                          c.needs_note && "The officer must send a signed note.",
                          !c.needs_photo && !c.needs_note && "No photo is asked for.",
                        ]
                          .filter(Boolean)
                          .join(" ")}
                      </li>
                      {c.protected && (
                        <li className="flex items-start gap-2 font-medium">
                          <UserCheck aria-hidden className="mt-1 size-4 shrink-0 text-brand" />
                          Confidential. Only a person decides, and the name stays hidden.
                        </li>
                      )}
                      {c.local_rules.map((r) => (
                        <li key={r.taluka}>
                          In {r.taluka}: {r.department_name}, {plural(r.sla_days, "day")}
                        </li>
                      ))}
                    </ul>
                  </Disclosure>
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
