"use client";

import { useState } from "react";
import { Notice, SectionTitle } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import type { EffectivePolicy, PolicyAnswer, RuntimePolicyField } from "@/lib/types";

export function PolicyQuestionInputs({ fields, values, onChange }: {
  fields: RuntimePolicyField[];
  values: Record<string, PolicyAnswer>;
  onChange: (key: string, value: PolicyAnswer) => void;
}) {
  return (
    <div className="space-y-3">
      {fields.map((field) => {
        const value = values[field.field_id];
        return (
          <label key={field.field_id} className="block font-medium">
            {field.prompt}
            {field.kind === "boolean" || field.kind === "enum" ? (
              <select className="input" value={value == null ? "" : String(value)}
                onChange={(event) => {
                  const next = event.target.value;
                  onChange(field.field_id, next === "" ? null
                    : field.kind === "boolean" ? next === "true" : next);
                }}>
                <option value="">Choose an answer</option>
                {field.kind === "boolean" ? (
                  <><option value="true">Yes</option><option value="false">No</option></>
                ) : field.choices.map((choice) => <option key={choice}>{choice}</option>)}
              </select>
            ) : (
              <input className="input" type={field.kind === "integer" ? "number" : "text"}
                value={value == null ? "" : String(value)}
                min={field.minimum ?? undefined} max={field.maximum ?? undefined}
                onChange={(event) => {
                  const next = event.target.value;
                  onChange(field.field_id, next === "" ? null
                    : field.kind === "integer" ? Number(next) : next);
                }} />
            )}
          </label>
        );
      })}
    </div>
  );
}

export function PendingPolicyQuestions({ effective, complaintId, token, onSave }: {
  effective: EffectivePolicy;
  complaintId: string;
  token: string;
  onSave: () => Promise<void>;
}) {
  const [values, setValues] = useState<Record<string, PolicyAnswer>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const fields = effective.fields.filter((field) =>
    effective.missing.includes(field.field_id) || effective.invalid.includes(field.field_id));

  if (!fields.length) return null;
  return (
    <section className="space-y-3">
      <SectionTitle>Information needed under {effective.version}</SectionTitle>
      <p>Your report is already recorded. Add the details you have.</p>
      {error && <Notice tone="error">{error}</Notice>}
      <form className="space-y-3" onSubmit={async (event) => {
        event.preventDefault();
        setError("");
        setBusy(true);
        try {
          const answers = Object.fromEntries(fields.map(({ field_id }) =>
            [field_id, values[field_id]]).filter(([, value]) => value != null));
          await apiFetch(`/citizen/complaints/${complaintId}/policy-answers`, {
            method: "PATCH", token, body: { answers },
          });
          setValues({});
          await onSave();
        } catch (err) {
          setError(err instanceof ApiError ? err.message : "Could not save answers.");
        } finally {
          setBusy(false);
        }
      }}>
        <PolicyQuestionInputs fields={fields} values={values}
          onChange={(key, value) => setValues((previous) => ({ ...previous, [key]: value }))} />
        <button type="submit" className="btn btn-primary" disabled={busy}>Save answers</button>
      </form>
    </section>
  );
}
