"use client";

import React, { useEffect, useRef, useState } from "react";
import { Camera, MapPin } from "lucide-react";
import { Notice } from "@/components/ui";
import { useCitizenLanguage } from "@/lib/citizenLanguage";

/** The server refuses a less exact place and an older photo for the area feed. */
const MAX_ACCURACY_M = 200;
const MAX_AGE_MS = 24 * 3_600_000;
const MAX_SIDE_PX = 2000;

export interface SpotPhotoValue {
  image: Blob;
  takenAt: string;
  /** Missing when the browser could not find an exact place. */
  place: { latitude: number; longitude: number; accuracy: number } | null;
}

/** Draws the picture again as a smaller JPEG, which also drops everything hidden in the file. */
async function toJpeg(file: File): Promise<Blob> {
  const picture = await createImageBitmap(file, { imageOrientation: "from-image" });
  const scale = Math.min(1, MAX_SIDE_PX / Math.max(picture.width, picture.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(picture.width * scale);
  canvas.height = Math.round(picture.height * scale);
  canvas.getContext("2d")?.drawImage(picture, 0, 0, canvas.width, canvas.height);
  picture.close();
  return new Promise((resolve, reject) =>
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("No image"))), "image/jpeg", 0.85),
  );
}

function findPlace(): Promise<SpotPhotoValue["place"]> {
  return new Promise((resolve) => {
    if (!navigator.geolocation) return resolve(null);
    navigator.geolocation.getCurrentPosition(
      ({ coords }) =>
        resolve(
          coords.accuracy <= MAX_ACCURACY_M
            ? { latitude: coords.latitude, longitude: coords.longitude, accuracy: coords.accuracy }
            : null,
        ),
      () => resolve(null),
      { enableHighAccuracy: true, timeout: 15_000, maximumAge: 0 },
    );
  });
}

/** Shows a picture that is still in this browser. */
export function LocalPhoto({ image, alt, className }: { image: Blob; alt: string; className: string }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    const next = URL.createObjectURL(image);
    setUrl(next);
    return () => URL.revokeObjectURL(next);
  }, [image]);
  // eslint-disable-next-line @next/next/no-img-element -- a blob URL cannot use the image optimizer
  return url ? <img src={url} alt={alt} className={className} /> : null;
}

/** A photo of the problem, with the place where the citizen stands. */
export function SpotPhoto({
  value,
  onChange,
  placeRequired,
}: {
  value: SpotPhotoValue | null;
  onChange: (value: SpotPhotoValue | null) => void;
  placeRequired: boolean;
}) {
  const { t, dayAndTime } = useCitizenLanguage();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const locate = async (photo: Omit<SpotPhotoValue, "place">) => {
    setBusy(true);
    onChange({ ...photo, place: await findPlace() });
    setBusy(false);
  };

  const add = async (file: File) => {
    setError(null);
    const takenAt = Math.min(file.lastModified, Date.now());
    if (Date.now() - takenAt > MAX_AGE_MS) {
      setError("This photo is older than one day. Take a new one.");
      return;
    }
    setBusy(true);
    try {
      await locate({ image: await toJpeg(file), takenAt: new Date(takenAt).toISOString() });
    } catch {
      setError("This picture could not be read. Use a JPEG or PNG photo.");
      setBusy(false);
    }
  };

  return (
    <div>
      <input
        ref={input}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        capture="environment"
        className="sr-only"
        tabIndex={-1}
        aria-label={t("Photo of the problem")}
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) void add(file);
          e.target.value = "";
        }}
      />
      {value && (
        <div className="mb-4 flex flex-wrap items-start gap-4">
          <LocalPhoto image={value.image} alt={t("Your photo")} className="size-28 rounded-control object-cover" />
          <div className="min-w-0 flex-[1_1_220px] text-[14px] leading-6">
            <p className="flex items-center gap-1.5 text-[15px] font-semibold">
              <MapPin aria-hidden className="size-4 shrink-0 text-brand" />
              {busy ? t("Finding your location…") : value.place ? t("Location saved") : t("Exact place not found")}
            </p>
            <p className="text-iron">
              {dayAndTime(value.takenAt)}
              {value.place && ` · ${t("Within {} m", Math.ceil(value.place.accuracy))}`}
            </p>
            {!value.place && !busy && (
              <>
                {placeRequired && (
                  <p className="mt-1 text-iron">
                    {t("Your complaint needs the exact place. Allow location for this website and try again. If this computer cannot find it, use your phone.")}
                  </p>
                )}
                <button type="button" onClick={() => void locate(value)} className="text-link py-1 font-medium">
                  {t("Find my place again")}
                </button>
              </>
            )}
          </div>
        </div>
      )}
      {error && (
        <div className="mb-4">
          <Notice tone="error">{t(error)}</Notice>
        </div>
      )}
      <div className="flex flex-wrap gap-3">
        <button type="button" disabled={busy} onClick={() => input.current?.click()} className="btn btn-ghost">
          <Camera aria-hidden className="size-4" />
          {busy ? t("Please wait") : value ? t("Take it again") : t("Add a photo")}
        </button>
        {value && !busy && (
          <button type="button" onClick={() => onChange(null)} className="btn text-link">
            {t("Remove photo")}
          </button>
        )}
      </div>
    </div>
  );
}
