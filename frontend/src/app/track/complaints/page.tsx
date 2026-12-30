"use client";

import React, { useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { MyComplaintRow } from "@/components/MyComplaintRow";
import { ListSkeleton, Notice, PillGroup } from "@/components/ui";
import { isPast, useMyComplaints } from "@/lib/citizen";
import { useCitizenLanguage } from "@/lib/citizenLanguage";

export default function MyComplaintsPage() {
  const { t } = useCitizenLanguage();
  const { items, error, reload } = useMyComplaints();
  const [tab, setTab] = useState<"current" | "past">("current");
  const past = items?.filter((item) => isPast(item.status)) ?? [];
  const current = items?.filter((item) => !isPast(item.status)) ?? [];
  const shown = tab === "current" ? current : past;

  return (
    <AppShell
      allowedRoles={["student"]}
      title={t("My complaints")}
      subtitle={t("See where each complaint stands and what happens next.")}
      action={
        <Link href="/track/new" className="btn btn-primary">
          {t("Report a problem")}
        </Link>
      }
    >
      {error && (
        <Notice tone="error" onRetry={() => void reload()}>
          {t(error)}
        </Notice>
      )}
      {!items ? (
        !error && <ListSkeleton label={t("Loading your complaints")} />
      ) : (
        <>
          <div className="flex">
            <PillGroup
              label={t("My complaints")}
              options={[
                ["current", `${t("Current")} (${current.length})`],
                ["past", `${t("Past")} (${past.length})`],
              ]}
              value={tab}
              onChange={setTab}
            />
          </div>
          {shown.length === 0 ? (
            <p className="text-[16px] text-iron">
              {t(tab === "current" ? "No open complaints" : "Nothing finished yet")}
            </p>
          ) : (
            <ul className="divide-y divide-brand-100">
              {shown.map((item) => (
                <MyComplaintRow key={item.complaint_id} item={item} />
              ))}
            </ul>
          )}
        </>
      )}
    </AppShell>
  );
}
