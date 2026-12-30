"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { MapPinOff } from "lucide-react";
import { Notice, SectionTitle } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { formatDate, shortCategory } from "@/lib/format";

interface Signal {
  code: string;
  detail: string;
  related: string[];
}

interface FlaggedLocation {
  complaint_id: string;
  category_label: string;
  status: string;
  location: string;
  created_at: string;
  signals: Signal[];
}

interface Props {
  token: string;
  onUnauthorized?: () => void;
}

function SignalList({ signals }: { signals: Signal[] }) {
  return (
    <ul className="mt-2 space-y-2 text-[14px] leading-5">
      {signals.map((signal) => (
        <li key={signal.code} className="flex gap-2">
          <MapPinOff aria-hidden className="mt-0.5 size-4 shrink-0 text-warn" />
          <span>
            {signal.detail}
            {signal.related.length > 0 && (
              <span className="block text-iron">
                Compare with{" "}
                {signal.related.slice(0, 5).map((id, i) => (
                  <span key={id}>
                    {i > 0 && ", "}
                    <Link href={`/dashboard/complaints/${id}`} className="text-link">
                      {id}
                    </Link>
                  </span>
                ))}
              </span>
            )}
          </span>
        </li>
      ))}
    </ul>
  );
}

/** Shown on a case only when its location should be checked. */
export function CaseLocationSignals({ complaintId, token, onUnauthorized }: Props & { complaintId: string }) {
  const [signals, setSignals] = useState<Signal[]>([]);
  useEffect(() => {
    let active = true;
    apiFetch<{ signals: Signal[] }>(`/staff/complaints/${complaintId}/location-signals`, { token, onUnauthorized })
      .then((res) => active && setSignals(res.signals))
      .catch(() => active && setSignals([]));
    return () => {
      active = false;
    };
  }, [complaintId, token, onUnauthorized]);

  if (signals.length === 0) return null;
  return (
    <section className="rounded-control border border-warn/40 bg-white p-4">
      <SectionTitle>Check the location</SectionTitle>
      <SignalList signals={signals} />
      <p className="mt-3 text-[13px] leading-5 text-iron">
        This is a hint, not proof. Ask the citizen before you decide anything.
      </p>
    </section>
  );
}

/** Every recent complaint whose location looks wrong, for supervisors. */
export function FlaggedLocations({ token, onUnauthorized }: Props) {
  const [items, setItems] = useState<FlaggedLocation[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    apiFetch<{ items: FlaggedLocation[] }>("/staff/location-signals", { token, onUnauthorized })
      .then((res) => {
        if (!active) return;
        setItems(res.items);
        setFailed(false);
      })
      .catch(() => active && setFailed(true));
    return () => {
      active = false;
    };
  }, [token, onUnauthorized, attempt]);

  return (
    <section id="locations" className="scroll-mt-24">
      <SectionTitle>Locations to check</SectionTitle>
      <p className="mt-1.5 max-w-[75ch] text-[14px] leading-6 text-iron">
        Last 30 days: the same place again and again, many talukas in one day, photos from outside
        the district, or text that names no place. No complaint is rejected for this.
      </p>
      {failed ? (
        <div className="mt-3">
          <Notice tone="error" onRetry={() => setAttempt((n) => n + 1)}>
            We could not check the locations.
          </Notice>
        </div>
      ) : items === null ? (
        <div role="status" aria-label="Checking locations" className="skeleton mt-3 h-14" />
      ) : items.length === 0 ? (
        <p className="mt-3 text-[15px]">Nothing looks wrong.</p>
      ) : (
        <ul className="mt-3 divide-y divide-brand-100 border-y border-brand-100">
          {items.slice(0, 20).map((item) => (
            <li key={item.complaint_id} className="py-3.5">
              <Link href={`/dashboard/complaints/${item.complaint_id}`} className="text-link font-semibold">
                {item.complaint_id}
              </Link>
              <span className="ml-3 text-[14px] text-iron">
                {shortCategory(item.category_label)}, “{item.location}”, {formatDate(item.created_at)}
              </span>
              <SignalList signals={item.signals} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
