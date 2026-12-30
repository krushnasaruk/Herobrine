"use client";

import React from "react";
import Link from "next/link";
import { Progress } from "@/components/Progress";
import { isPast, useCategoryNames } from "@/lib/citizen";
import { useCitizenLanguage } from "@/lib/citizenLanguage";
import { citizenProgress } from "@/lib/format";
import type { CitizenComplaintSummary } from "@/lib/types";

const DAY_MS = 86_400_000;

/** One of the citizen's own complaints, with its next step. */
export function MyComplaintRow({ item }: { item: CitizenComplaintSummary }) {
  const { t, day } = useCitizenLanguage();
  const { categories, categoryName } = useCategoryNames();
  const progress = citizenProgress(item.status);
  const past = isPast(item.status);
  const fixDays = categories.find((c) => c.category_code === item.category_code)?.default_sla_days;
  const took = Math.floor((Date.parse(item.updated_at) - Date.parse(item.created_at)) / DAY_MS);
  return (
    <li className="grid gap-x-12 gap-y-5 py-7 first:pt-0 last:pb-0 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <div>
        <h3 className="text-[18px] leading-6 font-semibold tracking-[-0.015em]">
          <Link href={`/track/${item.complaint_id}`} className="underline-offset-4 hover:underline">
            {categoryName(item.category_code, item.category_label)}
          </Link>
        </h3>
        <p className="mt-1 text-[15px] leading-6">{item.location}</p>
        <p className="mt-1 text-[14px] text-iron">
          {item.complaint_id} · {t("Sent")} {day(item.created_at)}
        </p>
      </div>
      <div>
        <Progress status={item.status} />
        <p className="mt-3 text-[15px] leading-6">
          {t(progress.next)}{" "}
          {past
            ? took > 0 && t("It took {} days.", took)
            : fixDays && `${t("Fix due by")} ${day(Date.parse(item.created_at) + fixDays * DAY_MS)}.`}
        </p>
        <Link
          href={`/track/${item.complaint_id}`}
          className={progress.needsAnswer ? "btn btn-primary mt-3" : "text-link mt-1 inline-block py-1.5 text-[15px] font-medium"}
        >
          {t(progress.needsAnswer ? "Answer now" : "See details")}
          <span className="sr-only"> {item.complaint_id}</span>
        </Link>
      </div>
    </li>
  );
}
