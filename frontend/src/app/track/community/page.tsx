"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { CommunityPhoto } from "@/components/CommunityPhoto";
import { PublicFrame } from "@/components/PublicFrame";
import { Notice } from "@/components/ui";
import { apiFetch } from "@/lib/api";
import { formatDateTime, humanize } from "@/lib/format";

type Incident = {
  incident_id: string; reference: string; category: string; area: string;
  status: string; department: string | null; last_reported_at: string;
  reports: number; votes: number; confirmations: number;
};
type Comment = { id: string; participant: string; text: string; created_at: string };
type TimelineEvent = { kind: string; summary: string; timestamp: string };
type FollowedIncident = {
  incident_id: string; reference: string; area: string; status: string; my_complaints: string[];
};

function IncidentThread({ issue, token, onChange }: {
  issue: Incident; token: string | null; onChange: () => Promise<void>;
}) {
  const [comments, setComments] = useState<Comment[] | null>(null);
  const [timeline, setTimeline] = useState<TimelineEvent[] | null>(null);
  const [photos, setPhotos] = useState<{ id: string; created_at: string }[] | null>(null);
  const [text, setText] = useState("");
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const endpoint = `/community/incidents/${issue.incident_id}`;

  async function send(action: () => Promise<string>) {
    if (!token || busy) return;
    setBusy(true);
    setError("");
    setFeedback("");
    try {
      setFeedback(await action());
      await onChange();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save your response.");
    } finally {
      setBusy(false);
    }
  }

  const interact = (kind: "vote" | "confirm" | "follow" | "flag" | "comment", active = true) =>
    send(async () => {
      await apiFetch(`${endpoint}/interactions`, {
        method: "POST", token, body: {
          kind, active, text: kind === "comment" ? text : undefined,
          operation_id: kind === "comment" ? crypto.randomUUID() : undefined,
        },
      });
      if (kind === "comment") setText("");
      if (kind === "comment" || kind === "flag") return "Sent for moderation.";
      if (kind !== "follow") return "Saved.";
      return active
        ? "Following. You get a WhatsApp message when this issue is resolved or opened again."
        : "Unfollowed. You get no more messages about this issue.";
    });

  const sendPhoto = (form: HTMLFormElement) =>
    send(async () => {
      const body = new FormData(form);
      body.set("operation_id", crypto.randomUUID());
      await apiFetch(`${endpoint}/photos`, { method: "POST", token, body });
      form.reset();
      return "Photo sent for moderation. It stays hidden until it is approved.";
    });

  return (
    <article className="panel space-y-3">
      <div className="flex flex-wrap justify-between gap-2">
        <h2 className="text-[18px] font-semibold tracking-[-0.015em]">{issue.category}</h2>
        <span>{humanize(issue.status)}</span>
      </div>
      <p>{issue.area} · {issue.reference} · {issue.department?.toUpperCase() || "Routing pending"}</p>
      <p className="text-sm text-iron">Last report {formatDateTime(issue.last_reported_at)}</p>
      <p>{issue.reports} reports · {issue.votes} votes · {issue.confirmations} independent confirmations</p>
      {token && (
        <div className="flex flex-wrap gap-2">
          <button className="btn btn-ghost" disabled={busy} onClick={() => void interact("vote")}>Upvote</button>
          <button className="btn btn-ghost" disabled={busy} onClick={() => void interact("confirm")}>
            Confirm issue
          </button>
          <button className="btn btn-ghost" disabled={busy} onClick={() => void interact("follow")}>Follow</button>
          <button className="btn btn-ghost" disabled={busy} onClick={() => void interact("follow", false)}>
            Unfollow
          </button>
          <button className="btn btn-ghost" disabled={busy} onClick={() => void interact("flag")}>Flag for review</button>
        </div>
      )}
      {error && <Notice tone="error">{error}</Notice>}
      {feedback && <Notice tone="success">{feedback}</Notice>}
      <div className="flex flex-wrap gap-2">
        <button className="btn btn-ghost" onClick={async () => {
          try {
            setComments(await apiFetch<Comment[]>(`${endpoint}/comments`));
          } catch (err) {
            setError(err instanceof Error ? err.message : "Could not load comments.");
          }
        }}>Read comments</button>
        <button className="btn btn-ghost" onClick={async () => {
          try {
            setTimeline(await apiFetch<TimelineEvent[]>(`${endpoint}/timeline`));
          } catch (err) {
            setError(err instanceof Error ? err.message : "Could not load timeline.");
          }
        }}>View safe timeline</button>
        <button className="btn btn-ghost" onClick={async () => {
          try {
            setPhotos(await apiFetch<{ id: string; created_at: string }[]>(`${endpoint}/photos`));
          } catch (err) {
            setError(err instanceof Error ? err.message : "Could not load photos.");
          }
        }}>View approved photos</button>
      </div>
      {photos && (photos.length === 0 ? <p>No approved photos.</p> : (
        <ul className="grid gap-3 sm:grid-cols-2">
          {photos.map((photo) => (
            <li key={photo.id}>
              <CommunityPhoto path={`/community/photos/${photo.id}`}
                alt={`Resident photo of ${issue.category} in ${issue.area}, sent ${formatDateTime(photo.created_at)}`} />
            </li>
          ))}
        </ul>
      ))}
      {timeline && (
        <ul className="space-y-1 border-l-2 border-brand-200 pl-3 text-sm text-iron">
          {timeline.map((ev, idx) => (
            <li key={idx}>
              <span className="font-semibold">{humanize(ev.kind)}</span> · {ev.summary}{" "}
              ({formatDateTime(ev.timestamp)})
            </li>
          ))}
        </ul>
      )}
      {comments && (
        <ul className="space-y-2">
          {comments.map((comment) => <li key={comment.id}>
            <span className="font-semibold">{comment.participant}</span> {comment.text}
          </li>)}
          {comments.length === 0 && <li>No published comments.</li>}
        </ul>
      )}
      {token && <form className="space-y-2" onSubmit={(event) => {
        event.preventDefault();
        void interact("comment");
      }}>
        <label className="block">
          Add a comment
          <textarea className="input mt-1.5" maxLength={500} required value={text}
            onChange={(event) => setText(event.target.value)} />
        </label>
        <button type="submit" className="btn btn-ghost" disabled={busy}>Send comment</button>
      </form>}
      {token && <form className="space-y-2" onSubmit={(event) => {
        event.preventDefault();
        void sendPhoto(event.currentTarget);
      }}>
        <label className="block">
          Add a public photo (JPEG)
          <input className="input mt-1.5" type="file" name="photo" accept="image/jpeg" required />
        </label>
        <p className="text-sm text-iron">
          Do not show faces, number plates or house numbers. Location data is removed, and a moderator checks the photo first.
        </p>
        <button type="submit" className="btn btn-ghost" disabled={busy}>Send photo</button>
      </form>}
    </article>
  );
}

