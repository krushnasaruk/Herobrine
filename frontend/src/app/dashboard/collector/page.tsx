"use client";

import { useEffect, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Notice } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";

// Marker centers on the original 800 × 981 map. These are taluka markers, not complaint coordinates.
const TALUKAS = [
  ["ardhapur", "Ardhapur", 273, 445],
  ["bhokar", "Bhokar", 407, 480],
  ["biloli", "Biloli", 404, 706],
  ["degloor", "Degloor", 319, 841],
  ["dharmabad", "Dharmabad", 452, 625],
  ["hadgaon", "Hadgaon", 363, 377],
  ["himayatnagar", "Himayatnagar", 493, 389],
  ["kandhar", "Kandhar", 203, 674],
  ["kinwat", "Kinwat", 672, 212],
  ["loha", "Loha", 135, 594],
  ["mahur", "Mahur", 573, 162],
  ["mudkhed", "Mudkhed", 304, 502],
  ["mukhed", "Mukhed", 269, 783],
  ["naigaon", "Naigaon", 324, 645],
  ["nanded", "Nanded", 194, 486],
  ["umri", "Umri", 376, 567],
] as const;

interface ComplaintMap {
  counts: Record<string, number>;
  without_taluka: number;
}

function NandedMap({ token, logout }: { token: string; logout: () => void }) {
  const [data, setData] = useState<ComplaintMap | null>(null);
  const [mapUrl, setMapUrl] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let imageUrl: string | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const options = { token, signal: controller.signal, onUnauthorized: logout };

    async function load() {
      try {
        const result = await apiFetch<ComplaintMap>("/collector/nanded/complaint-map", options);
        if (controller.signal.aborted) return;
        if (!imageUrl) {
          const image = await apiFetch<Blob>("/collector/nanded/tehsil-map.jpg", {
            ...options, responseType: "blob",
          });
          if (controller.signal.aborted) return;
          imageUrl = URL.createObjectURL(image);
          setMapUrl(imageUrl);
        }
        setData(result);
        setError("");
      } catch (err) {
        if (controller.signal.aborted) return;
        setData(null);
        setError(err instanceof ApiError ? err.message : "Could not load the complaint map.");
      }
      if (!controller.signal.aborted) timer = setTimeout(() => void load(), 20_000);
    }

    void load();
    return () => {
      controller.abort();
      clearTimeout(timer);
      if (imageUrl) URL.revokeObjectURL(imageUrl);
    };
  }, [token, logout, refresh]);

  const countFor = (slug: string) => data?.counts[`tal-${slug}`] ?? 0;
  const withComplaints = TALUKAS.filter(([slug]) => countFor(slug) > 0);

  return (
    <>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-4">
        <p className="text-iron">Each dot marks a taluka with submitted complaints.</p>
        <button type="button" className="btn btn-ghost" onClick={() => {
          setMapUrl(null);
          setData(null);
          setError("");
          setRefresh((value) => value + 1);
        }}>Refresh</button>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {!data && !error && <p role="status">Loading complaint map…</p>}
      {data && mapUrl && (
        <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,620px)_minmax(0,1fr)]">
          <figure className="relative overflow-hidden rounded-control border border-brand-100">
            <Image src={mapUrl} alt="Nanded district map showing its taluka boundaries" unoptimized
              width={800} height={981} className="block h-auto w-full" />
            {withComplaints.map(([slug, name, x, y]) => (
              <span key={slug} title={`${name}: ${countFor(slug)} complaints`} aria-hidden="true"
                className="absolute size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-blue-700 shadow-sm sm:size-4"
                style={{ left: `${x / 8}%`, top: `${y / 9.81}%` }} />
            ))}
          </figure>
          <section aria-labelledby="taluka-totals">
            <h2 id="taluka-totals" className="mb-3 text-xl font-semibold">Complaints by taluka</h2>
            {withComplaints.length === 0 ? <p>No complaints are mapped to a taluka yet.</p> : (
              <ul className="divide-y divide-brand-100">
                {withComplaints.map(([slug, name]) => (
                  <li key={slug} className="flex justify-between gap-3 py-2">
                    <span>{name}</span><span className="tabular-nums">{countFor(slug)}</span>
                  </li>
                ))}
              </ul>
            )}
            {data.without_taluka > 0 && (
              <p className="mt-4 text-iron">Nanded complaints without a mapped taluka: {data.without_taluka}</p>
            )}
          </section>
        </div>
      )}
    </>
  );
}

export default function CollectorMapPage() {
  const { session, ready, logout } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (ready && !session) router.replace("/login");
  }, [ready, session, router]);

  if (!ready || !session) return null;
  if (session.role !== "collector") {
    return <main className="mx-auto max-w-4xl p-6">
      <Notice tone="error">This map is available to the Nanded Collector.</Notice>
      <Link className="text-link" href={session.role === "student" ? "/track" : "/dashboard"}>Go back</Link>
    </main>;
  }
  return (
    <main className="mx-auto max-w-6xl px-4 py-8 sm:px-8">
      <div className="mb-4 flex items-center justify-between gap-4">
        <h1 className="text-3xl font-semibold">Nanded complaint map</h1>
        <button type="button" className="btn btn-ghost" onClick={logout}>Sign out</button>
      </div>
      <NandedMap key={session.accessToken} token={session.accessToken} logout={logout} />
    </main>
  );
}
