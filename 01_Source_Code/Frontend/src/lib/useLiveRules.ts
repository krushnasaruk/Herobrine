"use client";

import { useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";

export interface LiveCategory {
  category_code: string;
  name: string;
  department_name: string;
  sla_days: number;
  protected: boolean;
  needs_photo: boolean;
  needs_note: boolean;
  questions: string[];
  escalation_hours: [number, number];
  local_rules: Array<{ taluka: string; department_name: string; sla_days: number }>;
}

export interface LiveRules {
  version: string;
  digest: string | null;
  effective_at: string | null;
  previous_version: string | null;
  department_count: number;
  categories: LiveCategory[];
  changes: Array<{ category_code: string; name: string; field: string; before: string | null; after: string }>;
  versions: Array<{ version: string; effective_at: string; active: boolean }>;
}

const EVERY_MS = 5000;

/** The rules in force. An open page follows a change within seconds, without a reload. */
export function useLiveRules() {
  const [rules, setRules] = useState<LiveRules | null>(null);
  const [failed, setFailed] = useState(false);
  /** The version that this page showed before the rules changed under it. */
  const [changedFrom, setChangedFrom] = useState<string | null>(null);
  const shown = useRef<{ version: string; digest: string | null } | null>(null);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const check = async () => {
      try {
        if (document.visibilityState === "visible" || !shown.current) {
          const now = shown.current
            ? await apiFetch<{ version: string; digest: string | null }>("/policy/live/version")
            : null;
          const known = shown.current;
          if (!now || !known || now.version !== known.version || now.digest !== known.digest) {
            const next = await apiFetch<LiveRules>("/policy/live");
            if (!active) return;
            if (known) setChangedFrom(known.version);
            shown.current = { version: next.version, digest: next.digest };
            setRules(next);
          }
          if (active) setFailed(false);
        }
      } catch {
        if (active) setFailed(true);
      }
      if (active) timer = setTimeout(() => void check(), EVERY_MS);
    };
    void check();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, []);

  return { rules, failed, changedFrom };
}
