"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch, ApiError } from "@/lib/api";

interface NearbyIssueAggregate {
  area_label: string;
  category_label: string;
  public_status: string;
  issue_count: number;
  reporting_period: string;
  note: string;
}

interface NearbyIssuesResponse {
  min_aggregation_threshold: number;
  gis_map_enabled: boolean;
  disabled_reason: string | null;
  items: NearbyIssueAggregate[];
}

export default function ExploreNearbyIssuesPage() {
  const [data, setData] = useState<NearbyIssuesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [areaFilter, setAreaFilter] = useState("");

  useEffect(() => {
    apiFetch<NearbyIssuesResponse>("/public/nearby-issues")
      .then((res) => {
        setData(res);
        setError(null);
      })
      .catch((err) => {
        setError(err instanceof ApiError ? err.message : "Could not load public civic issues.");
      });
  }, []);

  const filtered = (data?.items ?? []).filter((item) =>
    areaFilter.trim()
      ? item.area_label.toLowerCase().includes(areaFilter.trim().toLowerCase()) ||
        item.category_label.toLowerCase().includes(areaFilter.trim().toLowerCase())
      : true,
  );

  return (
    <div className="min-h-[100dvh] bg-white text-ink">
      <header className="border-b border-brand-100 bg-white">
        <div className="page-width flex flex-wrap items-center justify-between gap-4 py-4">
          <Link href="/" className="text-2xl font-bold tracking-tight">
            TakrarSetu
          </Link>
          <div className="flex flex-wrap gap-3">
            <Link href="/track/community" className="btn btn-ghost">
              Civic community
            </Link>
            <Link href="/track/new" className="btn btn-primary">
              Report a problem
            </Link>
            <Link href="/track" className="btn btn-ghost">
              My complaints
            </Link>
          </div>
        </div>
      </header>

      <main className="page-width py-10">
        <h1 className="text-3xl font-bold tracking-tight">Nearby Civic Issues (Privacy-Safe)</h1>
        <p className="mt-2 max-w-[70ch] text-[17px] text-iron">
          Aggregated, non-sensitive civic issue summaries by broad area. Sensitive cases, exact
          addresses, coordinates, and citizen identities are strictly excluded.
        </p>

        {data && !data.gis_map_enabled && (
          <div className="mt-4 rounded border border-brand-100 bg-brand-50/50 p-4 text-[15px] text-iron">
            GIS map view is disabled because verified ward/taluka polygon boundaries are not
            configured. Showing privacy-protected area aggregates (minimum{" "}
            {data.min_aggregation_threshold} reports per group).
          </div>
        )}

        <div className="mt-6 max-w-md">
          <input
            type="text"
            value={areaFilter}
            onChange={(e) => setAreaFilter(e.target.value)}
            placeholder="Filter by area or category…"
            className="input text-[16px]"
          />
        </div>

        {error && (
          <div className="mt-6 rounded border border-red-200 bg-red-50 p-4 text-red-800">
            {error}
          </div>
        )}

        {!data && !error && <p className="mt-6 text-[17px] text-iron">Loading public issues…</p>}

        {data && filtered.length === 0 && (
          <div className="mt-6 rounded border border-brand-100 p-6 text-[16px] text-iron">
            {data.disabled_reason || "No aggregated civic issue groups match your filter."}
          </div>
        )}

        {filtered.length > 0 && (
          <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {filtered.map((item, idx) => (
              <article
                key={`${item.area_label}-${item.category_label}-${idx}`}
                className="rounded border border-brand-100 p-5"
              >
                <div className="text-[13px] font-semibold uppercase tracking-wide text-brand-700">
                  {item.area_label} · {item.reporting_period}
                </div>
                <h2 className="mt-1 text-[19px] font-bold">{item.category_label}</h2>
                <p className="mt-2 text-[15px] text-iron">
                  Status: <span className="font-semibold text-ink">{item.public_status}</span> ·{" "}
                  <span className="font-semibold text-ink">{item.issue_count}</span> reports
                </p>
                <p className="mt-2 text-[13px] text-iron">{item.note}</p>
              </article>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
