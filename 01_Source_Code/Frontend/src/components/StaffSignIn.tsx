"use client";

import React, { useState } from "react";
import { Field, Notice } from "@/components/ui";
import { staffToken } from "@/lib/firebase";
import { ROLE_LABEL, STAFF_ROLES } from "@/lib/roles";
import type { SignInOptions } from "@/lib/signInOptions";

/** Staff use the account that the level above made for them. */
export function StaffSignIn({
  options,
  loading,
  signIn,
  onToken,
}: {
  options: SignInOptions;
  loading: boolean;
  /** Returns the error code when the server refuses. */
  signIn: (path: string, prepare: () => Promise<Record<string, string>>) => Promise<string | null>;
  onToken: () => void;
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [choosing, setChoosing] = useState(false);
  const [own, setOwn] = useState("");
  const [repeated, setRepeated] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [role, setRole] = useState<(typeof STAFF_ROLES)[number]>("officer");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const token = async () => ({ id_token: await staffToken(username, password) });
    if (!choosing) {
      setChoosing((await signIn("/auth/firebase", token)) === "password_change_required");
      return;
    }
    const wrong =
      own !== repeated
        ? "The two passwords are not the same."
        : own === password
          ? "Choose a password that differs from the one you were given."
          : null;
    setProblem(wrong);
    if (!wrong) await signIn("/auth/staff/password", async () => ({ ...(await token()), new_password: own }));
  };

  return (
    <div className="space-y-6">
      {options.accounts && (
        <form onSubmit={(e) => void submit(e)} className="space-y-6">
          {choosing ? (
            <>
              <div>
                <h2 className="text-[20px] leading-7 font-semibold tracking-[-0.02em]">Choose your own password</h2>
                <p className="mt-1 text-[15px] leading-6 text-iron">
                  You signed in with a temporary password. Only you should know the new one.
                </p>
              </div>
              {problem && <Notice tone="error">{problem}</Notice>}
              <Field id="ownPassword" label="New password" hint="At least 8 characters">
                <input
                  id="ownPassword"
                  type="password"
                  required
                  autoFocus
                  minLength={8}
                  maxLength={128}
                  autoComplete="new-password"
                  value={own}
                  onChange={(e) => setOwn(e.target.value)}
                  className="input"
                />
              </Field>
              <Field id="repeatPassword" label="New password again">
                <input
                  id="repeatPassword"
                  type="password"
                  required
                  maxLength={128}
                  autoComplete="new-password"
                  value={repeated}
                  onChange={(e) => setRepeated(e.target.value)}
                  className="input"
                />
              </Field>
            </>
          ) : (
            <>
              <Field id="staffUsername" label="Username" hint="The person one level above you creates your account.">
                <input
                  id="staffUsername"
                  required
                  maxLength={64}
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  className="input"
                />
              </Field>
              <Field id="staffPassword" label="Password">
                <input
                  id="staffPassword"
                  type="password"
                  required
                  maxLength={128}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="input"
                />
              </Field>
            </>
          )}
          <button type="submit" disabled={loading} className="btn btn-primary">
            {loading ? "Please wait" : choosing ? "Save and sign in" : "Sign in"}
          </button>
        </form>
      )}

      {options.developer && (
        <div className="space-y-4 border-t border-brand-100 pt-6">
          <Field id="viewAs" label="View as" hint="Local development only, without a password">
            <select
              id="viewAs"
              value={role}
              onChange={(e) => setRole(e.target.value as typeof role)}
              className="input"
            >
              {STAFF_ROLES.map((r) => (
                <option key={r} value={r}>
                  {ROLE_LABEL[r]}
                </option>
              ))}
            </select>
          </Field>
          <button
            type="button"
            disabled={loading}
            onClick={() => void signIn("/auth/prototype-context", async () => ({ role }))}
            className="btn btn-ghost"
          >
            Continue without a password
          </button>
        </div>
      )}
      <button type="button" onClick={onToken} className="text-link min-h-11 cursor-pointer text-[15px] font-medium">
        Use an access token
      </button>
    </div>
  );
}
