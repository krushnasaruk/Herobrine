"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { AreaPicker } from "@/components/AreaPicker";
import { LanguagePills } from "@/components/LanguagePills";
import { ListSkeleton, Notice } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useCitizenProfile } from "@/lib/citizen";
import { useCitizenLanguage } from "@/lib/citizenLanguage";

function Row({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="grid gap-x-10 gap-y-3 py-7 first:pt-0 md:grid-cols-[220px_minmax(0,1fr)]">
      <h2 className="text-[16px] font-semibold">{title}</h2>
      <div className="text-[15px] leading-6">{children}</div>
    </section>
  );
}

export default function CitizenAccountPage() {
  const { session, logout } = useAuth();
  const router = useRouter();
  const { t } = useCitizenLanguage();
  const { profile, setProfile, hasAccount, error, reload } = useCitizenProfile();
  const [changing, setChanging] = useState(false);
  const area = profile?.area;

  return (
    <AppShell
      allowedRoles={["student"]}
      title={t("Account")}
      subtitle={t("How you sign in, your area, your language and your alerts.")}
    >
      {error && (
        <Notice tone="error" onRetry={() => void reload()}>
          {t(error)}
        </Notice>
      )}
      <div className="max-w-[900px] divide-y divide-brand-100">
        <Row title={t("Sign in")}>
          {session && !hasAccount ? (
            t("You are signed in for tracking only. Make a citizen account to see and vote on complaints in your area.")
          ) : !profile ? (
            !error && <ListSkeleton rows={1} label={t("Loading")} />
          ) : (
            <>
              <p className="font-semibold break-all">
                {profile.signs_in_with === "google" ? t("Google account") : (profile.email ?? profile.phone)}
              </p>
              <p className="text-iron">
                {profile.signs_in_with === "google"
                  ? t("We do not store your Google email address or name.")
                  : t("Neighbours never see this.")}
              </p>
            </>
          )}
        </Row>
        {hasAccount && (
          <Row title={t("Your area")}>
            {changing || (profile && !area) ? (
              <AreaPicker
                onSaved={(next) => {
                  setProfile(next);
                  setChanging(false);
                }}
                onCancel={area ? () => setChanging(false) : undefined}
              />
            ) : (
              area && (
                <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
                  <p className="font-semibold">{[area.name, area.parent_name].filter(Boolean).join(", ")}</p>
                  <button type="button" onClick={() => setChanging(true)} className="btn btn-ghost">
                    {t("Change area")}
                  </button>
                </div>
              )
            )}
          </Row>
        )}
        <Row title={t("Language")}>
          <LanguagePills />
          <p className="mt-2 text-iron">
            {t("For these pages. Your complaint stays in the language you write it in.")}
          </p>
        </Row>
        <Row title={t("Alerts")}>
          <p>{t("Choose where we tell you about changes.")}</p>
          <Link href="/track/preferences" className="btn btn-ghost mt-3">
            {t("Alert settings")}
          </Link>
        </Row>
        <Row title={t("Sign out")}>
          <button
            type="button"
            onClick={() => {
              logout();
              router.replace("/login");
            }}
            className="btn btn-nav"
          >
            {t("Sign out")}
          </button>
        </Row>
        <Row title={t("About TakrarSetu")}>
          <p className="text-iron">
            {t("A prototype for Nanded district with sample data. It is not a government service.")}
          </p>
          <p className="mt-2 flex flex-wrap gap-x-6">
            <Link href="/policies" className="text-link py-1">
              {t("Privacy and rules")}
            </Link>
            <Link href="/app" className="text-link py-1">
              {t("Android app")}
            </Link>
          </p>
        </Row>
      </div>
    </AppShell>
  );
}
