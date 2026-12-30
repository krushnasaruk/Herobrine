"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Field, Notice, SectionTitle } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { formatDateTime } from "@/lib/format";

interface HierarchyUnit {
  id: string;
  unit_type: string;
  unit_code: string;
  name: string;
}

interface HierarchyOffice {
  id: string;
  office_code: string;
  office_name: string;
  office_type: string;
  administrative_unit_id: string;
}

interface StaffAssignmentItem {
  id: string;
  user_actor_id: string;
  canonical_role: string;
  office_id: string;
  jurisdiction_unit_id: string;
  department_id: string | null;
  is_active: boolean;
  effective_from: string;
  effective_to: string | null;
  notes: string | null;
}

const ASSIGNABLE_ROLES = [
  ["local_officer", "Local officer"],
  ["local_supervisor", "Local supervisor"],
  ["authority_head", "Authority head"],
  ["collector", "District collector"],
  ["system_admin", "System admin"],
] as const;

/** Technical System Admin control for provisioning and revoking scoped staff postings. */
export function StaffAssignmentsPanel({
  token,
  onUnauthorized,
}: {
  token: string;
  onUnauthorized: () => void;
}) {
  const [units, setUnits] = useState<HierarchyUnit[]>([]);
  const [offices, setOffices] = useState<HierarchyOffice[]>([]);
  const [assignments, setAssignments] = useState<StaffAssignmentItem[]>([]);
  const [actorId, setActorId] = useState("");
  const [role, setRole] = useState<string>("local_officer");
  const [officeId, setOfficeId] = useState("");
  const [unitId, setUnitId] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "success" | "error"; text: string } | null>(null);

  const load = useCallback(async () => {
    try {
      const [uRes, oRes, aRes] = await Promise.all([
        apiFetch<{ items?: HierarchyUnit[] } | HierarchyUnit[]>("/hierarchy/units", {
          token,
          onUnauthorized,
        }),
        apiFetch<{ items?: HierarchyOffice[] } | HierarchyOffice[]>("/hierarchy/offices", {
          token,
          onUnauthorized,
        }),
        apiFetch<{ items: StaffAssignmentItem[] }>("/hierarchy/assignments", {
          token,
          onUnauthorized,
        }),
      ]);
      const uList = Array.isArray(uRes) ? uRes : (uRes.items ?? []);
      const oList = Array.isArray(oRes) ? oRes : (oRes.items ?? []);
      setUnits(uList);
      setOffices(oList);
      setAssignments(aRes.items ?? []);
      if (!officeId && oList[0]) {
        setOfficeId(oList[0].id);
        setUnitId(oList[0].administrative_unit_id);
      }
    } catch (err) {
      setMessage({
        tone: "error",
        text: err instanceof ApiError ? err.message : "Could not load staff postings.",
      });
    }
  }, [token, onUnauthorized, officeId]);

  useEffect(() => {
    void load();
  }, [load]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy || !actorId.trim() || !officeId || !unitId) return;
    setBusy(true);
    setMessage(null);
    try {
      await apiFetch("/hierarchy/assignments", {
        method: "POST",
        token,
        onUnauthorized,
        body: {
          user_actor_id: actorId.trim(),
          canonical_role: role,
          office_id: officeId,
          jurisdiction_unit_id: unitId,
          notes: notes.trim() || undefined,
        },
      });
      setActorId("");
      setNotes("");
      setMessage({ tone: "success", text: "Staff posting saved." });
      await load();
    } catch (err) {
      setMessage({
        tone: "error",
        text: err instanceof ApiError ? err.message : "Could not save staff posting.",
      });
    } finally {
      setBusy(false);
    }
  };

  const revoke = async (assignmentId: string) => {
    if (busy) return;
    setBusy(true);
    setMessage(null);
    try {
      await apiFetch(`/hierarchy/assignments/${encodeURIComponent(assignmentId)}/revoke`, {
        method: "POST",
        token,
        onUnauthorized,
        body: { reason: "Revoked from administrator hierarchy panel." },
      });
      setMessage({ tone: "success", text: "Staff posting revoked." });
      await load();
    } catch (err) {
      setMessage({
        tone: "error",
        text: err instanceof ApiError ? err.message : "Could not revoke staff posting.",
      });
    } finally {
      setBusy(false);
    }
  };

  const officeById = new Map(offices.map((o) => [o.id, o]));
  const unitById = new Map(units.map((u) => [u.id, u]));

  return (
    <section>
      <SectionTitle>Staff postings and scope</SectionTitle>
      <p className="mt-1.5 max-w-[75ch] text-[15px] leading-6 text-iron">
        Assign or revoke scoped staff roles across Gram Panchayats, talukas, municipal zones, and
        the collectorate. Administrators manage postings only and cannot approve or close complaints.
      </p>

      <form onSubmit={(e) => void submit(e)} className="mt-5 grid gap-4 md:grid-cols-2 lg:grid-cols-4">
        <Field id="staff-actor-id" label="Staff user ID">
          <input
            id="staff-actor-id"
            type="text"
            required
            minLength={2}
            value={actorId}
            onChange={(e) => setActorId(e.target.value)}
            placeholder="e.g. off-aradhapur-1"
            className="input"
          />
        </Field>
        <Field id="staff-canonical-role" label="Canonical role">
          <select
            id="staff-canonical-role"
            value={role}
            onChange={(e) => setRole(e.target.value)}
            className="input"
          >
            {ASSIGNABLE_ROLES.map(([val, label]) => (
              <option key={val} value={val}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        <Field id="staff-office" label="Office">
          <select
            id="staff-office"
            value={officeId}
            onChange={(e) => {
              const nextId = e.target.value;
              setOfficeId(nextId);
              const matched = officeById.get(nextId);
              if (matched) setUnitId(matched.administrative_unit_id);
            }}
            className="input"
          >
            {offices.map((o) => (
              <option key={o.id} value={o.id}>
                {o.office_name} ({o.office_type})
              </option>
            ))}
          </select>
        </Field>
        <Field id="staff-unit" label="Jurisdiction unit">
          <select
            id="staff-unit"
            value={unitId}
            onChange={(e) => setUnitId(e.target.value)}
            className="input"
          >
            {units.map((u) => (
              <option key={u.id} value={u.id}>
                {u.name} ({u.unit_type})
              </option>
            ))}
          </select>
        </Field>
        <div className="md:col-span-2 lg:col-span-3">
          <Field id="staff-notes" label="Notes (optional)">
            <input
              id="staff-notes"
              type="text"
              maxLength={240}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="input"
            />
          </Field>
        </div>
        <div className="flex items-end">
          <button type="submit" disabled={busy || !officeId || !unitId} className="btn btn-primary w-full">
            {busy ? "Saving" : "Assign posting"}
          </button>
        </div>
      </form>

      {message && (
        <div className="mt-4">
          <Notice tone={message.tone}>{message.text}</Notice>
        </div>
      )}

      <div className="mt-6 overflow-x-auto" tabIndex={0} role="region" aria-label="Staff postings">
        <table className="data-table min-w-[680px]">
          <thead>
            <tr>
              <th scope="col">User ID</th>
              <th scope="col">Role</th>
              <th scope="col">Office</th>
              <th scope="col">Jurisdiction</th>
              <th scope="col">Status</th>
              <th scope="col">Effective from</th>
              <th scope="col">Action</th>
            </tr>
          </thead>
          <tbody>
            {assignments.length === 0 ? (
              <tr>
                <td colSpan={7} className="text-iron">
                  No staff postings found.
                </td>
              </tr>
            ) : (
              assignments.map((item) => {
                const office = officeById.get(item.office_id);
                const unit = unitById.get(item.jurisdiction_unit_id);
                return (
                  <tr key={item.id}>
                    <td className="font-medium">{item.user_actor_id}</td>
                    <td>{item.canonical_role}</td>
                    <td>{office ? office.office_name : item.office_id}</td>
                    <td>{unit ? unit.name : item.jurisdiction_unit_id}</td>
                    <td>{item.is_active ? "Active" : "Revoked"}</td>
                    <td className="whitespace-nowrap">{formatDateTime(item.effective_from)}</td>
                    <td>
                      {item.is_active ? (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void revoke(item.id)}
                          className="btn btn-ghost"
                        >
                          Revoke
                        </button>
                      ) : (
                        <span className="text-iron">—</span>
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
