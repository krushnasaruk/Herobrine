"use client";

import React, { useEffect, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { LanguagePills } from "@/components/LanguagePills";
import { StaffSignIn } from "@/components/StaffSignIn";
import { Field, Notice, PillGroup } from "@/components/ui";
import { ApiError, apiFetch, tokenResponseToSession } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useCitizenLanguage } from "@/lib/citizenLanguage";
import { firebaseAuth, googleToken, newAccountToken, passwordToken, sendResetLink, signInProblem } from "@/lib/firebase";
import { CHANNEL_LABEL, plural } from "@/lib/format";
import { afterSignIn } from "@/lib/roles";
import { useSignInOptions } from "@/lib/signInOptions";
import { AuthTokenResponse, Channel, CitizenChallengeResponse, Role } from "@/lib/types";

type ModeTab = "account" | "track" | "staff" | "token";

const WHO = [
  ["account", "Citizen"],
  ["track", "Track a complaint"],
  ["staff", "Staff"],
] as const;

// Reports made on the website belong to an account, so they are not listed here.
type TrackChannel = Exclude<Channel, "web">;
const CONTACT: Record<TrackChannel, { label: string; hint: string }> = {
  whatsapp: { label: "WhatsApp number", hint: "With the country code, for example 919812345678" },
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
  const [tab, setTab] = useState<ModeTab>("account");

  const options = useSignInOptions();
  const known = options !== null && options !== "failed" ? options : null;
  const { t } = useCitizenLanguage();
  const [email, setEmail] = useState("");
  const [linkSent, setLinkSent] = useState(false);
  const [citizenPassword, setCitizenPassword] = useState("");
  const [registering, setRegistering] = useState(false);

  const [complaintId, setComplaintId] = useState("");
  const [channel, setChannel] = useState<TrackChannel>("whatsapp");
  const [channelRef, setChannelRef] = useState("");
  const [challengeId, setChallengeId] = useState<string | null>(null);
  const [challengeNotice, setChallengeNotice] = useState<string | null>(null);
  const [verificationCode, setVerificationCode] = useState("");

  const [bearerInput, setBearerInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    firebaseAuth();
  }, []);

  /** `prepare` gets the ID token from Firebase. Returns the error code when sign-in fails. */
  const signIn = async (path: string, prepare: () => Promise<Record<string, string>>): Promise<string | null> => {
    setError(null);
    setLinkSent(false);
    setLoading(true);
    try {
      const res = await apiFetch<AuthTokenResponse>(path, { method: "POST", body: await prepare() });
      setSession(tokenResponseToSession(res));
      router.push(afterSignIn(res.role, window.location.search));
      return null;
    } catch (err) {
      const code = err instanceof ApiError ? err.code : "firebase";
      // Not an error: the next form asks for the person's own password.
      if (code !== "password_change_required") {
        setError(err instanceof ApiError ? err.message : signInProblem(err));
      }
      return code;
    } finally {
      setLoading(false);
    }
  };

  const forgotPassword = async () => {
    setError(null);
    setLinkSent(false);
    if (!email.includes("@")) {
      setError("Type your email address first.");
      return;
    }
    setLoading(true);
    try {
      await sendResetLink(email.trim());
      setLinkSent(true);
    } catch (err) {
      setError(signInProblem(err));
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
      router.push(afterSignIn(ctx.role, window.location.search));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "This access token was not accepted.");
    } finally {
      setLoading(false);
    }
  };


  const switchTab = (next: ModeTab) => {
    setTab(next);
    setError(null);
    setLinkSent(false);
  };

  return (
    <main className="grid min-h-[100dvh] grid-cols-[minmax(0,1fr)] bg-white lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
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
              value={tab === "token" ? "staff" : tab}
              onChange={switchTab}
            />
          </div>
          <div className="mt-8 space-y-6 text-[16px]">
            {error && <Notice tone="error">{tab === "account" ? t(error) : error}</Notice>}

            {options === "failed" && (
              <Notice tone="error">
                We could not reach the service. Check your connection and reload this page.
              </Notice>
            )}

            {tab === "account" && known && (
              <div className="space-y-6">
                <LanguagePills />
                <div>
                  <h2 className="text-[20px] leading-7 font-semibold tracking-[-0.02em]">
                    {t(registering ? "Create your account" : "Welcome back")}
                  </h2>
                  <p className="mt-1 text-[15px] leading-6 text-iron">
                    {t("File complaints, follow them and vote on problems in your area.")}
                  </p>
                </div>
                {known.accounts ? (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      void signIn("/auth/firebase", async () => ({
                        id_token: await (registering ? newAccountToken : passwordToken)(email.trim(), citizenPassword),
                      }));
                    }}
                    className="space-y-6"
                  >
                    <button
                      type="button"
                      disabled={loading}
                      onClick={() => void signIn("/auth/firebase", async () => ({ id_token: await googleToken() }))}
                      className="btn btn-ghost"
                    >
                      {t("Continue with Google")}
                    </button>
                    {linkSent && (
                      <Notice tone="success">
                        {t("If this address has an account, we sent it a link to choose a new password.")}
                      </Notice>
                    )}
                    <Field id="email" label={t("Email address")}>
                      <input
                        id="email"
                        type="email"
                        required
                        maxLength={254}
                        autoComplete="username"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        className="input"
                      />
                    </Field>
                    <Field
                      id="citizenPassword"
                      label={t("Password")}
                      hint={registering ? t("At least 8 characters") : undefined}
                    >
                      <input
                        id="citizenPassword"
                        type="password"
                        required
                        minLength={registering ? 8 : 1}
                        maxLength={128}
                        autoComplete={registering ? "new-password" : "current-password"}
                        value={citizenPassword}
                        onChange={(e) => setCitizenPassword(e.target.value)}
                        className="input"
                      />
                    </Field>
                    {registering && (
                      <p className="text-[14px] leading-6 text-iron">
                        {t("Neighbours never see this.")}{" "}
                        <Link href="/policies" className="text-link">
                          {t("Privacy and rules")}
                        </Link>
                      </p>
                    )}
                    <div className="flex flex-wrap items-center gap-x-7 gap-y-4">
                      <button type="submit" disabled={loading} className="btn btn-primary">
                        {t(loading ? "Please wait" : registering ? "Create account" : "Sign in")}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setRegistering((now) => !now);
                          setError(null);
                        }}
                        className="text-link min-h-11 cursor-pointer font-medium"
                      >
                        {t(registering ? "I already have an account" : "Create an account")}
                      </button>
                      {!registering && (
                        <button
                          type="button"
                          disabled={loading}
                          onClick={() => void forgotPassword()}
                          className="text-link min-h-11 cursor-pointer font-medium"
                        >
                          {t("Forgot your password?")}
                        </button>
                      )}
                    </div>
                  </form>
                ) : (
                  <p className="text-iron">{t("Citizen accounts are not available on this server.")}</p>
                )}
              </div>
            )}

            {tab === "track" && (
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
                    onChange={(e) => setChannel(e.target.value as TrackChannel)}
                    className="input"
                  >
                    <option value="whatsapp">WhatsApp</option>
                    <option value="voice">Phone call</option>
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
                  Reported it on this website or in the app? Use your citizen account instead.
                </p>
              </form>
            )}

            {tab === "staff" && known && (
              <StaffSignIn options={known} loading={loading} signIn={signIn} onToken={() => switchTab("token")} />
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
                    Other ways to sign in
                  </button>
                </div>
              </form>
            )}
          </div>
        </div>
      </div>
    </main>
  );
}
