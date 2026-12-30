"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { AreaPicker } from "@/components/AreaPicker";
import { AreaPostCard } from "@/components/AreaPosts";
import { BarList, Donut } from "@/components/charts";
import { MyComplaintRow } from "@/components/MyComplaintRow";
import { KpiRow, KpiSkeleton, ListSkeleton, Notice, Panel, SectionTitle } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { isPast, useCategoryNames, useCitizenProfile, useMyComplaints } from "@/lib/citizen";
import { useCitizenLanguage } from "@/lib/citizenLanguage";
import { CITIZEN_STEPS, citizenProgress } from "@/lib/format";
import { startReport } from "@/lib/reportStart";
import type { AreaPost } from "@/lib/types";

const SHOWN = 5;

export default function CitizenDashboardPage() {
  const { session, eventSeq } = useAuth();
  const { t } = useCitizenLanguage();
  const router = useRouter();
  const { categoryName } = useCategoryNames();
  const { items, error, reload } = useMyComplaints();
  const { profile, setProfile, hasAccount, error: profileError, reload: reloadProfile } = useCitizenProfile();
  const [posts, setPosts] = useState<AreaPost[] | null>(null);
  const [postsFailed, setPostsFailed] = useState(false);
  const [text, setText] = useState("");

  const token = session?.accessToken;
  const area = profile?.area;
  const unitId = area?.unit_id;
  useEffect(() => {
    if (!token || !unitId) return;
    const controller = new AbortController();
    apiFetch<{ items: AreaPost[] }>("/community/area-feed?sort=new&limit=3", { token, signal: controller.signal })
      .then((res) => {
        setPosts(res.items);
        setPostsFailed(false);
      })
      .catch(() => !controller.signal.aborted && setPostsFailed(true));
    return () => controller.abort();
  }, [token, unitId, eventSeq]);

  const open = items?.filter((item) => !isPast(item.status)) ?? [];
  const fixed = items?.filter((item) => item.status === "resolved" || item.status === "closed").length ?? 0;
  const waiting = open.filter((item) => citizenProgress(item.status).needsAnswer);
  // Those that wait for the citizen come first; the rest stay newest first.
  const first = [...waiting, ...open.filter((item) => !waiting.includes(item))].slice(0, SHOWN);
  const steps = CITIZEN_STEPS.map((step, i) => ({
    key: step,
    label: t(step),
    value: items?.filter((item) => item.status !== "rejected" && citizenProgress(item.status).step === i).length ?? 0,
  }));
  const types = new Map<string, number>();
  for (const item of items ?? []) {
    const name = categoryName(item.category_code, item.category_label);
    types.set(name, (types.get(name) ?? 0) + 1);
  }

  return (
    <AppShell
      allowedRoles={["student"]}
      eyebrow={area ? [area.name, area.parent_name].filter(Boolean).join(", ") : undefined}
      title={t("My dashboard")}
      subtitle={
        waiting.length > 0
          ? t("{} of your complaints need your answer.", waiting.length)
          : t("Your complaints, and what your neighbours report.")
      }
      action={
        <Link href="/track/new" className="btn btn-primary">
          {t("Report a problem")}
        </Link>
      }
    >
      {error && (
        <Notice tone="error" onRetry={() => void reload()}>
          {t(error)}
        </Notice>
      )}
      {profileError && (
        <Notice tone="error" onRetry={() => void reloadProfile()}>
          {t(profileError)}
        </Notice>
      )}

      {!items ? (
        !error && <KpiSkeleton count={4} />
      ) : (
        <KpiRow
          label={t("Key figures")}
          items={[
            {
              label: t("All complaints"),
              value: items.length,
              note: t("That you have sent"),
              link: { href: "/track/complaints", label: t("See all") },
            },
            { label: t("In progress"), value: open.length, note: t("Open, at any step") },
            {
              label: t("Your answer needed"),
              value: waiting.length,
              note: t("A question, or a fix to check"),
              alarm: waiting.length > 0,
            },
            { label: t("Resolved"), value: fixed, note: t("Finished and closed") },
          ]}
        />
      )}

      {profile && !area && (
        <Panel
          title={t("Where do you live?")}
          note={t("You will see and vote on complaints from this place. You can change it later.")}
        >
          <AreaPicker onSaved={setProfile} />
        </Panel>
      )}

      <div className="grid gap-x-12 gap-y-10 border-t border-brand-100 pt-8 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <section>
          <SectionTitle
            action={
              open.length > SHOWN && (
                <Link href="/track/complaints" className="text-link text-[14px]">
                  {t("See all")}
                </Link>
              )
            }
          >
            {t("Current complaints")}
          </SectionTitle>
          <div className="mt-5">
            {!items ? (
              !error && <ListSkeleton rows={3} label={t("Loading your complaints")} />
            ) : first.length === 0 ? (
              <p className="max-w-[60ch] text-[15px] leading-6 text-iron">
                {t(
                  items.length === 0
                    ? "You have not sent a complaint yet. Tell us what is broken and where, and you will see every step here."
                    : "No open complaints",
                )}
              </p>
            ) : (
              <ul className="divide-y divide-brand-100">
                {first.map((item) => (
                  <MyComplaintRow key={item.complaint_id} item={item} />
                ))}
              </ul>
            )}
          </div>
        </section>

        <Panel title={t("File a complaint")} note={t("Write in Marathi, Hindi or English")} className="self-start">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              startReport(text);
              router.push("/track/new");
            }}
          >
            <label htmlFor="quick" className="mb-1.5 block text-[14px] font-medium">
              {t("What is wrong?")}
            </label>
            <textarea
              id="quick"
              rows={4}
              required
              minLength={10}
              maxLength={2000}
              value={text}
              onChange={(e) => setText(e.target.value)}
              className="input"
            />
            <button type="submit" className="btn btn-primary mt-3 w-full">
              {t("Continue")}
            </button>
          </form>
          <p className="mt-4 text-[14px] leading-6 text-iron">{t("Next you add the type, the place and a photo.")}</p>
          <a href="tel:112" className="mt-1 inline-block py-1.5 text-[14px] font-semibold text-danger underline underline-offset-4">
            {t("In danger now? Call 112")}
          </a>
        </Panel>
      </div>

      {items && items.length > 0 && (
        <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-12">
          <Panel className="lg:col-span-4" title={t("Where they stand")} note={t("All your complaints")}>
            <BarList items={steps} label={t("Where they stand")} />
          </Panel>
          <Panel className="lg:col-span-4" title={t("Result")} note={t("All your complaints")}>
            <Donut part={fixed} whole={items.length} partLabel={t("Resolved")} restLabel={t("Not yet")} />
          </Panel>
          <Panel className="md:col-span-2 lg:col-span-4" title={t("Type of problem")} note={t("All your complaints")}>
            <BarList
              label={t("Type of problem")}
              items={[...types.entries()]
                .sort((a, b) => b[1] - a[1])
                .slice(0, 5)
                .map(([label, value]) => ({ key: label, label, value }))}
            />
          </Panel>
        </div>
      )}

      {area && (
        <section className="border-t border-brand-100 pt-8">
          <SectionTitle
            action={
              <Link href="/track/area" className="text-link text-[14px]">
                {t("See all")}
              </Link>
            }
          >
            {t("New in {}", area.name)}
          </SectionTitle>
          <div className="mt-5">
            {postsFailed ? (
              <p className="text-[15px] text-danger">{t("The list could not be read.")}</p>
            ) : !posts ? (
              <ListSkeleton rows={2} label={t("Loading")} />
            ) : posts.length === 0 ? (
              <p className="max-w-[60ch] text-[15px] leading-6 text-iron">
                {t("When someone in {} shares a problem, it appears here and you can vote on it.", area.name)}
              </p>
            ) : (
              <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
                {posts.map((post) => (
                  <AreaPostCard
                    key={post.post_id}
                    post={post}
                    onChange={(next) =>
                      setPosts((now) => now && now.map((old) => (old.post_id === next.post_id ? next : old)))
                    }
                  />
                ))}
              </div>
            )}
          </div>
        </section>
      )}

      {session && !hasAccount && (
        <p className="border-t border-brand-100 pt-6 text-[15px] leading-6 text-iron">
          {t("You are signed in for tracking only. Make a citizen account to see and vote on complaints in your area.")}
        </p>
      )}
    </AppShell>
  );
}
