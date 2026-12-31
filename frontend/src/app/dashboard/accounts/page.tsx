"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { MasterSelect } from "@/components/MasterSelect";
import { Facts, Field, ListSkeleton, Notice, Panel } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useMasterLists } from "@/lib/masterLists";
import {
  placesFor,
  worksForChoices,
  type StaffAccount,
  type StaffAccounts,
  type StaffLevel,
  type WorksFor,
} from "@/lib/staffAccounts";

const LEVEL: Record<StaffLevel, string> = {
  collector: "Collector",
  authority_head: "Authority head",
  local_supervisor: "Local supervisor",
  local_officer: "Local officer",
};
const AREA_LABEL: Record<Exclude<StaffLevel, "local_officer">, string> = {
  collector: "District",
  authority_head: "Rural district or municipal body",
  local_supervisor: "Taluka or municipal zone",
};
const NEW = "new";
const EMPTY = { name: "", taluka: "", town: "", place: "", newName: "", newMarathi: "", department: "", username: "", password: "" };

function message(err: unknown): string {
  return err instanceof ApiError ? err.message : "This did not work. Please try again.";
}

function TemporaryPassword({ id, value, onChange }: { id: string; value: string; onChange: (value: string) => void }) {
  return (
    <Field
      id={id}
      label="Temporary password"
      hint="At least 8 characters. Give it to the person yourself. They must choose their own when they sign in."
    >
      <input
        id={id}
        type="text"
        required
        minLength={8}
        maxLength={128}
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="input"
      />
    </Field>
  );
}

