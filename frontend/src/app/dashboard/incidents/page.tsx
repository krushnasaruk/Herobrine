"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { IncidentGroupingExample } from "@/components/IncidentGroupingExample";
import { MasterSelect } from "@/components/MasterSelect";
import { RiskBadge, StatusBadge } from "@/components/StatusBadge";
import { Disclosure, Facts, Field, ListSkeleton, Notice, PillGroup, SectionTitle } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, humanize, plural, shortCategory } from "@/lib/format";
import { percent } from "@/lib/grouping-example";
import { useMasterLists } from "@/lib/masterLists";
import { IncidentRecord } from "@/lib/types";

interface IncidentMemberItem {
  complaint_id: string;
  originating_channel: string;
  masked_user_ref: string;
  category_label: string;
  location: string;
  status: string;
  relationship_type: string;
  similarity_score: number | null;
}

interface IncidentRiskSummary {
  incident_id: string;
  linked_complaint_count: number;
  recent_24h_count: number;
  recent_7d_count: number;
  overdue_linked_complaints: number;
  sensitive_case_involved: boolean;
  spike_detected: boolean;
  recurrence_risk: string;
  summary: string;
  recurrence: {
    window_days: number;
    areas: string[];
    episodes: {
      reference: string;
      complaint_ids: string[];
      first_reported_at: string;
      repair_verified_at: string | null;
    }[];
    inspection_supported: boolean;
    hypotheses: string[];
    uncertainty: string[];
  };
}

const TABS = [
  ["incidents", "Incidents"],
  ["example", "How AI groups them"],
] as const;

