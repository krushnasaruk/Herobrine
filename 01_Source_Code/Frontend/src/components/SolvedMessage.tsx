"use client";

import React, { useEffect, useRef, useState } from "react";
import { CheckCircle2 } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { Notice } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useCategoryNames, useMyComplaints } from "@/lib/citizen";
import { useCitizenLanguage } from "@/lib/citizenLanguage";
import type { CitizenComplaintSummary } from "@/lib/types";

const KEY = "takrarsetu.solved-seen";

/** One entry per fix: the same case can be solved again after the citizen said no. */
const fixOf = (c: CitizenComplaintSummary) => `${c.complaint_id}:${c.updated_at}`;

function readSeen(): string[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(saved) ? saved.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

/** Tells the citizen at once, on any page, that a problem is solved, and takes the answer. */
export function SolvedMessage() {
  const { session, logout } = useAuth();
  const { t } = useCitizenLanguage();
  const { items, reload } = useMyComplaints();
  const { categoryName } = useCategoryNames();
  const pathname = usePathname();
  const router = useRouter();
  const dialog = useRef<HTMLDialogElement>(null);
  const [seen, setSeen] = useState<string[]>(readSeen);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [thanked, setThanked] = useState(false);

  const solved = items?.find(
    (c) =>
      c.status === "resolution_proposed" &&
      !seen.includes(fixOf(c)) &&
      pathname !== `/track/${c.complaint_id}`,
  );
  const open = Boolean(solved) || thanked;

  useEffect(() => {
    const box = dialog.current;
    if (open && box && !box.open) box.showModal();
  }, [open]);

  if (!open) return null;

  const close = () => {
    if (solved && !thanked) {
      const next = [...seen, fixOf(solved)].slice(-50);
      setSeen(next);
      try {
        localStorage.setItem(KEY, JSON.stringify(next));
      } catch {
        // Storage is blocked; the message then comes back after a reload.
      }
    }
    setThanked(false);
    setError(null);
  };

  const confirm = async () => {
    if (!solved || !session || saving) return;
    setSaving(true);
    setError(null);
    try {
      await apiFetch(`/citizen/complaints/${solved.complaint_id}/resolution/confirm`, {
        method: "POST",
        token: session.accessToken,
        onUnauthorized: logout,
      });
      close();
      setThanked(true);
      await reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Your reply was not saved. Please try again.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <dialog
      ref={dialog}
      aria-labelledby="solved-title"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      className="m-auto w-[min(560px,calc(100vw-32px))] rounded-panel bg-white p-6 text-ink shadow-pop backdrop:bg-ink/50 md:p-9"
    >
      <CheckCircle2 aria-hidden className="size-9 text-ok" />
      {thanked ? (
        <>
          <h2 id="solved-title" className="mt-4 text-[24px] leading-8 font-semibold tracking-[-0.025em]">
            {t("Thank you. Your answer is saved.")}
          </h2>
          <button type="button" onClick={close} className="btn btn-primary mt-6">
            {t("Close")}
          </button>
        </>
      ) : (
        solved && (
          <>
            <h2 id="solved-title" className="mt-4 text-[26px] leading-8 font-semibold tracking-[-0.025em]">
              {t("Your problem is solved")}
            </h2>
            <p className="mt-2 text-[15px] leading-6 text-iron">
              {categoryName(solved.category_code, solved.category_label)}, {solved.location}
              <br />
              {solved.complaint_id}
            </p>
            <h3 className="mt-5 text-[14px] font-semibold">{t("What was done")}</h3>
            <p className="mt-1 max-h-[30dvh] overflow-y-auto text-[17px] leading-7 break-words whitespace-pre-wrap">
              {solved.resolution_summary || t("The officer says the problem is fixed.")}
            </p>
            <p className="mt-5 text-[17px] font-semibold">{t("Is the problem fixed?")}</p>
            {error && (
              <div className="mt-3">
                <Notice tone="error">{t(error)}</Notice>
              </div>
            )}
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <button
                type="button"
                disabled={saving}
                onClick={() => void confirm()}
                className="btn btn-primary min-h-[52px]"
              >
                {t(saving ? "Saving" : "Yes, it is fixed")}
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={() => {
                  close();
                  router.push(`/track/${solved.complaint_id}?fixed=no`);
                }}
                className="btn btn-ghost min-h-[52px]"
              >
                {t("No, it is not fixed")}
              </button>
            </div>
            <button
              type="button"
              disabled={saving}
              onClick={close}
              className="text-link mt-3 min-h-11 cursor-pointer text-[15px] font-medium"
            >
              {t("I will look first")}
            </button>
          </>
        )
      )}
    </dialog>
  );
}
