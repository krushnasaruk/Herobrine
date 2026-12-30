"use client";

import React, { useEffect, useState } from "react";
import { Notice } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useCitizenLanguage } from "@/lib/citizenLanguage";
import type { CitizenProfile } from "@/lib/types";

interface Unit {
  id: string;
  name: string;
}

/** Choose the village, town or taluka whose shared complaints are shown. */
export function AreaPicker({ onSaved, onCancel }: { onSaved: (profile: CitizenProfile) => void; onCancel?: () => void }) {
  const { session, logout } = useAuth();
  const { t } = useCitizenLanguage();
  const token = session?.accessToken;
  const [talukas, setTalukas] = useState<Unit[] | null>(null);
  const [taluka, setTaluka] = useState("");
  const [villages, setVillages] = useState<Unit[] | null>(null);
  const [chosen, setChosen] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    const query = taluka ? `unit_type=village&parent_id=${taluka}` : "unit_type=taluka";
    apiFetch<{ items: Unit[] }>(`/hierarchy/units?${query}`, { token, signal: controller.signal, onUnauthorized: logout })
      .then(({ items }) => {
        const sorted = items.sort((a, b) => a.name.localeCompare(b.name));
        if (taluka) setVillages(sorted);
        else setTalukas(sorted);
        setError(null);
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("The list could not be read.");
      });
    return () => controller.abort();
  }, [token, taluka, logout]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token || !chosen || busy) return;
    setBusy(true);
    try {
      onSaved(
        await apiFetch<CitizenProfile>("/citizen/profile/area", {
          method: "PUT",
          token,
          body: { unit_id: chosen },
          onUnauthorized: logout,
        }),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "This did not work");
      setBusy(false);
    }
  };

  const shortName = (name: string) => name.replace(/ Taluka$/, "");

  return (
    <form onSubmit={save} className="max-w-[560px] space-y-5">
      {error && <Notice tone="error">{t(error)}</Notice>}
      <label className="block text-[14px] font-medium">
        {t("Taluka")}
        <select
          className="input mt-1.5"
          required
          value={taluka}
          disabled={!talukas}
          onChange={(e) => {
            setTaluka(e.target.value);
            setVillages(null);
            setChosen("");
          }}
        >
          <option value="" disabled>
            {t("Choose your taluka")}
          </option>
          {talukas?.map((unit) => (
            <option key={unit.id} value={unit.id}>
              {shortName(unit.name)}
            </option>
          ))}
        </select>
      </label>
      {taluka && (
        <label className="block text-[14px] font-medium">
          {t("Village or town")}
          <select
            className="input mt-1.5"
            required
            value={chosen}
            disabled={!villages}
            onChange={(e) => setChosen(e.target.value)}
          >
            <option value="" disabled>
              {t("Choose")}
            </option>
            {villages?.map((unit) => (
              <option key={unit.id} value={unit.id}>
                {unit.name}
              </option>
            ))}
            <option value={taluka}>
              {t("All of {} taluka", shortName(talukas?.find((unit) => unit.id === taluka)?.name ?? ""))}
            </option>
          </select>
          <span className="mt-1.5 block font-normal text-iron">
            {t("Choose the whole taluka if your village is not listed.")}
          </span>
        </label>
      )}
      <div className="flex flex-wrap gap-3">
        <button type="submit" disabled={!chosen || busy} className="btn btn-primary">
          {busy ? t("Saving") : t("Save my area")}
        </button>
        {onCancel && (
          <button type="button" onClick={onCancel} className="btn btn-ghost">
            {t("Cancel")}
          </button>
        )}
      </div>
    </form>
  );
}
