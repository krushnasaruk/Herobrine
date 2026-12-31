"use client";

import React, { useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Field, Notice, PillGroup } from "@/components/ui";
import { ApiError, apiFetch, tokenResponseToSession } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { CHANNEL_LABEL, plural } from "@/lib/format";
import { AuthTokenResponse, Channel, CitizenChallengeResponse, Role } from "@/lib/types";

const DEV_ROLES: Array<[Role, string]> = [
  ["student", "Citizen"],
  ["officer", "Officer"],
  ["supervisor", "Supervisor"],
  ["admin", "Admin"],
];

type ModeTab = "staff" | "citizen" | "token";

const WHO = [
  ["citizen", "I reported a problem"],
  ["staff", "I am staff"],
] as const;

const CONTACT: Record<Channel, { label: string; hint: string }> = {
  whatsapp: { label: "WhatsApp number", hint: "With the country code, for example 919812345678" },
  web: { label: "Website account ID", hint: "The ID you signed in with when you reported it" },
  voice: { label: "Phone number you called from", hint: "With the country code, for example 919812345678" },
  telegram: { label: "Telegram ID", hint: "The number of your Telegram account" },
};

function decodeJwtMetadata(token: string): {
  expiresAtMs: number;
  departmentCode: string | null;
} {
  try {
    const parts = token.split(".");
    if (parts.length !== 3) {
      return { expiresAtMs: Date.now() + 3600 * 1000, departmentCode: null };
    }
    const b64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
    const parsed = JSON.parse(atob(padded)) as {
      exp?: unknown;
      department_code?: unknown;
    };
    const expiresAtMs =
      typeof parsed.exp === "number" && Number.isFinite(parsed.exp)
        ? parsed.exp * 1000
        : Date.now() + 3600 * 1000;
    const departmentCode =
      typeof parsed.department_code === "string" && parsed.department_code.trim()
        ? parsed.department_code.trim().toLowerCase()
        : null;
    return { expiresAtMs, departmentCode };
  } catch {
    return { expiresAtMs: Date.now() + 3600 * 1000, departmentCode: null };
  }
}

