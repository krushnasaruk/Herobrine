import type { Metadata } from "next";
import Link from "next/link";
import { Camera, Download, MapPin, Vote, WifiOff } from "lucide-react";
import { PublicFrame } from "@/components/PublicFrame";
import { PublicNav } from "@/components/PublicNav";

export const metadata: Metadata = {
  title: "Android app | TakrarSetu",
  description: "Report with a photo from the spot, support your neighbours’ complaints, and work without a signal.",
};

// Set when the team publishes an APK. Until then the page says so instead of showing a dead button.
const DOWNLOAD = process.env.NEXT_PUBLIC_APP_DOWNLOAD_URL?.startsWith("https://")
  ? process.env.NEXT_PUBLIC_APP_DOWNLOAD_URL
  : null;

const POINTS = [
  { icon: Camera, title: "Photo from the spot", body: "The app takes the photo itself, with place and time, so officers can check it." },
  { icon: MapPin, title: "Your village first", body: "Choose your taluka or village and see what neighbours have reported." },
  { icon: Vote, title: "Support a complaint", body: "Vote for the problems that matter most. Officers see the count." },
  { icon: WifiOff, title: "No signal, no problem", body: "The report waits on the phone and is sent once when you are online." },
];

const PITCH: Array<[string, string, string]> = [
  ["en", "See it. Snap it. Get it fixed.", "Report a civic problem in Nanded district in one minute."],
  ["hi", "देखिए। फोटो लीजिए। ठीक करवाइए।", "नांदेड़ जिले की नागरिक समस्या एक मिनट में दर्ज करें।"],
  ["mr", "पहा. फोटो काढा. दुरुस्त करून घ्या.", "नांदेड जिल्ह्यातील नागरी समस्या एका मिनिटात नोंदवा."],
];

export default function AppPage() {
  return (
    <PublicFrame
      nav={<PublicNav />}
      title="TakrarSetu on your phone"
      subtitle="The Android app for citizens. Same account, same complaints as the website."
    >
      {DOWNLOAD ? (
        <div>
          <a href={DOWNLOAD} className="btn btn-primary">
            <Download aria-hidden className="size-5" />
            Download for Android
          </a>
          <p className="mt-3 max-w-[60ch] text-[14px] leading-6 text-iron">
            This is a test version, not from the Play Store. Android asks you to allow the installation.
          </p>
        </div>
      ) : (
        <p className="panel max-w-[66ch] text-[15px] leading-6">
          The app cannot be downloaded yet. Everything it does for reporting also works on this
          website:{" "}
          <Link href="/track/new" className="text-link font-medium">
            report a problem
          </Link>
          .
        </p>
      )}
      <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {POINTS.map(({ icon: Icon, title, body }) => (
          <li key={title} className="panel">
            <Icon aria-hidden strokeWidth={1.5} className="size-7 text-brand" />
            <h2 className="mt-4 text-[19px] font-semibold tracking-[-0.015em]">{title}</h2>
            <p className="mt-2 text-[15px] leading-6 text-iron">{body}</p>
          </li>
        ))}
      </ul>
      <section aria-label="In three languages" className="grid gap-4 lg:grid-cols-3">
        {PITCH.map(([lang, title, body]) => (
          <div key={lang} lang={lang} className="flex min-h-[200px] flex-col justify-end rounded-panel bg-ink p-6 text-white">
            <p className="text-[26px] leading-[1.3] font-semibold">{title}</p>
            <p className="mt-2 text-[15px] leading-7 text-white/80">{body}</p>
          </div>
        ))}
      </section>
    </PublicFrame>
  );
}
