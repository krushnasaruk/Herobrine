"use client";

import React, { useEffect, useState } from "react";
import { GoogleButton } from "@/components/GoogleButton";
import { MasterSelect } from "@/components/MasterSelect";
import { Field, Notice } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { isSenior, ROLE_LABEL, STAFF_ROLES } from "@/lib/roles";
import type { SignInOptions } from "@/lib/signInOptions";

type StaffRole = (typeof STAFF_ROLES)[number];

const WORK: Record<StaffRole, string> = {
  officer: "Solves the complaints of one department.",
  supervisor: "Checks the fixes and takes the cases that officers raise.",
  authority_head: "Follows all departments of an area and gives instructions.",
  collector: "Sees the whole district and gives instructions.",
  admin: "Sees every department and manages the settings.",
};

/** Staff choose their role first. The server checks that the person may have it. */
export function StaffSignIn({
  options,
  loading,
  signIn,
  onToken,
}: {
  options: SignInOptions;
  loading: boolean;
  signIn: (path: string, body: Record<string, string>) => Promise<void>;
  onToken: () => void;
}) {
  const [role, setRole] = useState<StaffRole>("officer");
  const [department, setDepartment] = useState("");
  const [departments, setDepartments] = useState<Array<[string, string]>>([]);
  const [listFailed, setListFailed] = useState(false);
  const [password, setPassword] = useState("");

  useEffect(() => {
    let active = true;
    apiFetch<Array<{ department_code: string; department_name: string }>>("/auth/departments")
      .then((items) => active && setDepartments(items.map((d) => [d.department_code, d.department_name])))
      .catch(() => active && setListFailed(true));
    return () => {
      active = false;
    };
  }, []);

  const hasDepartment = role === "officer" || role === "supervisor";
  const ready = role !== "officer" || department !== "";
  const post: Record<string, string> = { role };
  if (hasDepartment && department) post.department_code = department;

  return (
    <div className="space-y-6">
      <Field id="staffRole" label="Your role" hint={WORK[role]}>
        <select
          id="staffRole"
          value={role}
          onChange={(e) => setRole(e.target.value as StaffRole)}
          className="input"
        >
          {STAFF_ROLES.map((r) => (
            <option key={r} value={r}>
              {ROLE_LABEL[r]}
            </option>
          ))}
        </select>
      </Field>
      {hasDepartment && (
        <Field id="staffDepartment" label={role === "officer" ? "Department" : "Department (optional)"}>
          <MasterSelect
            id="staffDepartment"
            empty={role === "officer" ? "Choose your department" : "All departments"}
            options={departments}
            value={department}
            onChange={setDepartment}
          />
        </Field>
      )}
      {isSenior(role) && (
        <p className="text-[14px] leading-6 text-iron">You see the cases of the area that you are posted to.</p>
      )}
      {listFailed && <Notice tone="error">We could not load the departments. Please reload this page.</Notice>}

      {options.google_client_id &&
        (ready ? (
          <GoogleButton
            clientId={options.google_client_id}
            onCredential={(credential) => void signIn("/auth/google", { credential, ...post })}
          />
        ) : (
          <p className="text-[15px] text-iron">Choose your department to sign in.</p>
        ))}

      {options.staff_password && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const { role: username, ...rest } = post;
            void signIn("/auth/login", { username, password, ...rest });
          }}
          className="space-y-6 border-t border-brand-100 pt-6"
        >
          <Field id="password" label="Staff password">
            <input
              id="password"
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="input"
            />
          </Field>
          <button type="submit" disabled={loading || !ready} className="btn btn-primary">
            {loading ? "Please wait" : "Sign in"}
          </button>
        </form>
      )}

      <div className="flex flex-wrap gap-x-7 gap-y-1 text-[15px]">
        {options.developer && (
          <button
            type="button"
            disabled={loading || !ready}
            onClick={() => void signIn("/auth/prototype-context", post)}
            className="text-link min-h-11 cursor-pointer font-medium disabled:cursor-default disabled:opacity-50"
          >
            Continue without a password (local development only)
          </button>
        )}
        <button type="button" onClick={onToken} className="text-link min-h-11 cursor-pointer font-medium">
          Use an access token
        </button>
      </div>
    </div>
  );
}
