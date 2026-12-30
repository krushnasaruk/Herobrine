import { useEffect, useState } from "react";
import { apiFetch } from "./api";

export interface SignInOptions {
  google_client_id: string | null;
  citizen_password: boolean;
  staff_password: boolean;
  developer: boolean;
}

let pending: Promise<SignInOptions> | null = null;

function loadSignInOptions(): Promise<SignInOptions> {
  pending ??= apiFetch<SignInOptions>("/auth/options").catch((err: unknown) => {
    pending = null; // ask again next time
    throw err;
  });
  return pending;
}

/** What the server accepts: null while loading, "failed" when it cannot be reached. */
export function useSignInOptions(): SignInOptions | null | "failed" {
  const [options, setOptions] = useState<SignInOptions | null | "failed">(null);
  useEffect(() => {
    let active = true;
    loadSignInOptions()
      .then((loaded) => active && setOptions(loaded))
      .catch(() => active && setOptions("failed"));
    return () => {
      active = false;
    };
  }, []);
  return options;
}
