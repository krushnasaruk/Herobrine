"use client";

import React, { useCallback, useRef, useState } from "react";
import { TriangleAlert } from "lucide-react";
import { MasterSelect } from "@/components/MasterSelect";
import { Disclosure, Facts, Field, Notice, Panel, SectionTitle } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate, formatDateTime, humanize, shortCategory, STAFF_STATUS } from "@/lib/format";
import { useMasterLists } from "@/lib/masterLists";
import { LEVELS } from "@/lib/roles";

export interface DeskCase {
  complaint_id: string;
  category_label: string;
  status: string;
  area: string;
  department_code: string | null;
  department_name: string;
  owner_id: string | null;
  level: number;
  due_at: string | null;
  late: boolean;
  sensitive: boolean;
  dispute_count?: number;
  pending_supervisor_review?: boolean;
}

interface Note {
  author_actor_id: string;
  body: string;
  created_at: string;
}

interface CaseDetail extends DeskCase {
  description: string;
  created_at: string;
  urgency: string;
  channel: string;
  steps: Array<{
    level: number;
    trigger_reason: string;
    previous_owner: string | null;
    owner_id: string | null;
    due_at: string | null;
    created_at: string;
  }>;
  instructions: Note[];
  sign_offs: Array<Note & { decision: "agreed" | "concerns" }>;
}

export interface TeamMember {
  actor_id: string;
  name: string;
  role: "local_officer" | "local_supervisor" | "authority_head";
  department_code: string | null;
  areas: string[];
  posted: boolean;
  open: number;
  late: number;
  raised: number;
  check: number;
}

const CHANNELS: Record<string, string> = {
  web: "Website or app",
  telegram: "Telegram",
  whatsapp: "WhatsApp",
  voice: "Phone call",
};
const DECISIONS = { agreed: "Agreed", concerns: "Has concerns" } as const;

/** Opens one case below the caller and runs the actions of the caller's level on it. */
export function useCaseDesk(onChange: () => void) {
  const { session, logout } = useAuth();
  const token = session?.accessToken;
  const ref = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState<CaseDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const show = useCallback(
    async (complaintId: string) => {
      if (!token) return;
      setBusy(true);
      setError(null);
      setDone(null);
      try {
        setOpen(await apiFetch<CaseDetail>(`/district/complaints/${complaintId}`, { token, onUnauthorized: logout }));
      } catch (err) {
        setOpen(null);
        setError(err instanceof ApiError ? err.message : "We could not open this case. Please try again.");
      } finally {
        setBusy(false);
        requestAnimationFrame(() => ref.current?.scrollIntoView({ block: "start", behavior: "smooth" }));
      }
    },
    [token, logout],
  );

  const act = useCallback(
    async (path: string, body: unknown, message: string): Promise<boolean> => {
      if (!token || !open) return false;
      setBusy(true);
      setError(null);
      setDone(null);
      try {
        await apiFetch(path, { method: "POST", token, onUnauthorized: logout, body });
        setDone(message);
        onChange();
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "This did not work. Please try again.");
        setBusy(false);
        return false;
      }
      try {
        setOpen(
          await apiFetch<CaseDetail>(`/district/complaints/${open.complaint_id}`, { token, onUnauthorized: logout }),
        );
      } catch {
        // The case can leave the caller's view after the action, for example when it is no longer late.
        setOpen(null);
      } finally {
        setBusy(false);
      }
      return true;
    },
    [token, logout, open, onChange],
  );

  return { ref, open, busy, error, done, show, act, close: () => setOpen(null) };
}

type Desk = ReturnType<typeof useCaseDesk>;