export default function IncidentsPage() {
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("incidents");
  const { session, logout, eventSeq } = useAuth();
  const [incidents, setIncidents] = useState<IncidentRecord[] | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [members, setMembers] = useState<IncidentMemberItem[] | null>(null);
  const [risk, setRisk] = useState<IncidentRiskSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const { categories, categoryName } = useMasterLists();
  const shownId = useRef<string | null>(null);

  const [newTitle, setNewTitle] = useState("");
  const [newCategory, setNewCategory] = useState("");
  const [newJurisdiction, setNewJurisdiction] = useState("Nanded District");
  const [newLocality, setNewLocality] = useState("");
  const [newInitialComplaintId, setNewInitialComplaintId] = useState("");
  const [linkComplaintId, setLinkComplaintId] = useState("");
  const [linkReason, setLinkReason] = useState("Same problem in the same place.");

  const loadIncidents = useCallback(async () => {
    if (!session?.accessToken) return;
    try {
      const res = await apiFetch<{ items: IncidentRecord[] }>("/incidents?limit=50", {
        onCached: (previous) => setIncidents(previous.items),
        token: session.accessToken,
        onUnauthorized: logout,
      });
      setIncidents(res.items);
      setError(null);
      if (res.items.length > 0) {
        setSelectedId((prev) => prev || res.items[0].incident_id);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not load the incidents. Please try again.");
    }
  }, [session?.accessToken, logout]);

  const loadIncidentDetail = useCallback(
    async (incId: string) => {
      if (!session?.accessToken) return;
      try {
        const [memRes, riskRes] = await Promise.all([
          apiFetch<{ items: IncidentMemberItem[] }>(`/incidents/${incId}/complaints`, {
            onCached: (previous) => setMembers(previous.items),
            token: session.accessToken,
            onUnauthorized: logout,
          }),
          apiFetch<IncidentRiskSummary>(`/incidents/${incId}/risk`, {
            onCached: setRisk,
            token: session.accessToken,
            onUnauthorized: logout,
          }),
        ]);
        if (shownId.current !== incId) return;
        setMembers(memRes.items);
        setRisk(riskRes);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "We could not load this incident. Please try again.");
      }
    },
    [session?.accessToken, logout],
  );

  useEffect(() => {
    void loadIncidents();
  }, [loadIncidents, eventSeq]);

  useEffect(() => {
    shownId.current = selectedId;
    setMembers(null);
    setRisk(null);
    if (selectedId) void loadIncidentDetail(selectedId);
  }, [selectedId, loadIncidentDetail]);

  const createIncident = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!session?.accessToken || submitting) return;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      const initId = newInitialComplaintId.trim().toUpperCase();
      const created = await apiFetch<IncidentRecord>("/incidents", {
        method: "POST",
        token: session.accessToken,
        body: {
          title: newTitle.trim(),
          category_code: newCategory,
          jurisdiction: newJurisdiction.trim(),
          locality: newLocality.trim() || null,
          ...(initId ? { initial_complaint_id: initId } : {}),
        },
        onUnauthorized: logout,
      });
      setNewTitle("");
      setNewInitialComplaintId("");
      setCreating(false);
      setNotice(`${created.incident_reference} was made.`);
      setSelectedId(created.incident_id);
      await loadIncidents();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The incident was not made. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  const linkComplaint = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!session?.accessToken || !selectedId || submitting) return;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      await apiFetch(`/incidents/${selectedId}/complaints`, {
        method: "POST",
        token: session.accessToken,
        body: {
          complaint_id: linkComplaintId.trim().toUpperCase(),
          relationship_type: "duplicate",
          linking_reason: linkReason,
        },
        onUnauthorized: logout,
      });
      setLinkComplaintId("");
      setNotice("The complaint was added. It keeps its own number and history.");
      await loadIncidents();
      await loadIncidentDetail(selectedId);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The complaint was not added. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  const selected = incidents?.find((inc) => inc.incident_id === selectedId);

  return (
    <AppShell
      allowedRoles={["officer", "supervisor", "admin"]}
      title="Incidents"
      subtitle="One incident groups complaints about the same problem. Every citizen keeps their own complaint and number."
      action={
        <button
          type="button"
          aria-expanded={creating}
          aria-controls="new-incident"
          onClick={() => {
            setTab("incidents");
            setCreating((prev) => !prev);
          }}
          className={`btn ${creating ? "btn-ghost" : "btn-primary"}`}
        >
          {creating ? "Cancel" : "New incident"}
        </button>
      }
      lead={
        creating && tab === "incidents" && (
          <form
            id="new-incident"
            onSubmit={createIncident}
            className="grid items-end gap-5 panel md:grid-cols-2 lg:grid-cols-3"
          >
            <Field id="newTitle" label="Name" hint="For example: Water leak, Shivaji Nagar">
              <input
                id="newTitle"
                type="text"
                required
                minLength={5}
                autoFocus
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
                className="input"
              />
            </Field>
            <Field id="newCategory" label="Type of problem">
              <MasterSelect
                id="newCategory"
                required
                empty="Choose a type"
                options={categories.map((c) => [c.category_code, shortCategory(c.category_name)])}
                value={newCategory}
                onChange={setNewCategory}
              />
            </Field>
            <Field
              id="newComplaint"
              label={session?.role === "admin" ? "First complaint (optional)" : "First complaint"}
              hint="Its number, for example HF-2026-1A2B3C4D"
            >
              <input
                id="newComplaint"
                type="text"
                required={session?.role !== "admin"}
                value={newInitialComplaintId}
                onChange={(e) => setNewInitialComplaintId(e.target.value)}
                className="input uppercase"
              />
            </Field>
            <Field id="newArea" label="Area">
              <input
                id="newArea"
                type="text"
                required
                minLength={2}
                value={newJurisdiction}
                onChange={(e) => setNewJurisdiction(e.target.value)}
                className="input"
              />
            </Field>
            <Field id="newLocality" label="Place (optional)">
              <input
                id="newLocality"
                type="text"
                value={newLocality}
                onChange={(e) => setNewLocality(e.target.value)}
                className="input"
              />
            </Field>
            <button type="submit" disabled={submitting} className="btn btn-primary justify-self-start">
              {submitting ? "Saving" : "Make incident"}
            </button>
          </form>
        )
      }
    >
      <div className="flex">
        <PillGroup label="View" options={TABS} value={tab} onChange={setTab} />
      </div>

      {tab === "example" ? (
        <IncidentGroupingExample />
      ) : (
        <>
          {error && (
            <Notice tone="error" onRetry={incidents ? undefined : () => void loadIncidents()}>
              {error}
            </Notice>
          )}
          {notice && <Notice tone="success">{notice}</Notice>}

          {!incidents ? (
            !error && <ListSkeleton label="Loading incidents" />
          ) : incidents.length === 0 ? (
            <section className="max-w-[60ch]">
              <h2 className="text-[20px] leading-7 font-semibold tracking-[-0.02em]">No incidents yet</h2>
              <p className="mt-3 text-[16px] leading-6 text-iron">
                When citizens report the same leak or outage, their complaints are grouped here by
                themselves. You can also make a group with New incident.
              </p>
              <button type="button" onClick={() => setTab("example")} className="btn btn-ghost mt-5">
                See an example
              </button>
            </section>
          ) : (
            <div className="grid grid-cols-[minmax(0,1fr)] gap-x-14 gap-y-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
              <ul aria-label="Incidents" className="divide-y divide-brand-100 self-start border-y border-brand-100">
                {incidents.map((inc) => {
                  const current = inc.incident_id === selectedId;
                  return (
                    <li key={inc.incident_id}>
                      <button
                        type="button"
                        aria-pressed={current}
                        onClick={() => setSelectedId(inc.incident_id)}
                        className={`w-full cursor-pointer border-l-[3px] px-5 py-4 text-left text-[14px] leading-6 ${
                          current ? "border-brand bg-brand-pale" : "border-transparent hover:bg-surface"
                        }`}
                      >
                        <span className="block text-[16px] font-semibold">{inc.title}</span>
                        <span className="block text-iron">
                          {plural(inc.complaint_count, "complaint")}, {inc.locality || inc.jurisdiction}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>

              {selected && (
                <section aria-label={selected.title} className="space-y-9">
                  <div>
                    <h2 className="text-[24px] leading-8 font-semibold tracking-[-0.02em]">{selected.title}</h2>
                    <p className="mt-1.5 text-[15px] text-iron">
                      {selected.incident_reference}, {categoryName(selected.category_code)},{" "}
                      {humanize(selected.status).toLowerCase()}, first report{" "}
                      {formatDate(selected.first_reported_at)}
                    </p>
                    {risk && (
                      <>
                        <div className="mt-6">
                          <Facts
                            items={[
                              ["New in 24 hours", risk.recent_24h_count],
                              ["New in 7 days", risk.recent_7d_count],
                              ["Overdue", risk.overdue_linked_complaints],
                              ["Chance it comes back", <RiskBadge key="r" value={risk.recurrence_risk} />],
                            ]}
                          />
                        </div>
                        {risk.spike_detected && (
                          <p className="mt-4 text-[15px] font-semibold">
                            Many reports arrived in a short time. Send someone to check the place.
                          </p>
                        )}
                        <div className="mt-6 max-w-[70ch] space-y-4 text-[15px] leading-6">
                          {risk.recurrence.episodes.length > 0 && (
                            <div>
                              <h3 className="font-semibold">
                                Same type of problem in {risk.recurrence.areas.join(", ")}, last{" "}
                                {risk.recurrence.window_days} days
                              </h3>
                              <ul className="mt-1 list-disc space-y-1 pl-5">
                                {risk.recurrence.episodes.map((episode) => (
                                  <li key={episode.reference}>
                                    {episode.reference}, reported {formatDate(episode.first_reported_at)},{" "}
                                    {episode.repair_verified_at
                                      ? `repair confirmed ${formatDate(episode.repair_verified_at)}`
                                      : "repair not confirmed"}
                                    {episode.complaint_ids.some((id) => id !== episode.reference) &&
                                      ` (${episode.complaint_ids.join(", ")})`}
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}
                          {risk.recurrence.hypotheses.length > 0 && (
                            <div>
                              <h3 className="font-semibold">Possible explanations to check</h3>
                              <ul className="mt-1 list-disc space-y-1 pl-5">
                                {risk.recurrence.hypotheses.map((item) => (
                                  <li key={item}>{item}</li>
                                ))}
                              </ul>
                            </div>
                          )}
                          {risk.recurrence.inspection_supported && (
                            <p className="font-semibold">
                              The confirmed repair history supports asking for an inspection. Nothing has
                              been assigned.
                            </p>
                          )}
                          {risk.recurrence.uncertainty.length > 0 && (
                            <Disclosure title="What is uncertain">
                              <ul className="list-disc space-y-1 pl-5">
                                {risk.recurrence.uncertainty.map((item) => (
                                  <li key={item}>{item}</li>
                                ))}
                              </ul>
                            </Disclosure>
                          )}
                        </div>
                      </>
                    )}
                  </div>

                  <div>
                    <SectionTitle>Complaints in it</SectionTitle>
                    {!members ? (
                      <div className="mt-4">
                        <ListSkeleton rows={3} label="Loading complaints" />
                      </div>
                    ) : members.length === 0 ? (
                      <p className="mt-3 text-[15px] text-iron">None yet. Add the first one below.</p>
                    ) : (
                      <div className="mt-3 overflow-x-auto" tabIndex={0} role="region" aria-label="Complaints in this incident">
                        <table className="data-table min-w-[720px]">
                          <thead>
                            <tr>
                              <th scope="col">Complaint</th>
                              <th scope="col">Place</th>
                              <th scope="col">Match</th>
                              <th scope="col">Citizen</th>
                              <th scope="col">Status</th>
                            </tr>
                          </thead>
                          <tbody>
                            {members.map((m) => (
                              <tr key={m.complaint_id}>
                                <td>
                                  <Link
                                    href={`/dashboard/complaints/${m.complaint_id}`}
                                    className="text-link font-semibold tabular-nums"
                                  >
                                    {m.complaint_id}
                                  </Link>
                                  <div className="text-iron">{m.relationship_type === "primary" ? "First report" : humanize(m.relationship_type)}</div>
                                </td>
                                <td>{m.location}</td>
                                <td className="tabular-nums">
                                  {m.relationship_type === "primary" || m.similarity_score === null
                                    ? "-"
                                    : percent(m.similarity_score)}
                                </td>
                                <td>{m.masked_user_ref}</td>
                                <td>
                                  <StatusBadge value={m.status} />
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                    <div className="mt-6 border-y border-brand-200">
                      <Disclosure title="Add a complaint">
                        <form
                          onSubmit={linkComplaint}
                          className="grid items-end gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)_auto]"
                        >
                          <Field id="linkId" label="Complaint number">
                            <input
                              id="linkId"
                              type="text"
                              required
                              value={linkComplaintId}
                              onChange={(e) => setLinkComplaintId(e.target.value)}
                              className="input uppercase"
                            />
                          </Field>
                          <Field id="linkReason" label="Why it belongs here">
                            <input
                              id="linkReason"
                              type="text"
                              required
                              minLength={5}
                              value={linkReason}
                              onChange={(e) => setLinkReason(e.target.value)}
                              className="input"
                            />
                          </Field>
                          <button type="submit" disabled={submitting} className="btn btn-primary">
                            Add
                          </button>
                        </form>
                      </Disclosure>
                    </div>
                  </div>
                </section>
              )}
            </div>
          )}
        </>
      )}
    </AppShell>
  );
}
