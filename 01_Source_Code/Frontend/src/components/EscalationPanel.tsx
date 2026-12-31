"use client";

import { useEffect, useState } from "react";
import { CalendarClock } from "lucide-react";
import { SectionTitle } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useCitizenLanguage } from "@/lib/citizenLanguage";
import { formatDateTime } from "@/lib/format";

interface StaffEscalationItem {
  sequence: number;
  level: number;
  trigger_reason: string;
  previous_owner: string | null;
  owner_id: string | null;
  original_due_at: string;
  due_at: string | null;
  human_intervention_required: boolean;
  created_at: string;
}

interface CitizenEscalationItem {
  level: number;
  trigger_reason: string;
  original_due_at: string;
  effective_due_at: string | null;
  awaiting_human_review: boolean;
  recorded_at: string;
}

/** The new deadline after a missed one or a dispute, with every earlier step. */
export function EscalationPanel({
  endpoint,
  token,
  staffView,
  onUnauthorized,
}: {
  endpoint: string;
  token: string;
  staffView: boolean;
  onUnauthorized?: () => void;
}) {
  const [items, setItems] = useState<(StaffEscalationItem | CitizenEscalationItem)[]>([]);
  const citizen = useCitizenLanguage();

  useEffect(() => {
    let active = true;
    void apiFetch<{ items: (StaffEscalationItem | CitizenEscalationItem)[] }>(endpoint, {
      token,
      onUnauthorized,
    })
      .then((res) => {
        if (active) setItems(res.items);
      })
      .catch(() => {
        if (active) setItems([]);
      });
    return () => {
      active = false;
    };
  }, [endpoint, token, onUnauthorized]);

  if (items.length === 0) return null;

  // Staff pages are in English.
  const t: typeof citizen.t = (text, value) =>
    staffView ? text.replace("{}", String(value ?? "")) : citizen.t(text, value);
  const when = staffView ? formatDateTime : citizen.dayAndTime;
  const dueOf = (item: (typeof items)[number]) => ("owner_id" in item ? item.due_at : item.effective_due_at);
  const latest = items[items.length - 1];
  const due = dueOf(latest);
  const reason = (trigger: string) => {
    if (trigger === "deadline_missed") return t("The deadline was missed");
    if (trigger === "citizen_dispute") {
      return staffView ? "The citizen said it is not fixed" : t("You said it is not fixed");
    }
    return t("Moved to a more senior officer");
  };

  return (
    <section className="space-y-4 rounded-panel border border-brand-200 p-5 text-[15px] leading-6">
      <SectionTitle>{t("Deadline")}</SectionTitle>
      <p className="flex items-start gap-3">
        <CalendarClock aria-hidden className="mt-0.5 size-5 shrink-0 text-brand" />
        <span>
          <span className="block text-[18px] leading-7 font-semibold">
            {due ? t("New deadline: {}", when(due)) : t("A senior officer now decides this personally")}
          </span>
          <span className="text-iron">{t("First deadline: {}", when(items[0].original_due_at))}</span>
        </span>
      </p>
      <ol className="space-y-3">
        {items.map((item) => {
          const at = "owner_id" in item ? item.created_at : item.recorded_at;
          const next = dueOf(item);
          return (
            <li key={at} className="border-l-2 border-brand-200 pl-4">
              <span className="font-medium">{reason(item.trigger_reason)}</span>
              <span className="block text-[14px] text-iron">
                {when(at)}
                {next && `. ${t("New deadline: {}", when(next))}`}
                {"owner_id" in item && item.owner_id && `. Now with ${item.owner_id}`}
              </span>
            </li>
          );
        })}
      </ol>
      {!staffView && (
        <p className="text-[14px] text-iron">
          {t("Your complaint keeps its number and its first date.")}
        </p>
      )}
    </section>
  );
}
