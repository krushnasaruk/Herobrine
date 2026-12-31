"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Notice, SectionTitle } from "@/components/ui";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const FILES = [
  ["departments_csv", "Department directory", "department_directory.csv"],
  ["categories_csv", "Grievance category master", "grievance_category_master.csv"],
  ["local_rules_csv", "Local rules", "local_rules.csv"],
  ["fields_csv", "Intake fields", "fields.csv"],
] as const;

type Bundle = {
  version: string;
  digest: string | null;
  department_count: number;
  category_count: number;
  local_rule_count: number;
  field_count: number;
  active: boolean;
  reconciled_cases: number;
};

export function RuntimePolicyAdmin({ onActivated }: { onActivated: () => Promise<void> }) {
  const { session, logout, events } = useAuth();
  const [active, setActive] = useState<Bundle | null>(null);
  const [preview, setPreview] = useState<Bundle | null>(null);
  const [version, setVersion] = useState("V2");
  const [sources, setSources] = useState<Partial<Record<(typeof FILES)[number][0], File>>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [lastLiveEvent, setLastLiveEvent] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!session?.accessToken) return;
    const result = await apiFetch<Bundle>("/policy/bundles/active", {
      token: session.accessToken, onUnauthorized: logout,
    });
    setActive(result);
  }, [session?.accessToken, logout]);

  useEffect(() => {
    void refresh().catch(() => setError("Could not read the current policy version."));
  }, [refresh]);

  useEffect(() => {
    const latest = events.find((ev) => ev.event_type === "policy.bundle_activated");
    if (!latest) return;
    const eventKey = `${latest.event_id || latest.timestamp}:${String(latest.payload?.version ?? "")}`;
    if (eventKey && eventKey === lastLiveEvent) return;
    setLastLiveEvent(eventKey);
    void refresh().then(() => onActivated()).catch(() => {
      setError("Policy updated remotely; refresh the page to view the latest rules.");
    });
  }, [events, lastLiveEvent, onActivated, refresh]);

  async function submit(activate: boolean) {
    if (!session?.accessToken || busy) return;
    setError("");
    setBusy(true);
    try {
      const entries = await Promise.all(FILES.map(async ([key, label]) => {
        const file = sources[key];
        if (!file) throw new Error(`Choose the ${label.toLowerCase()} CSV.`);
        return [key, await file.text()] as const;
      }));
      const res = await apiFetch<Bundle>("/policy/bundles", {
        method: "POST", token: session.accessToken, onUnauthorized: logout,
        body: { version, activate, ...Object.fromEntries(entries) },
      });
      setPreview(res);
      if (activate) {
        await refresh();
        await onActivated();
      }
    } catch (err) {
      setPreview(null);
      const why = err instanceof ApiError || err instanceof Error ? err.message : "Could not apply the bundle.";
      setError(`${why} Nothing was changed. ${active?.version ?? "The old version"} stays in force.`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel space-y-4 text-[15px]">
      <SectionTitle>Change the rules while the system runs</SectionTitle>
      <p className="text-iron">
        In force now: <span className="font-semibold text-ink">{active?.version ?? "…"}</span>.{" "}
        <Link href="/rules" target="_blank" className="text-link">
          Watch the public page change
        </Link>
      </p>
      {error && <Notice tone="error">{error}</Notice>}
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); void submit(false); }}>
        <label className="block text-[14px] font-medium">
          Version
          <select className="input mt-1.5 block max-w-[200px]" value={version} onChange={(event) => {
            setVersion(event.target.value);
            setPreview(null);
          }}>
            {["V2", "V3", "V4"].map((item) => <option key={item}>{item}</option>)}
          </select>
        </label>
        <label className="block text-[14px] font-medium">
          All files of one version
          <span className="mt-0.5 block font-normal text-iron">
            Select everything in the folder at once. Each file is recognised by its name.
          </span>
          <input
            type="file" multiple className="input mt-1.5" accept=".csv,text/csv" disabled={busy}
            onChange={(event) => {
              const chosen = Array.from(event.currentTarget.files ?? []);
              const known = FILES.flatMap(([key, , name]) => {
                const file = chosen.find((item) => item.name === name);
                return file ? [[key, file] as const] : [];
              });
              setSources((previous) => ({ ...previous, ...Object.fromEntries(known) }));
              setPreview(null);
              setError(known.length > 0 ? "" : "None of these files has a known name. Choose them one by one below.");
            }}
          />
        </label>
        <div className="grid gap-4 sm:grid-cols-2">
          {FILES.map(([key, label]) => (
            <label className="block text-[14px] font-medium" key={key}>
              {label}
              <span className="ml-2 font-normal text-ok">{sources[key] && `${sources[key].name} chosen`}</span>
              <input
                type="file" className="input mt-1.5" accept=".csv,text/csv" required={!sources[key]}
                disabled={busy}
                onChange={(event) => {
                  const file = event.currentTarget.files?.[0];
                  if (file) setSources((previous) => ({ ...previous, [key]: file }));
                  setPreview(null);
                }}
              />
            </label>
          ))}
        </div>
        <div className="flex gap-3">
          <button type="submit" className="btn btn-ghost" disabled={busy}>Check the files</button>
          <button type="button" className="btn btn-primary" disabled={busy || !preview || preview.active}
            onClick={() => void submit(true)}>Put in force</button>
        </div>
      </form>
      {busy && <p role="status">Checking every row</p>}
      {preview && (
        <Notice tone="success">
          {preview.version} {preview.active ? "is in force" : "has no errors"}: {preview.department_count} departments,
          {" "}{preview.category_count} categories, {preview.local_rule_count} local rules, {preview.field_count}
          {" "}fields. {preview.active && `${preview.reconciled_cases} open cases follow the new rules and kept their number.`}
        </Notice>
      )}
    </section>
  );
}
