"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

/** The server sends private photos as a download, so the picture is read here and shown as data. */
export function StaffPhoto({
  path,
  type,
  alt,
  token,
  className,
}: {
  path: string;
  type: string;
  alt: string;
  token: string;
  className: string;
}) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    apiFetch<Blob>(path, { token, responseType: "blob" })
      .then((blob) => {
        const reader = new FileReader();
        reader.onload = () => active && setUrl(reader.result as string);
        reader.readAsDataURL(new Blob([blob], { type }));
      })
      .catch(() => undefined); // the text beside the photo stays
    return () => {
      active = false;
    };
  }, [path, type, token]);
  if (!url) return <div className={`skeleton ${className}`} />;
  // eslint-disable-next-line @next/next/no-img-element -- a private file, held as data
  return <img src={url} alt={alt} className={`${className} rounded-control object-cover`} />;
}
