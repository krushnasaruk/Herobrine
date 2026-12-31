"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, Circle } from "lucide-react";
import { Notice, SectionTitle } from "@/components/ui";
import { apiFetch } from "@/lib/api";

interface Setup {
  ready: boolean;
  webhook_path: string;
  steps: Array<{ setting: string; done: boolean; where: string }>;
}

/** What is still missing for WhatsApp. The server sends setting names only, never values. */
export function WhatsAppSetup({ token, onUnauthorized }: { token: string; onUnauthorized: () => void }) {
  const [setup, setSetup] = useState<Setup | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    apiFetch<Setup>("/ops/whatsapp-setup", { token, onUnauthorized })
      .then((res) => {
        if (!active) return;
        setSetup(res);
        setFailed(false);
      })
      .catch(() => active && setFailed(true));
    return () => {
      active = false;
    };
  }, [token, onUnauthorized, attempt]);

  return (
    <section id="whatsapp" className="scroll-mt-24">
      <SectionTitle>WhatsApp connection</SectionTitle>
      {failed && (
        <div className="mt-3">
          <Notice tone="error" onRetry={() => setAttempt((n) => n + 1)}>
            We could not read the WhatsApp settings.
          </Notice>
        </div>
      )}
      {setup && (
        <>
          <p className="mt-1.5 max-w-[75ch] text-[14px] leading-6 text-iron">
            {setup.ready
              ? "Every setting is filled in. Send a message to the number to test it."
              : "Not connected yet. Messages are only simulated until every step is done."}{" "}
            In Meta, the callback address is the public API address followed by{" "}
            <code className="break-all text-ink">{setup.webhook_path}</code>. Subscribe to “messages”.
          </p>
          <ul className="mt-4 space-y-3 text-[14px] leading-5">
            {setup.steps.map((step) => (
              <li key={step.setting} className="flex gap-3">
                {step.done ? (
                  <CheckCircle2 aria-hidden className="mt-0.5 size-5 shrink-0 text-ok" />
                ) : (
                  <Circle aria-hidden className="mt-0.5 size-5 shrink-0 text-iron" />
                )}
                <span>
                  <span className="font-semibold">{step.setting}</span>
                  <span className="block text-iron">{step.done ? "Set" : `Missing. ${step.where}`}</span>
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
