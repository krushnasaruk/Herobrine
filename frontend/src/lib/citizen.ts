"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, apiFetch } from "./api";
import { useAuth } from "./auth";
import { useCitizenLanguage } from "./citizenLanguage";
import { shortCategory } from "./format";
import { loadCachedCategories } from "./masterLists";
import type { CategoryItem, CitizenComplaintSummary, CitizenProfile } from "./types";

/** Held by citizen accounts. Someone who only tracks one complaint with a code does not have it. */
const ACCOUNT_SCOPE = "community:member";
const PAGE = 100;

export const isPast = (status: string) =>
  status === "resolved" || status === "closed" || status === "rejected";

const messageOf = (err: unknown, fallback: string) => (err instanceof ApiError ? err.message : fallback);

/** The citizen's account and area. `profile` stays null for a session without an account. */
export function useCitizenProfile() {
  const { session, logout } = useAuth();
  const token = session?.accessToken;
  const hasAccount = Boolean(session?.scopes.includes(ACCOUNT_SCOPE));
  const [profile, setProfile] = useState<CitizenProfile | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    if (!token || !hasAccount) return;
    try {
      setProfile(await apiFetch<CitizenProfile>("/citizen/profile", { token, onUnauthorized: logout, onCached: setProfile }));
      setError(null);
    } catch (err) {
      setError(messageOf(err, "We could not load your account. Please try again."));
    }
  }, [token, hasAccount, logout]);

  useEffect(() => {
    void reload();
  }, [reload]);

  return { profile, setProfile, hasAccount, error, reload };
}

/** All of the citizen's own complaints, newest first. */
export function useMyComplaints() {
  const { session, logout, eventSeq } = useAuth();
  const token = session?.accessToken;
  const [items, setItems] = useState<CitizenComplaintSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    if (!token) return;
    try {
      const all: CitizenComplaintSummary[] = [];
      for (;;) {
        const { items: page } = await apiFetch<{ items: CitizenComplaintSummary[] }>(
          `/citizen/complaints?limit=${PAGE}&offset=${all.length}`,
          {
            token,
            onUnauthorized: logout,
            onCached: (previous) => all.length === 0 && previous.items.length < PAGE && setItems(previous.items),
          },
        );
        all.push(...page);
        if (page.length < PAGE) break;
      }
      setItems(all.sort((a, b) => b.created_at.localeCompare(a.created_at)));
      setError(null);
    } catch (err) {
      setError(messageOf(err, "We could not load your complaints. Please try again."));
    }
  }, [token, logout]);

  useEffect(() => {
    void reload();
  }, [reload, eventSeq]);

  return { items, error, reload };
}

/** Names of problem types in the chosen language, found by code or by their English name. */
export function useCategoryNames() {
  const { language } = useCitizenLanguage();
  const token = useAuth().session?.accessToken;
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  useEffect(() => {
    if (!token) return;
    let active = true;
    loadCachedCategories(token)
      .then((items) => active && setCategories(items))
      .catch(() => undefined); // the names from the complaint itself are shown instead
    return () => {
      active = false;
    };
  }, [token]);
  const names = useMemo(() => {
    const map = new Map<string, string>();
    for (const category of categories) {
      const name = shortCategory(category.labels[language] ?? category.category_name);
      map.set(category.category_code, name);
      map.set(category.labels.en, name);
    }
    return map;
  }, [categories, language]);
  const categoryName = useCallback(
    (codeOrLabel: string, fallback = codeOrLabel) => names.get(codeOrLabel) ?? shortCategory(fallback),
    [names],
  );
  return { categories, categoryName };
}