export function CaseList({
  title,
  note,
  empty,
  items,
  desk,
  tags,
}: {
  title: string;
  note?: string;
  empty: string;
  items: DeskCase[];
  desk: Desk;
  /** Short words under a case that say why it is listed. */
  tags?: (item: DeskCase) => string[];
}) {
  return (
    <section>
      <SectionTitle>{title}</SectionTitle>
      {note && <p className="mt-1.5 max-w-[75ch] text-[14px] leading-6 text-iron">{note}</p>}
      {items.length === 0 ? (
        <p className="mt-3 text-[15px] text-iron">{empty}</p>
      ) : (
        <ul className="mt-3 divide-y divide-brand-100 border-y border-brand-100">
          {items.map((item) => (
            <li key={item.complaint_id} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 py-3.5">
              <div className="min-w-0">
                <p className="font-semibold">{shortCategory(item.category_label)}</p>
                <p className="text-[13px] leading-5 text-iron">
                  {item.complaint_id}, {item.area}, {item.department_name}. {LEVELS[item.level]}.
                  {item.due_at ? ` Due ${formatDateTime(item.due_at)}.` : ""}
                </p>
                {tags && tags(item).length > 0 && (
                  <p className="mt-0.5 text-[13px] leading-5 font-medium">{tags(item).join(", ")}</p>
                )}
              </div>
              <div className="flex items-center gap-4">
                {item.late && (
                  <span className="inline-flex items-center gap-1.5 text-[14px] font-medium text-danger">
                    <TriangleAlert aria-hidden className="size-4" />
                    Late
                  </span>
                )}
                <button
                  type="button"
                  disabled={desk.busy}
                  onClick={() => void desk.show(item.complaint_id)}
                  className="btn btn-ghost"
                  aria-label={`Open ${item.complaint_id}`}
                >
                  Open
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function AssignForm({ item, people, desk }: { item: CaseDetail; people: TeamMember[]; desk: Desk }) {
  const { departments } = useMasterLists();
  const [department, setDepartment] = useState(item.department_code ?? "");
  const [officer, setOfficer] = useState("");
  const [reason, setReason] = useState("");
  const officers = people.filter(
    (p) => p.role === "local_officer" && (!p.department_code || p.department_code === department),
  );
  return (
    <form
      className="max-w-[640px] space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        void desk.act(
          `/complaints/${item.complaint_id}/assign`,
          { department_code: department, officer_id: officer, reason: reason.trim() },
          "The officer has the case now.",
        );
      }}
    >
      <Field id="desk-department" label="Department">
        <MasterSelect
          id="desk-department"
          required
          empty="Choose a department"
          options={departments.map((d) => [d.department_code, d.department_name])}
          value={department}
          onChange={(value) => {
            setDepartment(value);
            setOfficer("");
          }}
        />
      </Field>
      <Field id="desk-officer" label="Officer" hint="With the number of open cases each one has.">
        <MasterSelect
          id="desk-officer"
          required
          empty={officers.length ? "Choose an officer" : "No officer in this department"}
          options={officers.map((p) => [p.actor_id, `${p.name} (${p.open} open)`])}
          value={officer}
          onChange={setOfficer}
        />
      </Field>
      <Field id="desk-reason" label="Reason">
        <input
          id="desk-reason"
          required
          minLength={5}
          maxLength={500}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          className="input"
        />
      </Field>
      <button type="submit" disabled={desk.busy} className="btn btn-primary">
        Give to this officer
      </button>
    </form>
  );
}

function SignOffForm({ item, desk }: { item: CaseDetail; desk: Desk }) {
  const [decision, setDecision] = useState<keyof typeof DECISIONS>("agreed");
  const [remarks, setRemarks] = useState("");
  return (
    <form
      className="max-w-[640px] space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        void desk
          .act(
            `/district/complaints/${item.complaint_id}/sign-off`,
            { decision, remarks },
            "Your sign-off is on record. The case itself did not change.",
          )
          .then((ok) => ok && setRemarks(""));
      }}
    >
      <Field id="desk-decision" label="Your view">
        <select
          id="desk-decision"
          value={decision}
          onChange={(e) => setDecision(e.target.value as keyof typeof DECISIONS)}
          className="input"
        >
          <option value="agreed">I agree with how this is handled</option>
          <option value="concerns">I have concerns</option>
        </select>
      </Field>
      <Field id="desk-remarks" label="Remarks" hint="The responsible person gets an alert. The citizen does not see it.">
        <textarea
          id="desk-remarks"
          rows={3}
          required
          minLength={10}
          maxLength={1000}
          value={remarks}
          onChange={(e) => setRemarks(e.target.value)}
          className="input"
        />
      </Field>
      <button type="submit" disabled={desk.busy} className="btn btn-primary">
        Record sign-off
      </button>
    </form>
  );
}

function InstructionForm({ item, desk }: { item: CaseDetail; desk: Desk }) {
  const [text, setText] = useState("");
  return (
    <form
      className="max-w-[640px] space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        void desk
          .act(
            `/district/complaints/${item.complaint_id}/instructions`,
            { text },
            "The instruction is on the case and the alert was sent.",
          )
          .then((ok) => ok && setText(""));
      }}
    >
      <Field
        id="desk-instruction"
        label="Instruction"
        hint={`Goes to ${item.owner_id ?? "the supervisors"} as an alert. The citizen does not see it.`}
      >
        <textarea
          id="desk-instruction"
          rows={3}
          required
          minLength={10}
          maxLength={1000}
          value={text}
          onChange={(e) => setText(e.target.value)}
          className="input"
        />
      </Field>
      <button type="submit" disabled={desk.busy} className="btn btn-primary">
        Send instruction
      </button>
    </form>
  );
}