export default function LoginPage() {
  const { setSession } = useAuth();
  const router = useRouter();
  const [tab, setTab] = useState<ModeTab>("citizen");

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");

  const [complaintId, setComplaintId] = useState("");
  const [channel, setChannel] = useState<Channel>("whatsapp");
  const [channelRef, setChannelRef] = useState("");
  const [challengeId, setChallengeId] = useState<string | null>(null);
  const [challengeNotice, setChallengeNotice] = useState<string | null>(null);
  const [verificationCode, setVerificationCode] = useState("");

  const [bearerInput, setBearerInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleStaffLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await apiFetch<AuthTokenResponse>("/auth/login", {
        method: "POST",
        body: { username, password },
      });
      setSession(tokenResponseToSession(res));
      router.push(res.role === "collector" ? "/dashboard/collector" : "/dashboard");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not reach the sign-in service. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  const handleCitizenLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const cleanedId = complaintId.trim().toUpperCase();
      const cleanedRef = channelRef.trim();
      if (!challengeId) {
        const challenge = await apiFetch<CitizenChallengeResponse>("/auth/citizen/challenge", {
          method: "POST",
          body: {
            complaint_id: cleanedId,
            originating_channel: channel,
            channel_user_ref: cleanedRef,
          },
        });
        setChallengeId(challenge.challenge_id);
        setVerificationCode("");
        setChallengeNotice(
          `We sent a code to you ${challenge.originating_channel === "voice" ? "by SMS" : `on ${CHANNEL_LABEL[challenge.originating_channel]}`}. It works once, for ${plural(Math.max(1, Math.floor(challenge.expires_in_seconds / 60)), "minute")}.`,
        );
        return;
      }

      const res = await apiFetch<AuthTokenResponse>("/auth/citizen/session", {
        method: "POST",
        body: {
          complaint_id: cleanedId,
          originating_channel: channel,
          channel_user_ref: cleanedRef,
          challenge_id: challengeId,
          verification_code: verificationCode.trim(),
        },
      });
      setSession(tokenResponseToSession(res));
      router.push("/track");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not check your complaint. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  const handleBearerVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const cleaned = bearerInput.replace(/^Bearer\s+/i, "").trim();
      const ctx = await apiFetch<{ actor_id: string; role: Role; scopes: string[] }>(
        "/auth/context",
        { token: cleaned },
      );
      const tokenMeta = decodeJwtMetadata(cleaned);
      setSession({
        accessToken: cleaned,
        actorId: ctx.actor_id,
        role: ctx.role,
        departmentCode: tokenMeta.departmentCode,
        scopes: ctx.scopes,
        expiresAtMs: tokenMeta.expiresAtMs,
      });
      router.push(ctx.role === "collector" ? "/dashboard/collector" : ctx.role === "student" ? "/track" : "/dashboard");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "This access token was not accepted.");
    } finally {
      setLoading(false);
    }
  };

  const handleDevLogin = async (role: Role) => {
    setError(null);
    setLoading(true);
    try {
      const res = await apiFetch<AuthTokenResponse>("/auth/dev-login", {
        method: "POST",
        body: { role },
      });
      setSession(tokenResponseToSession(res));
      router.push(role === "student" ? "/track" : "/dashboard");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "We could not reach the sign-in service. Please try again.");
    } finally {
      setLoading(false);
    }
  };

  const switchTab = (next: ModeTab) => {
    setTab(next);
    setError(null);
  };

  return (
    <main className="grid min-h-[100dvh] bg-white lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <div className="relative isolate flex min-h-[230px] flex-col justify-between bg-ink px-4 py-7 text-white md:px-12 lg:min-h-0 lg:py-10">
        <Image
          src="/portal/dusk-pole.jpg"
          alt=""
          fill
          priority
          sizes="(min-width: 1024px) 48vw, 100vw"
          className="-z-20 object-cover"
        />
        <div className="absolute inset-0 -z-10 bg-ink/65" />
        <Link
          href="/"
          className="self-start text-[19px] font-semibold tracking-[-0.025em] focus-visible:outline-white"
        >
          TakrarSetu
        </Link>
        <p className="max-w-[14ch] text-[40px] text-balance leading-[1.05] font-semibold tracking-[-0.025em] md:text-[60px]">
          Track it until it is fixed.
        </p>
      </div>

      <div className="flex items-center px-4 py-10 md:px-12 lg:px-20">
        <div className="w-full max-w-[560px]">
          <h1 className="text-[34px] leading-[1.08] font-semibold tracking-[-0.025em] md:text-[48px]">
            Sign in
          </h1>

          <div className="mt-7 flex">
            <PillGroup
              label="Who is signing in"
              options={WHO}
              value={tab === "citizen" ? "citizen" : "staff"}
              onChange={switchTab}
            />
          </div>
          <div className="mt-8 space-y-6 text-[16px]">
            {error && <Notice tone="error">{error}</Notice>}

            {tab === "citizen" && (
              <form onSubmit={handleCitizenLogin} className="space-y-6">
                {challengeNotice && <Notice tone="success">{challengeNotice}</Notice>}
                <Field id="cid" label="Complaint number" hint="It starts with HF, for example HF-2026-1A2B3C4D">
                  <input
                    id="cid"
                    type="text"
                    required
                    autoComplete="off"
                    disabled={Boolean(challengeId)}
                    value={complaintId}
                    onChange={(e) => setComplaintId(e.target.value)}
                    className="input uppercase"
                  />
                </Field>
                <Field id="ch" label="Where you reported it">
                  <select
                    id="ch"
                    disabled={Boolean(challengeId)}
                    value={channel}
                    onChange={(e) => setChannel(e.target.value as Channel)}
                    className="input"
                  >
                    <option value="whatsapp">WhatsApp</option>
                    <option value="voice">Phone call</option>
                    <option value="web">This website</option>
                    <option value="telegram">Telegram (older reports)</option>
                  </select>
                </Field>
                <Field id="cref" label={CONTACT[channel].label} hint={CONTACT[channel].hint}>
                  <input
                    id="cref"
                    type="text"
                    required
                    disabled={Boolean(challengeId)}
                    value={channelRef}
                    onChange={(e) => setChannelRef(e.target.value)}
                    className="input"
                  />
                </Field>
                {challengeId && (
                  <Field id="otp" label="Code we sent you">
                    <input
                      id="otp"
                      type="text"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      autoFocus
                      required
                      value={verificationCode}
                      onChange={(e) => setVerificationCode(e.target.value)}
                      className="input tabular-nums"
                    />
                  </Field>
                )}
                <div className="flex flex-wrap items-center gap-x-7 gap-y-4">
                  <button type="submit" disabled={loading} className="btn btn-primary">
                    {loading ? "Please wait" : challengeId ? "Sign in" : "Send me a code"}
                  </button>
                  {challengeId && (
                    <button
                      type="button"
                      disabled={loading}
                      onClick={() => {
                        setChallengeId(null);
                        setChallengeNotice(null);
                        setVerificationCode("");
                        setError(null);
                      }}
                      className="text-link min-h-11 cursor-pointer font-medium"
                    >
                      Change details or get a new code
                    </button>
                  )}
                </div>
                <p className="border-t border-brand-100 pt-6 text-iron">
                  No complaint yet? Signing in for the first time on this website is not ready.
                </p>
              </form>
            )}

            {tab === "staff" && (
              <form onSubmit={handleStaffLogin} className="space-y-6">
                <Field id="username" label="Username">
                  <input
                    id="username"
                    type="text"
                    required
                    autoComplete="username"
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    className="input"
                  />
                </Field>
                <Field id="password" label="Password">
                  <input
                    id="password"
                    type="password"
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="input"
                  />
                </Field>
                <div className="flex flex-wrap items-center gap-x-7 gap-y-4">
                  <button type="submit" disabled={loading} className="btn btn-primary">
                    {loading ? "Please wait" : "Sign in"}
                  </button>
                  <button
                    type="button"
                    onClick={() => switchTab("token")}
                    className="text-link min-h-11 cursor-pointer font-medium"
                  >
                    Use an access token
                  </button>
                </div>
              </form>
            )}

            {tab === "token" && (
              <form onSubmit={handleBearerVerify} className="space-y-6">
                <Field id="bearer" label="Access token" hint="Issued by your organisation's sign-in system">
                  <textarea
                    id="bearer"
                    rows={4}
                    required
                    spellCheck={false}
                    value={bearerInput}
                    onChange={(e) => setBearerInput(e.target.value)}
                    className="input break-all"
                  />
                </Field>
                <div className="flex flex-wrap items-center gap-x-7 gap-y-4">
                  <button type="submit" disabled={loading} className="btn btn-primary">
                    {loading ? "Please wait" : "Sign in"}
                  </button>
                  <button
                    type="button"
                    onClick={() => switchTab("staff")}
                    className="text-link min-h-11 cursor-pointer font-medium"
                  >
                    Use a username
                  </button>
                </div>
              </form>
            )}
          </div>

          <section className="mt-8 rounded-panel border border-brand-100 bg-surface p-5">
            <h2 className="text-[16px] font-semibold">Developer sign-in (no password)</h2>
            <p className="mt-1 text-[14px] text-iron">
              Local development shortcut. Backend refuses this outside development mode.
            </p>
            <div className="mt-3 flex flex-wrap gap-3">
              {DEV_ROLES.map(([role, label]) => (
                <button
                  key={role}
                  type="button"
                  disabled={loading}
                  onClick={() => void handleDevLogin(role)}
                  className="btn btn-ghost px-4"
                >
                  {label}
                </button>
              ))}
            </div>
          </section>
        </div>
      </div>
    </main>
  );
}
