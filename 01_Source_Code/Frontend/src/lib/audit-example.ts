/* Made-up records for the audit page until the server can answer it. The shape is what the page
   needs from the server; the action names are the ones already written to audit_logs. */

export type AuditActor = "user" | "system" | "ai_system";

export interface AuditRecord {
  id: string;
  created_at: string;
  actor_type: AuditActor;
  /** Role or part of the system. Never a citizen's name or number. */
  actor: string;
  action: string;
  complaint_id: string | null;
  sensitive: boolean;
}

export const AUDIT_ACTION: Record<string, string> = {
  complaint_assigned: "Case given to an officer",
  complaint_escalation_advanced: "Moved up after a missed deadline",
  complaint_reopened: "Reopened after the citizen disagreed",
  complaint_area_set: "Area of the case corrected",
  collector_sign_off_recorded: "Collector signed off",
  senior_instruction_given: "Instruction given",
  human_help_case_taken: "Taken from the help queue",
  resolution_confirmed: "Citizen confirmed the fix",
  policy_evaluated: "Rules checked",
  ai_triage_executed: "AI read the complaint",
  staff_assignment_revoked: "Staff posting ended",
};

const record = (
  id: number,
  time: string,
  actor_type: AuditActor,
  actor: string,
  action: string,
  complaint: number | null,
  sensitive = false,
): AuditRecord => ({
  id: `example-${id}`,
  created_at: `2026-12-30T${time}:00+05:30`,
  actor_type,
  actor,
  action,
  complaint_id: complaint === null ? null : `EXAMPLE-${complaint}`,
  sensitive,
});

export const EXAMPLE_AUDIT: AuditRecord[] = [
  record(1, "17:40", "user", "Collector", "collector_sign_off_recorded", 4, true),
  record(2, "16:55", "user", "Authority head", "human_help_case_taken", 2),
  record(3, "16:10", "system", "Deadline check", "complaint_escalation_advanced", 2),
  record(4, "15:30", "user", "Collector", "senior_instruction_given", 1),
  record(5, "14:05", "user", "Local supervisor", "complaint_area_set", 3),
  record(6, "13:20", "user", "Citizen", "complaint_reopened", 1),
  record(7, "12:45", "user", "Local supervisor", "complaint_assigned", 3),
  record(8, "12:44", "system", "Rules", "policy_evaluated", 3),
  record(9, "12:43", "ai_system", "Intake agent", "ai_triage_executed", 3),
  record(10, "11:15", "user", "Administrator", "staff_assignment_revoked", null),
  record(11, "10:30", "user", "Citizen", "resolution_confirmed", 5),
];
