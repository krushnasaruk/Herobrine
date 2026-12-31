"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { AppShell } from "@/components/AppShell";
import { canVote, VoteButtons } from "@/components/AreaPosts";
import { CommunityPhoto } from "@/components/CommunityPhoto";
import { Progress } from "@/components/Progress";
import { Facts, ListSkeleton, Notice, Panel } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useCategoryNames } from "@/lib/citizen";
import { useCitizenLanguage } from "@/lib/citizenLanguage";
import type { AreaPost } from "@/lib/types";

export default function AreaPostPage() {
  const { postId } = useParams<{ postId: string }>();
  const { session, logout } = useAuth();
  const { t, day } = useCitizenLanguage();
  const { categoryName } = useCategoryNames();
  const [post, setPost] = useState<AreaPost | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [flag, setFlag] = useState<"no" | "asking" | "sending" | "done">("no");
  const token = session?.accessToken;

  const load = useCallback(async () => {
    if (!token) return;
    try {
      setPost(await apiFetch<AreaPost>(`/community/posts/${encodeURIComponent(postId)}`, { token, onUnauthorized: logout }));
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "This did not work");
    }
  }, [token, postId, logout]);

  useEffect(() => {
    void load();
  }, [load]);

  const sendFlag = async () => {
    setFlag("sending");
    try {
      await apiFetch(`/community/posts/${postId}/flag-photo`, { method: "POST", token, onUnauthorized: logout });
      setFlag("done");
      setError(null);
    } catch (err) {
      setFlag("no");
      setError(err instanceof ApiError ? err.message : "This did not work");
    }
  };

  return (
    <AppShell
      allowedRoles={["student"]}
      back={{ href: "/track/area", label: t("My area") }}
      title={post ? categoryName(post.category_label) : t("Shared complaint")}
      subtitle={post && `${post.area_name} · ${t("The reporter and the exact place are hidden.")}`}
      lead={
        post && (
          <div className="max-w-[900px]">
            <Progress status={post.status} />
          </div>
        )
      }
    >
      {error && (
        <Notice tone="error" onRetry={post ? undefined : () => void load()}>
          {t(error)}
        </Notice>
      )}
      {!post ? (
        !error && <ListSkeleton label={t("Loading")} />
      ) : (
        <div className="grid gap-x-14 gap-y-10 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
          <div>
            {post.has_photo && (
              <CommunityPhoto
                path={`/community/posts/${post.post_id}/photo`}
                token={token}
                alt={t("Photo of the problem")}
                className="mb-5 max-h-[520px] w-full rounded-panel bg-surface object-contain"
              />
            )}
            {post.has_completion_photo && (
              <div className="mb-5">
                <p className="mb-2 text-[14px] font-semibold">
                  {t("Completion photo")}
                  {post.status === "resolution_proposed"
                    ? ` · ${t("Repair reported · awaiting citizen confirmation")}`
                    : post.status === "reopened"
                      ? ` · ${t("Reopened after citizen dispute")}`
                      : ""}
                </p>
                <CommunityPhoto
                  path={`/community/posts/${post.post_id}/completion-photo`}
                  token={token}
                  alt={t("Completion photo")}
                  className="max-h-[420px] w-full rounded-panel bg-surface object-contain"
                />
              </div>
            )}
            <p className="max-w-[70ch] text-[17px] leading-8 break-words whitespace-pre-wrap">{post.description}</p>
            {post.has_photo && !post.is_own && (
              <div className="mt-6 border-t border-brand-100 pt-5">
                {flag === "done" ? (
                  <Notice tone="success">{t("Thank you. An officer will check this photo.")}</Notice>
                ) : flag === "no" ? (
                  <button type="button" onClick={() => setFlag("asking")} className="btn btn-ghost">
                    {t("Flag photo")}
                  </button>
                ) : (
                  <div>
                    <h2 className="text-[17px] font-semibold">{t("Flag this photo?")}</h2>
                    <p className="mt-1 max-w-[65ch] text-[15px] leading-6 text-iron">
                      {t(
                        "Flag it if it shows a face, a number plate or something that should not be public. An officer decides whether to hide it.",
                      )}
                    </p>
                    <div className="mt-4 flex flex-wrap gap-3">
                      <button
                        type="button"
                        disabled={flag === "sending"}
                        onClick={() => void sendFlag()}
                        className="btn btn-primary"
                      >
                        {t("Flag photo")}
                      </button>
                      <button type="button" onClick={() => setFlag("no")} className="btn btn-ghost">
                        {t("Cancel")}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
          <div className="space-y-8">
            <Panel
              title={canVote(post) ? t("Is this a real problem here?") : t("Support")}
              note={
                canVote(post)
                  ? t("Votes help officers choose what to fix first. They never close a complaint.")
                  : t(
                      post.is_own
                        ? "This is your complaint, so you cannot vote on it."
                        : "Voting has ended because the complaint is finished.",
                    )
              }
            >
              <VoteButtons post={post} onChange={setPost} />
            </Panel>
            <Facts
              items={[
                [t("Reported"), day(post.created_at)],
                [t("Department"), t(post.department_name ?? "Not chosen yet")],
              ]}
            />
          </div>
        </div>
      )}
    </AppShell>
  );
}
