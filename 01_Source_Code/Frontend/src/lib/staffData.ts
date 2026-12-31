"use client";

import { useCallback, useEffect, useState } from "react";
import type { DeskCase, TeamMember } from "@/components/CaseDesk";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { AreaCounts, Counts } from "@/lib/collector";

/** The answer of /district/overview. */
export interface DistrictView {
  scope: string;
  generated_at: string;
  totals: Counts;
  levels: Array<{ level: number; cases: number }>;
  areas: AreaCounts[];
  departments: AreaCounts[];
  attention: DeskCase[];
  chain: Array<{ title: string; role: string; offices: number; people: number }>;
  pending_supervisor_reviews?: number;
  pending_sensitive_reviews?: number;
  repeatedly_reopened_count?: number;
  recurring_areas?: AreaCounts[];
  reopened_cases?: DeskCase[];
}

/** The part of /staff/team that the district pages use. */
export interface TeamCases {
  people: TeamMember[];
  help_queue: DeskCase[];
  sensitive: DeskCase[];
}

/** Reads one staff address now and again after every live change. */
export function useStaffData<T>(path: string, failed: string) {
  const { session, logout, eventSeq } = useAuth();
  const token = session?.accessToken;
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    try {
      setData(await apiFetch<T>(path, { token, onUnauthorized: logout, onCached: setData }));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : failed);
    }
  }, [path, failed, token, logout]);

  useEffect(() => {
    void load();
  }, [load, eventSeq]);

  return { data, error, load };
}