export default function CivicCommunityPage() {
  const [issues, setIssues] = useState<Incident[]>([]);
  const [view, setView] = useState("nearby");
  const [area, setArea] = useState("");
  const [category, setCategory] = useState("");
  const [token, setToken] = useState<string | null>(null);
  const [follows, setFollows] = useState<FollowedIncident[]>([]);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);
  useEffect(() => { setToken(sessionStorage.getItem("takrarsetu.community.token")); }, []);
  const load = useCallback(async () => {
    try {
      setIssues(await apiFetch<Incident[]>(`/community/feed?${new URLSearchParams({ view, area, category })}`));
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load civic incidents.");
    } finally {
      setLoaded(true);
    }
  }, [view, area, category]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!token) {
      setFollows([]);
      return;
    }
    void apiFetch<FollowedIncident[]>("/community/my-follows", { token })
      .then(setFollows)
      .catch(() => setFollows([]));
  }, [token, issues]);

  return (
    <PublicFrame back={{ href: "/track/explore", label: "Local issues" }} title="Civic community">
      {!token && <p>Open a verified WhatsApp evidence link to comment, vote, or confirm an issue.</p>}
      {token && follows.length > 0 && (
        <section className="panel">
          <h2 className="font-semibold">Incidents you are following ({follows.length})</h2>
          <ul className="mt-2 space-y-1 text-sm text-iron">
            {follows.map((item) => (
              <li key={item.incident_id}>
                {item.reference} · {item.area} · {humanize(item.status)}
                {item.my_complaints.map((id) => (
                  <span key={id}> · <Link className="text-link" href={`/track/${id}`}>Your complaint {id}</Link></span>
                ))}
              </li>
            ))}
          </ul>
        </section>
      )}
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="text-[14px] font-medium">Show
          <select className="input mt-1.5" value={view} onChange={(event) => setView(event.target.value)}>
            <option value="nearby">Nearby</option><option value="trending">Trending</option>
            <option value="unresolved">Unresolved</option><option value="resolved">Recently resolved</option>
          </select>
        </label>
        <label className="text-[14px] font-medium">Area<input className="input mt-1.5" value={area} onChange={(event) => setArea(event.target.value)} /></label>
        <label className="text-[14px] font-medium">Category<input className="input mt-1.5" value={category} onChange={(event) => setCategory(event.target.value)} /></label>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {loaded && !error && !issues.length && <p>No public incidents match these filters.</p>}
      {issues.map((issue) => <IncidentThread key={issue.incident_id} issue={issue} token={token} onChange={load} />)}
    </PublicFrame>
  );
}
