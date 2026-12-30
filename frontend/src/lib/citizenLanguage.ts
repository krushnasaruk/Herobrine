"use client";

import { useCallback, useSyncExternalStore } from "react";
import { CITIZEN_TEXT } from "./citizenText";
import type { Language } from "./types";

/** The language of the citizen pages, kept in this browser. */
export const CITIZEN_LANGUAGES: ReadonlyArray<readonly [Language, string]> = [
  ["mr", "मराठी"],
  ["hi", "हिन्दी"],
  ["en", "English"],
];

const KEY = "takrarsetu.language";
const listeners = new Set<() => void>();
let chosen: Language | null = null;

function readLanguage(): Language {
  if (chosen) return chosen;
  let saved: string | null = null;
  try {
    saved = localStorage.getItem(KEY);
  } catch {
    // Storage is blocked; the choice then lasts until the page is reloaded.
  }
  chosen = saved === "mr" || saved === "hi" ? saved : "en";
  return chosen;
}

export function setCitizenLanguage(language: Language): void {
  chosen = language;
  try {
    localStorage.setItem(KEY, language);
  } catch {
    // See readLanguage.
  }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/** English text in, text in the chosen language out. "{}" is replaced by the value. */
export type Translate = (english: string, value?: string | number) => string;

export function useCitizenLanguage() {
  const language = useSyncExternalStore(subscribe, readLanguage, () => "en" as const);

  const t: Translate = useCallback(
    (english, value) => {
      const text = language === "en" ? english : (CITIZEN_TEXT[english]?.[language] ?? english);
      return value === undefined ? text : text.replace("{}", String(value));
    },
    [language],
  );

  const day = useCallback(
    (iso: string | number) =>
      new Date(iso).toLocaleDateString(`${language}-IN`, { day: "numeric", month: "short", year: "numeric" }),
    [language],
  );

  const dayAndTime = useCallback(
    (iso: string | number) =>
      new Date(iso).toLocaleString(`${language}-IN`, {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "numeric",
        minute: "2-digit",
      }),
    [language],
  );

  return { language, setLanguage: setCitizenLanguage, t, day, dayAndTime };
}