/** One case with its way up. Only the controls of the caller's own level are shown. */
export function CasePanel({ desk, people }: { desk: Desk; people: TeamMember[] }) {
  const { session } = useAuth();
  const item = desk.open;
  const role = session?.role;
  const solved = item ? ["resolved", "closed"].includes(item.status) : false;
  const inQueue = item ? item.level === 3 && !item.owner_id && !solved : false;
  return (
    <div ref={desk.ref} className="scroll-mt-24 space-y-4">
      {desk.error && <Notice tone="error">{desk.error}</Notice>}
      {desk.done && <Notice tone="success">{desk.done}</Notice>}
      {item && (
        <Panel
          title={item.complaint_id}
          note={`${item.category_label}. Reported ${formatDate(item.created_at)}`}
          action={
            <button type="button" onClick={desk.close} className="text-link min-h-9 cursor-pointer">
              Close
            </button>
          }
        >
          <p className="max-w-[75ch] text-[15px] leading-6">{item.description}</p>
          <div className="mt-5">
            <Facts
              items={[
                ["Status", STAFF_STATUS[item.status] ?? humanize(item.status)],
                ["Came in by", CHANNELS[item.channel] ?? humanize(item.channel)],
                ["Area", item.area],
                ["Department", item.department_name],
                ["Responsible", item.owner_id ?? "Nobody yet"],
                ["Deadline", item.due_at ? formatDateTime(item.due_at) : "Not set"],
              ]}
            />
          </div>

          <h3 className="mt-6 text-[15px] font-semibold">Steps up</h3>
          {item.steps.length === 0 ? (
            <p className="mt-1 text-[14px] text-iron">It has not moved up.</p>
          ) : (
            <ol className="mt-2 space-y-2 text-[14px] leading-5">
              {item.steps.map((step) => (
                <li key={`${step.level}-${step.created_at}`}>
                  <span className="font-medium">{LEVELS[step.level]}</span>, {formatDateTime(step.created_at)}.{" "}
                  <span className="text-iron">
                    {humanize(step.trigger_reason)}. From {step.previous_owner ?? "nobody"} to{" "}
                    {step.owner_id ?? "the open queue"}.
                  </span>
                </li>
              ))}
            </ol>
          )}

          {item.instructions.length > 0 && (
            <>
              <h3 className="mt-6 text-[15px] font-semibold">Instructions given</h3>
              <ul className="mt-2 space-y-2 text-[14px] leading-5">
                {item.instructions.map((note) => (
                  <li key={note.created_at}>
                    {note.body}{" "}
                    <span className="text-iron">
                      {note.author_actor_id}, {formatDateTime(note.created_at)}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
          {item.sign_offs.length > 0 && (
            <>
              <h3 className="mt-6 text-[15px] font-semibold">Collector sign-off</h3>
              <ul className="mt-2 space-y-2 text-[14px] leading-5">
                {item.sign_offs.map((note) => (
                  <li key={note.created_at}>
                    <span className="font-medium">{DECISIONS[note.decision]}.</span> {note.body}{" "}
                    <span className="text-iron">{formatDateTime(note.created_at)}</span>
                  </li>
                ))}
              </ul>
            </>
          )}

          {inQueue && role === "authority_head" && (
            <div className="mt-6">
              <p className="max-w-[75ch] text-[14px] leading-6 text-iron">
                Every level missed its deadline and nobody is responsible. Take the case, then give it to an officer.
              </p>
              <button
                type="button"
                disabled={desk.busy}
                onClick={() =>
                  void desk.act(`/staff/help-queue/${item.complaint_id}/take`, {}, "You are responsible for this case now.")
                }
                className="btn btn-primary mt-3"
              >
                Take this case
              </button>
            </div>
          )}

          <div key={item.complaint_id} className="mt-6 divide-y divide-brand-200 border-y border-brand-200">
            {role !== "collector" && !solved && !inQueue && (
              <Disclosure title="Give to an officer" group="desk">
                <AssignForm item={item} people={people} desk={desk} />
              </Disclosure>
            )}
            {role === "collector" && item.sensitive && (
              <Disclosure title="Sign off this sensitive case" group="desk">
                <SignOffForm item={item} desk={desk} />
              </Disclosure>
            )}
            <Disclosure title="Give an instruction" group="desk">
              <InstructionForm item={item} desk={desk} />
            </Disclosure>
          </div>
        </Panel>
      )}
    </div>
  );
}
