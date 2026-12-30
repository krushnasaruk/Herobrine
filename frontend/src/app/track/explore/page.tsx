"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { PublicFrame } from "@/components/PublicFrame";
import { Notice } from "@/components/ui";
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
    <PublicFrame
      title="Local issues"
      subtitle="How many problems people reported near you, by broad area. Confidential cases, exact addresses and names are never shown."
      nav={
        <nav aria-label="Main" className="flex flex-wrap gap-0.5">
          <Link href="/track" className="pill">
            My complaints
          </Link>
          <Link href="/track/community" className="pill">
            Civic community
          </Link>
          <Link href="/track/new" className="pill">
            Report a problem
          </Link>
        </nav>
      }
    >        {data && !data.gis_map_enabled && (
          <div className="max-w-[75ch] text-[14px] leading-6 text-iron">
            GIS map view is disabled because verified ward/taluka polygon boundaries are not
            configured. Showing privacy-protected area aggregates (minimum{" "}
            {data.min_aggregation_threshold} reports per group).
          </div>
        )}

        <div className="max-w-md">
          <input
            type="search"
            aria-label="Filter by area or category"
            value={areaFilter}
            onChange={(e) => setAreaFilter(e.target.value)}
            placeholder="Filter by area or category…"
            className="input text-[16px]"
          />
        </div>

        {error && (
          <Notice tone="error">{error}</Notice>
        )}

        {!data && !error && <p className="text-[16px] text-iron">Loading public issues…</p>}

        {data && filtered.length === 0 && (
          <div className="text-[16px] leading-6 text-iron">
            {data.disabled_reason || "No aggregated civic issue groups match your filter."}
          </div>
        )}

        {filtered.length > 0 && (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {filtered.map((item, idx) => (
              <article
                key={`${item.area_label}-${item.category_label}-${idx}`}
                className="panel"
              >
                <div className="text-[13px] text-iron">
                  {item.area_label} · {item.reporting_period}
                </div>
                <h2 className="mt-1 text-[17px] font-semibold tracking-[-0.015em]">{item.category_label}</h2>
                <p className="mt-2 text-[15px] text-iron">
                  Status: <span className="font-semibold text-ink">{item.public_status}</span> ·{" "}
                  <span className="font-semibold text-ink">{item.issue_count}</span> reports
                </p>
                <p className="mt-2 text-[13px] text-iron">{item.note}</p>
              </article>
            ))}
          </div>
        )}
    </PublicFrame>
  );
}
