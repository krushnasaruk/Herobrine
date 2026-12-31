"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { CaseList, CasePanel, useCaseDesk, type DeskCase, type TeamMember } from "@/components/CaseDesk";
import { KpiRow, KpiSkeleton, ListSkeleton, Notice, Panel } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useMasterLists } from "@/lib/masterLists";

interface Team {
  scope: string;
  totals: { open: number; late: number; raised: number; check: number };
  people: TeamMember[];
  came_up: DeskCase[];
  unassigned: DeskCase[];
  help_queue: DeskCase[];
  sensitive: DeskCase[];
}

const LEVEL_NAME: Record<TeamMember["role"], string> = {
  local_officer: "Local officer",
  local_supervisor: "Local supervisor",
  authority_head: "Authority head",
};

const DUTY: Partial<Record<string, string>> = {
  supervisor: "You give cases to officers, watch their deadlines and act on cases that missed the first one.",
  authority_head: "You watch supervisors and officers, act on cases that missed two deadlines and take cases nobody solved.",
  collector: "You watch every level, give instructions and sign off sensitive cases. You do not change cases yourself.",
};

export default function TeamPage() {
  const { session, logout, eventSeq } = useAuth();
  const token = session?.accessToken;
  const role = session?.role;
  const { departmentName } = useMasterLists();
  const [team, setTeam] = useState<Team | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    try {
      setTeam(await apiFetch<Team>("/staff/team", { token, onUnauthorized: logout, onCached: setTeam }));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not load your team. Please try again.");
    }
  }, [token, logout]);

  useEffect(() => {
    void load();
  }, [load, eventSeq]);

  const desk = useCaseDesk(load);
  const collector = role === "collector";

  return (
    <AppShell
      allowedRoles={["supervisor", "authority_head", "collector"]}
      title="Team"
      subtitle={team && role ? `${team.scope}. ${DUTY[role] ?? ""}` : "The people below you and their cases."}
    >
      {error && (
        <Notice tone="error" onRetry={() => void load()}>
          {error}
        </Notice>
      )}
      {!team ? (
        !error && (
          <>
            <KpiSkeleton count={4} />
            <ListSkeleton rows={6} label="Loading team" />
          </>
        )
      ) : (
        <>
          <KpiRow
            label="Work below you"
            items={[
              { label: "Open now", value: team.totals.open, note: "All open cases in your area" },
              { label: "Late", value: team.totals.late, note: "Open past the deadline", alarm: team.totals.late > 0 },
              { label: "Moved up", value: team.totals.raised, note: "Missed a deadline or were disputed" },
              { label: "To check", value: team.totals.check, note: "An officer reported a fix, a supervisor checks it" },
            ]}
          />

          {role !== "supervisor" && (
            <CaseList
              title="Human help queue"
              note={
                collector
                  ? "Every level missed its deadline. An authority head has to take these."
                  : "Every level missed its deadline and nobody is responsible. Take a case to become responsible."
              }
              empty="No case is waiting for help."
              items={team.help_queue}
              desk={desk}
            />
          )}
          {!collector && (
            <CaseList
              title="Moved up to you"
              note="The level below missed the deadline. You are responsible now."
              empty="Nothing has moved up to you."
              items={team.came_up}
              desk={desk}
            />
          )}
          {collector && (
            <CaseList
              title="Sensitive cases"
              note="Record whether you agree with how they are handled."
              empty="No sensitive case is open."
              items={team.sensitive}
              desk={desk}
            />
          )}
          {!collector && (
            <CaseList
              title="Without an officer"
              empty="Every case has an officer."
              items={team.unassigned}
              desk={desk}
            />
          )}

          <CasePanel desk={desk} people={team.people} />

          <Panel title="People below you" note="Late work first">
            {team.people.length === 0 ? (
              <p className="text-[15px] text-iron">Nobody below you has an account yet. Add people under Staff accounts.</p>
            ) : (
              <div className="max-h-[560px] overflow-auto" tabIndex={0} role="region" aria-label="People below you">
                <table className="data-table min-w-[720px]">
                  <thead>
                    <tr>
                      <th scope="col">Name</th>
                      <th scope="col">Level</th>
                      <th scope="col">Area or department</th>
                      <th scope="col">Open</th>
                      <th scope="col">Late</th>
                      <th scope="col">Moved up</th>
                      <th scope="col">To check</th>
                    </tr>
                  </thead>
                  <tbody className="tabular-nums">
                    {team.people.map((person) => (
                      <tr key={person.actor_id}>
                        <th scope="row">
                          {person.name}
                          <span className="block text-[13px] font-normal text-iron">{person.actor_id}</span>
                        </th>
                        <td>{LEVEL_NAME[person.role]}</td>
                        <td>
                          {[
                            person.areas.length > 2
                              ? `${person.areas[0]} and ${person.areas.length - 1} more`
                              : person.areas.join(", "),
                            departmentName(person.department_code),
                          ]
                            .filter(Boolean)
                            .join(", ") || "Whole area"}
                        </td>
                        <td>{person.open}</td>
                        <td className={person.late ? "font-semibold text-danger" : ""}>{person.late}</td>
                        <td>{person.raised}</td>
                        <td>{person.check}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </>
      )}
    </AppShell>
  );
}
