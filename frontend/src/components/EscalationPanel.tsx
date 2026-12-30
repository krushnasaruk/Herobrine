"use client";

import { useEffect, useState } from "react";
import { SectionTitle } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { formatDateTime, humanize } from "@/lib/format";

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
  const [loaded, setLoaded] = useState(false);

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
      })
      .finally(() => {
        if (active) setLoaded(true);
      });
    return () => {
      active = false;
    };
  }, [endpoint, token, onUnauthorized]);

  if (!loaded || items.length === 0) return null;

  return (
    <section className="mt-6 space-y-3 rounded-control border border-brand-200 bg-white p-4">
      <SectionTitle>Escalation &amp; effective deadline</SectionTitle>
      <ul className="space-y-2 text-[13px]">
        {items.map((item, idx) => {
          const isStaff = "owner_id" in item;
          const due = isStaff ? item.due_at : item.effective_due_at;
          const ts = isStaff ? item.created_at : item.recorded_at;
          const needsHuman = isStaff
            ? item.human_intervention_required
            : item.awaiting_human_review;
          return (
            <li key={idx} className="border-b border-brand-100 pb-2 last:border-b-0">
              <div className="font-semibold">
                Level {item.level} · {humanize(item.trigger_reason)}
                {needsHuman ? " · Human intervention queue" : ""}
              </div>
              <div className="text-iron">
                {due ? `Effective deadline: ${formatDateTime(due)}` : "Awaiting human review"}
                {" · "}Original SLA: {formatDateTime(item.original_due_at)}
                {" · "}Recorded: {formatDateTime(ts)}
                {isStaff && item.owner_id ? ` · Owner: ${item.owner_id}` : ""}
              </div>
            </li>
          );
        })}
      </ul>
      {!staffView && (
        <p className="text-sm text-iron">
          Internal staff identities are hidden for privacy. Your original complaint ID and age stay
          unchanged.
        </p>
      )}
    </section>
  );
}
