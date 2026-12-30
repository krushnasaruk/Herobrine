"use client";

import { useCallback, useEffect, useState } from "react";
import { Notice, SectionTitle } from "@/components/ui";
import { apiFetch, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const FILES = [
  ["departments_csv", "Department directory"],
  ["categories_csv", "Grievance category master"],
  ["local_rules_csv", "Local rules"],
  ["fields_csv", "Intake fields"],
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
      setError(err instanceof ApiError || err instanceof Error ? err.message : "Could not apply the bundle.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel space-y-4 text-[15px]">
      <SectionTitle>Runtime policy updates</SectionTitle>
      <p className="text-iron">
        Active version <span className="font-semibold text-ink">{active?.version ?? "…"}</span>
      </p>
      {error && <Notice tone="error">{error}</Notice>}
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); void submit(false); }}>
        <label className="block text-[14px] font-medium">
          Bundle version
          <select className="input mt-1.5 block max-w-[200px]" value={version} onChange={(event) => {
            setVersion(event.target.value);
            setPreview(null);
          }}>
            {["V2", "V3", "V4"].map((item) => <option key={item}>{item}</option>)}
          </select>
        </label>
        <div className="grid gap-4 sm:grid-cols-2">
          {FILES.map(([key, label]) => (
            <label className="block text-[14px] font-medium" key={key}>
              {label}
              <input
                type="file" className="input mt-1.5" accept=".csv,text/csv" required
                disabled={busy}
                onChange={(event) => {
                  const file = event.currentTarget.files?.[0];
                  setSources((previous) => ({ ...previous, [key]: file }));
                  setPreview(null);
                }}
              />
            </label>
          ))}
        </div>
        <div className="flex gap-3">
          <button type="submit" className="btn btn-ghost" disabled={busy}>Validate bundle</button>
          <button type="button" className="btn btn-primary" disabled={busy || !preview || preview.active}
            onClick={() => void submit(true)}>Activate validated bundle</button>
        </div>
      </form>
      {busy && <p role="status">Processing the policy bundle…</p>}
      {preview && (
        <Notice tone="success">
          {preview.version} {preview.active ? "active" : "validated"} · {preview.department_count} departments,
          {" "}{preview.category_count} categories, {preview.local_rule_count} local rules, {preview.field_count}
          {" "}fields. {preview.active && `${preview.reconciled_cases} open cases updated by this request.`}
        </Notice>
      )}
    </section>
  );
}
