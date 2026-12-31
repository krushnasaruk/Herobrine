"use client";

import React from "react";
import { CITIZEN_LANGUAGES, useCitizenLanguage } from "@/lib/citizenLanguage";

/** Marathi, Hindi or English for the citizen pages. */
export function LanguagePills() {
  const { language, setLanguage, t } = useCitizenLanguage();
  return (
    <div role="group" aria-label={t("Language")} className="flex flex-wrap gap-1">
      {CITIZEN_LANGUAGES.map(([code, name]) => (
        <button
          key={code}
          type="button"
          lang={code}
          aria-pressed={language === code}
          onClick={() => setLanguage(code)}
          className="pill"
        >
          {name}
        </button>
      ))}
    </div>
  );
}