/** Two steps: who the person is and where they work, then their sign-in. */
function AddPerson({
  data,
  token,
  onUnauthorized,
  onAdded,
}: {
  data: StaffAccounts;
  token: string;
  onUnauthorized: () => void;
  onAdded: (data: StaffAccounts, note: string) => void;
}) {
  const { departments } = useMasterLists();
  const [role, setRole] = useState<StaffLevel>(data.roles[0]);
  const kinds = worksForChoices(data);
  const [worksFor, setWorksFor] = useState<WorksFor>(kinds[0] ?? "gram_panchayat");
  const [form, setForm] = useState(EMPTY);
  const [step, setStep] = useState<1 | 2>(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (change: Partial<typeof EMPTY>) => setForm((now) => ({ ...now, ...change }));

  const officer = role === "local_officer";
  const rural = officer && worksFor === "gram_panchayat";
  const talukas = data.parents.filter((parent) => parent.adds === "gram_panchayat");
  const district = data.parents.find((parent) => parent.adds === "urban_local_body");
  const taluka = talukas.length === 1 ? talukas[0].unit_id : form.taluka;
  // Only someone who looks after whole towns chooses the town first.
  const towns = officer ? data.areas.filter((a) => a.unit_type === "urban_local_body" && a.roles.includes(role)) : [];
  const picksTown = officer && !rural && (towns.length > 0 || district !== undefined);
  const newTown = picksTown ? form.town === NEW : role === "authority_head" && form.place === NEW;
  const newPanchayat = rural && form.place === NEW;

  const inside = rural ? taluka : picksTown ? form.town : null;
  const places = placesFor(data.areas, role, officer ? worksFor : null, inside);
  const options: Array<[string, string]> = places.map((area) => [area.unit_id, area.name]);
  if (picksTown && !newTown) options.unshift([form.town, "Whole town"]);
  if (rural || (role === "authority_head" && district)) options.push([NEW, "Not in this list"]);
  const showPlace = rural ? taluka !== "" : picksTown ? form.town !== "" && !newTown : true;

  const placeName =
    newTown || newPanchayat
      ? form.newName
      : picksTown && form.place === form.town
        ? towns.find((town) => town.unit_id === form.town)?.name
        : places.find((area) => area.unit_id === form.place)?.name;
  const departmentName = departments.find((d) => d.department_code === form.department)?.department_name;

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (step === 1) {
      setStep(2);
      return;
    }
    setBusy(true);
    setError(null);
    const added = newTown || newPanchayat;
    try {
      const next = await apiFetch<StaffAccounts>("/staff/accounts", {
        method: "POST",
        token,
        onUnauthorized,
        body: {
          role,
          display_name: form.name,
          username: form.username,
          password: form.password,
          department_code: officer ? form.department : null,
          ...(added
            ? {
                new_area: {
                  kind: newTown ? "urban_local_body" : "gram_panchayat",
                  name: form.newName,
                  name_mr: form.newMarathi || null,
                  parent_unit_id: newTown ? district?.unit_id : taluka,
                },
              }
            : { unit_id: form.place }),
        },
      });
      onAdded(next, `${form.name} can sign in as ${form.username} with the temporary password you typed.`);
      setForm(EMPTY);
      setStep(1);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel
      title={data.roles.length === 1 ? `Add a ${LEVEL[role].toLowerCase()}` : "Add a person"}
      note={step === 1 ? "Step 1 of 2: basic information" : "Step 2 of 2: sign-in"}
    >
      <form onSubmit={(e) => void create(e)} className="max-w-[560px] space-y-5">
        {error && <Notice tone="error">{error}</Notice>}
        {step === 1 ? (
          <>
            {data.roles.length > 1 && (
              <Field id="level" label="Level">
                <select
                  id="level"
                  value={role}
                  onChange={(e) => {
                    setRole(e.target.value as StaffLevel);
                    set({ taluka: "", town: "", place: "" });
                  }}
                  className="input"
                >
                  {data.roles.map((level) => (
                    <option key={level} value={level}>
                      {LEVEL[level]}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            <Field id="name" label="Full name">
              <input
                id="name"
                required
                minLength={2}
                maxLength={120}
                autoComplete="off"
                value={form.name}
                onChange={(e) => set({ name: e.target.value })}
                className="input"
              />
            </Field>
            {officer && kinds.length > 1 && (
              <Field id="worksFor" label="Works for">
                <select
                  id="worksFor"
                  value={worksFor}
                  onChange={(e) => {
                    setWorksFor(e.target.value as WorksFor);
                    set({ taluka: "", town: "", place: "" });
                  }}
                  className="input"
                >
                  <option value="gram_panchayat">Gram panchayat</option>
                  <option value="municipal">Municipal body</option>
                </select>
              </Field>
            )}
            {rural && talukas.length > 1 && (
              <Field id="taluka" label="Taluka">
                <MasterSelect
                  id="taluka"
                  required
                  empty="Choose"
                  options={talukas.map((t) => [t.unit_id, t.name])}
                  value={form.taluka}
                  onChange={(value) => set({ taluka: value, place: "" })}
                />
              </Field>
            )}
            {picksTown && (
              <Field id="town" label="Municipal body">
                <MasterSelect
                  id="town"
                  required
                  empty="Choose"
                  options={[
                    ...towns.map((t): [string, string] => [t.unit_id, t.name]),
                    ...(district ? [[NEW, "Not in this list"] as [string, string]] : []),
                  ]}
                  value={form.town}
                  onChange={(value) => set({ town: value, place: value === NEW ? "" : value })}
                />
              </Field>
            )}
            {showPlace && (
              <Field
                id="place"
                label={role === "local_officer" ? (rural ? "Gram panchayat or village" : "Zone or ward") : AREA_LABEL[role]}
              >
                <MasterSelect
                  id="place"
                  required
                  empty="Choose"
                  options={options}
                  value={form.place}
                  onChange={(value) => set({ place: value })}
                />
              </Field>
            )}
            {(newTown || newPanchayat) && (
              <>
                <Field id="newName" label={newTown ? "Name of the municipal body" : "Name of the gram panchayat"}>
                  <input
                    id="newName"
                    required
                    minLength={2}
                    maxLength={160}
                    autoComplete="off"
                    value={form.newName}
                    onChange={(e) => set({ newName: e.target.value })}
                    className="input"
                  />
                </Field>
                <Field
                  id="newMarathi"
                  label="Name in Marathi (optional)"
                  hint="Complaints written in Marathi then find this place too."
                >
                  <input
                    id="newMarathi"
                    lang="mr"
                    maxLength={160}
                    autoComplete="off"
                    value={form.newMarathi}
                    onChange={(e) => set({ newMarathi: e.target.value })}
                    className="input"
                  />
                </Field>
              </>
            )}
            {officer && (
              <Field id="department" label="Department" hint="The officer gets the complaints of this department in this place.">
                <MasterSelect
                  id="department"
                  required
                  empty="Choose"
                  options={departments.map((d) => [d.department_code, d.department_name])}
                  value={form.department}
                  onChange={(value) => set({ department: value })}
                />
              </Field>
            )}
            <button type="submit" className="btn btn-primary">
              Continue
            </button>
          </>
        ) : (
          <>
            <Facts
              items={[
                ["Name", form.name],
                ["Level", LEVEL[role]],
                ["Area", placeName ?? ""],
                ...(officer ? [["Department", departmentName ?? form.department] as [string, string]] : []),
              ]}
            />
            <Field
              id="username"
              label="Username"
              hint="3 to 32 small letters or digits, with single dots or underscores between them. It starts with a letter and cannot be changed or used again."
            >
              <input
                id="username"
                required
                autoFocus
                pattern="[a-z][a-z0-9]*([._][a-z0-9]+)*"
                minLength={3}
                maxLength={32}
                title="Small letters or digits, with single dots or underscores between them, starting with a letter"
                autoComplete="off"
                autoCapitalize="none"
                spellCheck={false}
                value={form.username}
                onChange={(e) => set({ username: e.target.value.toLowerCase() })}
                className="input"
              />
            </Field>
            <TemporaryPassword id="newPassword" value={form.password} onChange={(password) => set({ password })} />
            <div className="flex flex-wrap gap-3">
              <button type="submit" disabled={busy} className="btn btn-primary">
                {busy ? "Please wait" : "Create account"}
              </button>
              <button type="button" disabled={busy} onClick={() => setStep(1)} className="btn btn-ghost">
                Back
              </button>
            </div>
          </>
        )}
      </form>
    </Panel>
  );
}

type Change = { username: string; kind: "password" | "deactivate" };

function showForm(form: HTMLFormElement | null) {
  form?.focus();
}

/** The accounts below the caller, with the two things that can be done to them. */
function People({
  accounts,
  token,
  onUnauthorized,
  onChanged,
}: {
  accounts: StaffAccount[];
  token: string;
  onUnauthorized: () => void;
  onChanged: (note: string) => Promise<void>;
}) {
  const { departmentName } = useMasterLists();
  const [change, setChange] = useState<Change | null>(null);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const start = (next: Change | null) => {
    setChange(next);
    setPassword("");
    setError(null);
  };

  const person = accounts.find((account) => account.username === change?.username);

  const apply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!change || !person) return;
    setBusy(true);
    setError(null);
    try {
      await apiFetch(`/staff/accounts/${person.username}/${change.kind}`, {
        method: "POST",
        token,
        onUnauthorized,
        body: change.kind === "password" ? { password } : undefined,
      });
      start(null);
      await onChanged(
        change.kind === "password"
          ? `${person.display_name} has a new temporary password.`
          : `The account of ${person.display_name} is deactivated. Open cases wait for another officer.`,
      );
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel title="Accounts below you" note="Newest first">
      {change && person && (
        // Outside the table, which scrolls sideways on a phone.
        <form
          key={`${change.username} ${change.kind}`}
          ref={showForm}
          tabIndex={-1}
          aria-label={`${change.kind === "password" ? "Reset password of" : "Deactivate"} ${person.display_name}`}
          onSubmit={(e) => void apply(e)}
          className="mb-6 max-w-[560px] scroll-mt-24 space-y-4 outline-none"
        >
          {error && <Notice tone="error">{error}</Notice>}
          {change.kind === "password" ? (
            <>
              <p className="text-[15px] font-semibold">Reset the password of {person.display_name}</p>
              <TemporaryPassword id="resetPassword" value={password} onChange={setPassword} />
            </>
          ) : (
            <p className="text-[15px] leading-6">
              <strong>Deactivate {person.display_name}?</strong> This cannot be undone. The person can no longer sign in,
              and their open cases go back to the list without an officer.
            </p>
          )}
          <div className="flex flex-wrap gap-3">
            <button type="submit" disabled={busy} className="btn btn-primary">
              {busy ? "Please wait" : change.kind === "password" ? "Save password" : "Deactivate account"}
            </button>
            <button type="button" disabled={busy} onClick={() => start(null)} className="btn btn-ghost">
              Cancel
            </button>
          </div>
        </form>
      )}
      {accounts.length === 0 ? (
        <p className="text-[15px] text-iron">No accounts yet. Add the first person above.</p>
      ) : (
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Accounts below you">
          <table className="data-table min-w-[760px]">
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Level</th>
                <th scope="col">Area</th>
                <th scope="col">Status</th>
                <th scope="col">Change</th>
              </tr>
            </thead>
            <tbody>
              {accounts.map((person) => (
                <tr key={person.username}>
                  <th scope="row">
                    {person.display_name}
                    <span className="block text-[13px] font-normal text-iron">{person.username}</span>
                  </th>
                  <td>
                    {LEVEL[person.canonical_role]}
                    {person.department_code && (
                      <span className="block text-[13px] text-iron">{departmentName(person.department_code)}</span>
                    )}
                  </td>
                  <td>{person.area ?? "No area"}</td>
                  <td>
                    {!person.is_active
                      ? "Deactivated"
                      : person.must_change_password
                        ? "Has a temporary password"
                        : "Active"}
                  </td>
                  <td>
                    {person.is_active && (
                      <div className="flex flex-wrap gap-x-5">
                        <button
                          type="button"
                          onClick={() => start({ username: person.username, kind: "password" })}
                          className="text-link min-h-9 cursor-pointer"
                          aria-label={`Reset password of ${person.display_name}`}
                        >
                          Reset password
                        </button>
                        <button
                          type="button"
                          onClick={() => start({ username: person.username, kind: "deactivate" })}
                          className="min-h-9 cursor-pointer text-danger underline underline-offset-4"
                          aria-label={`Deactivate ${person.display_name}`}
                        >
                          Deactivate
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  );
}

export default function StaffAccountsPage() {
  const { session, logout } = useAuth();
  const token = session?.accessToken;
  const [data, setData] = useState<StaffAccounts | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    try {
      setData(await apiFetch<StaffAccounts>("/staff/accounts", { token, onUnauthorized: logout }));
      setError(null);
    } catch (err) {
      setError(message(err));
    }
  }, [token, logout]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <AppShell
      allowedRoles={["admin", "collector", "authority_head", "supervisor"]}
      title="Staff accounts"
      subtitle={
        session?.role === "admin"
          ? "Create the accounts of every level. Nobody can register as staff on their own."
          : "Create the accounts of the level below you. Nobody can register as staff on their own."
      }
    >
      {error && (
        <Notice tone="error" onRetry={() => void load()}>
          {error}
        </Notice>
      )}
      {note && <Notice tone="success">{note}</Notice>}
      {!data || !token
        ? !error && <ListSkeleton rows={6} label="Loading staff accounts" />
        : (
            <>
              {data.areas.length === 0 && data.parents.length === 0 ? (
                <Notice tone="error">You have no active area, so you cannot add anyone. The level above has to add it.</Notice>
              ) : (
                <AddPerson
                  key={token}
                  data={data}
                  token={token}
                  onUnauthorized={logout}
                  onAdded={(next, text) => {
                    setData(next);
                    setNote(text);
                  }}
                />
              )}
              <People
                accounts={data.accounts}
                token={token}
                onUnauthorized={logout}
                onChanged={async (text) => {
                  setNote(text);
                  await load();
                }}
              />
            </>
          )}
    </AppShell>
  );
}
