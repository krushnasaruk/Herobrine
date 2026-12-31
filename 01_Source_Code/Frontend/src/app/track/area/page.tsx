"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { AppShell } from "@/components/AppShell";
import { AreaPicker } from "@/components/AreaPicker";
import { AreaPostCard } from "@/components/AreaPosts";
import { ListSkeleton, Notice, PillGroup } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useCitizenProfile } from "@/lib/citizen";
import { useCitizenLanguage } from "@/lib/citizenLanguage";
import type { AreaPost } from "@/lib/types";

const PAGE = 12;
type Sort = "new" | "top";

export default function AreaFeedPage() {
  const { session, logout } = useAuth();
  const { t } = useCitizenLanguage();
  const { profile, setProfile, hasAccount, error: profileError, reload } = useCitizenProfile();
  const [sort, setSort] = useState<Sort>("new");
  const [posts, setPosts] = useState<AreaPost[] | null>(null);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0);
  const token = session?.accessToken;
  const area = profile?.area;
  const unitId = area?.unit_id;

  const load = useCallback(
    async (offset: number) => {
      if (!token || !unitId) return;
      // Only the newest request may fill the list, so a slow answer never shows another area or order.
      const ticket = ++latest.current;
      setBusy(true);
      try {
        const { items } = await apiFetch<{ items: AreaPost[] }>(
          `/community/area-feed?sort=${sort}&limit=${PAGE}&offset=${offset}`,
          { token, onUnauthorized: logout },
        );
        if (ticket !== latest.current) return;
        setPosts((now) => {
          const kept = offset ? (now ?? []) : [];
          const known = new Set(kept.map((post) => post.post_id));
          return [...kept, ...items.filter((post) => !known.has(post.post_id))];
        });
        setMore(items.length === PAGE);
        setError(null);
      } catch (err) {
        if (ticket === latest.current) setError(err instanceof ApiError ? err.message : "The list could not be read.");
      } finally {
        if (ticket === latest.current) setBusy(false);
      }
    },
    [token, unitId, sort, logout],
  );

  useEffect(() => {
    setPosts(null);
    void load(0);
  }, [load]);

  return (
    <AppShell
      allowedRoles={["student"]}
      title={area ? area.name : t("My area")}
      subtitle={
        area && !area.parent_name
          ? t("All villages and towns")
          : t("Complaints that your neighbours chose to share. The reporter and the exact place are hidden.")
      }
      action={
        area && (
          <Link href="/track/account" className="btn btn-ghost">
            {t("Change area")}
          </Link>
        )
      }
    >
      {profileError && (
        <Notice tone="error" onRetry={() => void reload()}>
          {t(profileError)}
        </Notice>
      )}
      {session && !hasAccount ? (
        <p className="max-w-[65ch] text-[16px] leading-7">
          {t("You are signed in for tracking only. Make a citizen account to see and vote on complaints in your area.")}
        </p>
      ) : !profile ? (
        !profileError && <ListSkeleton label={t("Loading")} />
      ) : !area ? (
        <section>
          <h2 className="text-[20px] font-semibold tracking-[-0.02em]">{t("Where do you live?")}</h2>
          <p className="mt-2 mb-6 max-w-[60ch] text-[15px] leading-6 text-iron">
            {t("You will see and vote on complaints from this place. You can change it later.")}
          </p>
          <AreaPicker onSaved={setProfile} />
        </section>
      ) : (
        <>
          <div className="flex">
            <PillGroup
              label={t("Order")}
              options={[
                ["new", t("Newest")],
                ["top", t("Most supported")],
              ]}
              value={sort}
              onChange={setSort}
            />
          </div>
          {error && (
            <Notice tone="error" onRetry={() => void load(posts?.length ?? 0)}>
              {t(error)}
            </Notice>
          )}
          {!posts ? (
            !error && <ListSkeleton label={t("Loading")} />
          ) : posts.length === 0 ? (
            <div>
              <h2 className="text-[20px] font-semibold tracking-[-0.02em]">
                {t(sort === "top" ? "No votes yet" : "No public complaints here yet")}
              </h2>
              <p className="mt-2 max-w-[60ch] text-[15px] leading-6 text-iron">
                {sort === "top"
                  ? t("Upvote a complaint under Newest and it appears here.")
                  : t("When someone in {} shares a problem, it appears here and you can vote on it.", area.name)}
              </p>
              {sort === "new" && (
                <Link href="/track/new" className="btn btn-primary mt-6">
                  {t("Report the first problem")}
                </Link>
              )}
            </div>
          ) : (
            <>
              <div className="grid gap-5 md:grid-cols-2 lg:grid-cols-3">
                {posts.map((post, i) => (
                  <AreaPostCard
                    key={post.post_id}
                    post={post}
                    rank={sort === "top" ? i + 1 : undefined}
                    onChange={(next) =>
                      setPosts((now) => now && now.map((old) => (old.post_id === next.post_id ? next : old)))
                    }
                  />
                ))}
              </div>
              {more && (
                <button type="button" disabled={busy} onClick={() => void load(posts.length)} className="btn btn-ghost">
                  {busy ? t("Loading") : t("Show more")}
                </button>
              )}
            </>
          )}
        </>
      )}
    </AppShell>
  );
}
