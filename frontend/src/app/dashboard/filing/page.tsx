"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  CircleDashed,
  LoaderCircle,
  LockKeyhole,
  type LucideIcon,
  TriangleAlert,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { Disclosure, KpiRow, KpiSkeleton, ListSkeleton, Notice, SectionTitle } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDateTime, shortCategory } from "@/lib/format";

const REFRESH_MS = 4000;

type State = "completed" | "in_progress" | "waiting" | "failed" | "not_run" | "needs_attention";

interface Agent {
  agent_id: string;
  name: string;
  purpose: string;
  prompts: string[];
  rules: string[];
}

interface Filing {
  complaint_id: string;
  category_label: string;
  location: string | null;
  is_sensitive: boolean;
  received_at: string;
  state: State;
  steps: Array<{ agent_id: string; state: State; detail: string | null }>;
}

const STATE: Record<State, { label: string; icon: LucideIcon; tone: string }> = {
  completed: { label: "Completed", icon: CheckCircle2, tone: "text-ok" },
  in_progress: { label: "In progress", icon: LoaderCircle, tone: "text-brand motion-safe:animate-spin" },
  waiting: { label: "Waiting", icon: CircleDashed, tone: "text-iron" },
  failed: { label: "Did not finish", icon: TriangleAlert, tone: "text-danger" },
  not_run: { label: "Not started", icon: CircleDashed, tone: "text-iron" },
  needs_attention: { label: "An officer must check", icon: TriangleAlert, tone: "text-warn" },
};

function StateLabel({ value }: { value: State }) {
  const { label, icon: Icon, tone } = STATE[value];
  return (
    <span className="inline-flex items-center gap-1.5 text-[14px] font-medium whitespace-nowrap">
      <Icon aria-hidden className={`size-4 shrink-0 ${tone}`} />
      {label}
    </span>
  );
}

function AgentInstructions({ agent }: { agent: Agent }) {
  return agent.prompts.length > 0 ? (
    <Disclosure title={agent.prompts.length > 1 ? "Prompts" : "Prompt"}>
      <p className="text-[13px] leading-5 text-iron">
        The same fixed text for every complaint. The words of the complaint are added to it.
      </p>
      {agent.prompts.map((prompt) => (
        <p key={prompt} className="mt-3 max-w-[80ch] rounded-control bg-surface p-4 text-[14px] leading-6">
          {prompt}
        </p>
      ))}
    </Disclosure>
  ) : (
    <Disclosure title="Rules, no AI prompt">
      <p className="max-w-[80ch] text-[14px] leading-6">{agent.purpose}</p>
      <ul className="mt-3 max-w-[80ch] list-disc space-y-1 pl-5 text-[14px] leading-6">
        {agent.rules.map((rule) => (
          <li key={rule}>{rule}</li>
        ))}
      </ul>
    </Disclosure>
  );
}

function FilingCard({ filing, agents, first }: { filing: Filing; agents: Agent[]; first: boolean }) {
  // Decided once, so a complaint does not close while someone watches it finish.
  const [open, setOpen] = useState(first || filing.state === "in_progress");
  const done = filing.steps.filter((step) => step.state === "completed").length;
  return (
    <li className="panel">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex w-full cursor-pointer flex-wrap items-center gap-x-6 gap-y-2 text-left"
      >
        <span className="min-w-0 flex-1 basis-64">
          <span className="block text-[17px] leading-6 font-semibold">{shortCategory(filing.category_label)}</span>
          <span className="mt-0.5 block text-[14px] leading-5 text-iron">
            {filing.complaint_id}, {formatDateTime(filing.received_at)}
            {filing.location && `, ${filing.location}`}
          </span>
          {filing.is_sensitive && (
            <span className="mt-1 inline-flex items-center gap-1.5 text-[14px]">
              <LockKeyhole aria-hidden className="size-4 text-brand" />
              Confidential
            </span>
          )}
        </span>
        <span className="text-[14px] text-iron tabular-nums">{done} of 6 completed</span>
        <StateLabel value={filing.state} />
        <ChevronDown aria-hidden className={`size-4 text-iron transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
        <ol className="mt-5 divide-y divide-brand-100 border-t border-brand-100">
          {agents.map((agent, i) => {
            const step = filing.steps.find((s) => s.agent_id === agent.agent_id);
            if (!step) return null;
            return (
              <li key={agent.agent_id} className="pt-4">
                <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
                  <p className="text-[15px] font-semibold">
                    {i + 1}. {agent.name}
                  </p>
                  <StateLabel value={step.state} />
                </div>
                {step.detail && <p className="mt-1 text-[14px] leading-5 text-iron">{step.detail}</p>}
                <AgentInstructions agent={agent} />
              </li>
            );
          })}
        </ol>
      )}
    </li>
  );
}

export default function FilingPage() {
  const { session, logout } = useAuth();
  const token = session?.accessToken;
  const [view, setView] = useState<{ agents: Agent[]; items: Filing[] } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    try {
      setView(
        await apiFetch<{ agents: Agent[]; items: Filing[] }>("/staff/filing", { token, onUnauthorized: logout }),
      );
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not load the complaints. Please try again.");
    }
  }, [token, logout]);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => {
      if (!document.hidden) void load();
    }, REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  const count = (state: State) => view?.items.filter((item) => item.state === state).length ?? 0;

  return (
    <AppShell
      allowedRoles={["admin", "collector"]}
      title="Currently filing"
      subtitle="New complaints while six agents check them. After the checks, a complaint appears in the officer's list."
    >
      {error && (
        <Notice tone="error" onRetry={() => void load()}>
          {error}
        </Notice>
      )}
      {!view ? (
        !error && (
          <>
            <KpiSkeleton count={3} />
            <ListSkeleton rows={5} label="Loading complaints" />
          </>
        )
      ) : (
        <>
          <KpiRow
            label="Key figures"
            items={[
              { label: "In progress", value: count("in_progress"), note: "The agents are still working" },
              { label: "Completed", value: count("completed"), note: "All six agents finished" },
              {
                label: "Officer must check",
                value: count("needs_attention"),
                note: "At least one agent could not finish",
                alarm: count("needs_attention") > 0,
              },
            ]}
          />
          <section>
            <SectionTitle>Newest complaints</SectionTitle>
            {view.items.length === 0 ? (
              <p className="mt-3 text-[16px] leading-6 text-iron">
                No complaints yet. New ones appear here as citizens report them.
              </p>
            ) : (
              <ul className="mt-4 space-y-4">
                {view.items.map((filing, i) => (
                  <FilingCard key={filing.complaint_id} filing={filing} agents={view.agents} first={i === 0} />
                ))}
              </ul>
            )}
          </section>
        </>
      )}
    </AppShell>
  );
}
