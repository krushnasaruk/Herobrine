"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

/** Shows a photo from the API. The page policy allows blob images, not images from another origin. */
export function CommunityPhoto({ path, alt, token }: { path: string; alt: string; token?: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    let objectUrl: string | null = null;
    setUrl(null);
    setFailed(false);
    apiFetch<Blob>(path, { token, responseType: "blob", signal: controller.signal })
      .then((blob) => {
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [path, token]);

  if (failed) return <p className="text-sm text-iron">This photo is not available.</p>;
  if (!url) return <p className="text-sm text-iron">Loading photo…</p>;
  // eslint-disable-next-line @next/next/no-img-element -- a blob URL cannot use the image optimizer
  return <img src={url} alt={alt} className="max-h-80 w-full rounded object-contain" />;
}
