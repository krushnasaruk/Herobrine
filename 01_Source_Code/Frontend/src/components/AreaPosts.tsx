"use client";

import React, { useState } from "react";
import Link from "next/link";
import { ArrowBigDown, ArrowBigUp } from "lucide-react";
import { CommunityPhoto } from "@/components/CommunityPhoto";
import { Notice } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { isPast, useCategoryNames } from "@/lib/citizen";
import { useCitizenLanguage } from "@/lib/citizenLanguage";
import { citizenProgress } from "@/lib/format";
import type { AreaPost } from "@/lib/types";

export const canVote = (post: AreaPost) => !post.is_own && !isPast(post.status);

/** Vote for or against a shared complaint. Pressing the same button again removes the vote. */
export function VoteButtons({ post, onChange }: { post: AreaPost; onChange: (post: AreaPost) => void }) {
  const { session, logout } = useAuth();
  const { t } = useCitizenLanguage();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const vote = async (value: 1 | -1) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      onChange(
        await apiFetch<AreaPost>(`/community/posts/${post.post_id}/vote`, {
          method: "PUT",
          token: session?.accessToken,
          body: { value: post.my_vote === value ? 0 : value },
          onUnauthorized: logout,
        }),
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "This did not work");
    } finally {
      setBusy(false);
    }
  };

  if (!canVote(post)) {
    return (
      <p className="text-[14px] text-iron">
        <span className="font-semibold text-ink tabular-nums">{post.score}</span> {t("votes")}
      </p>
    );
  }
  return (
    <div>
      <div className="flex flex-wrap gap-2">
        {(
          [
            [1, "Upvote", post.upvotes, ArrowBigUp],
            [-1, "Downvote", post.downvotes, ArrowBigDown],
          ] as const
        ).map(([value, label, count, Icon]) => (
          <button
            key={value}
            type="button"
            disabled={busy}
            aria-pressed={post.my_vote === value}
            onClick={() => void vote(value)}
            className={`btn px-4 ${post.my_vote === value ? "btn-primary" : "btn-ghost"}`}
          >
            <Icon aria-hidden className="size-5" fill={post.my_vote === value ? "currentColor" : "none"} />
            {t(label)} <span className="tabular-nums">{count}</span>
          </button>
        ))}
      </div>
      {error && (
        <div className="mt-3">
          <Notice tone="error">{t(error)}</Notice>
        </div>
      )}
    </div>
  );
}

/** One shared complaint in a list. */
export function AreaPostCard({
  post,
  rank,
  onChange,
}: {
  post: AreaPost;
  rank?: number;
  onChange: (post: AreaPost) => void;
}) {
  const { session } = useAuth();
  const { t, day } = useCitizenLanguage();
  const { categoryName } = useCategoryNames();
  return (
    <article className="panel flex flex-col">
      {post.has_photo && (
        <CommunityPhoto
          path={`/community/posts/${post.post_id}/photo`}
          token={session?.accessToken}
          alt={t("Photo of the problem")}
          className="mb-4 h-48 w-full rounded-control object-cover"
        />
      )}
      {post.has_completion_photo && (
        <div className="mb-4">
          <CommunityPhoto
            path={`/community/posts/${post.post_id}/completion-photo`}
            token={session?.accessToken}
            alt={t("Completion photo")}
            className="h-40 w-full rounded-control object-cover"
          />
          {post.status === "resolution_proposed" && (
            <p className="mt-1.5 text-[12px] font-medium text-brand">
              {t("Repair reported · awaiting citizen confirmation")}
            </p>
          )}
          {post.status === "reopened" && (
            <p className="mt-1.5 text-[12px] font-medium text-danger">
              {t("Reopened after citizen dispute")}
            </p>
          )}
        </div>
      )}
      <h3 className="text-[17px] leading-6 font-semibold tracking-[-0.015em]">
        <Link href={`/track/area/${post.post_id}`} className="underline-offset-4 hover:underline">
          {rank && <span className="mr-2 text-brand tabular-nums">{rank}</span>}
          {categoryName(post.category_label)}
        </Link>
      </h3>
      <p className="mt-2 line-clamp-3 text-[15px] leading-6 break-words">{post.description}</p>
      <p className="mt-2 text-[13px] leading-5 text-iron">
        {post.is_own ? t("Your complaint") : post.area_name} · {day(post.created_at)} ·{" "}
        {t(citizenProgress(post.status).label)}
      </p>
      <div className="mt-auto pt-4">
        <VoteButtons post={post} onChange={onChange} />
      </div>
    </article>
  );
}
