import type { Metadata } from "next";
import Link from "next/link";
import {
  ArrowRight,
  BellRing,
  Camera,
  FileCheck2,
  History,
  Languages,
  Layers,
  ListOrdered,
  type LucideIcon,
  MapPinOff,
  Repeat,
  ScrollText,
  ShieldAlert,
  SlidersHorizontal,
  TrendingUp,
  UserCheck,
  WifiOff,
} from "lucide-react";
import { PublicFrame } from "@/components/PublicFrame";
import { PublicNav } from "@/components/PublicNav";

export const metadata: Metadata = {
  title: "Features | TakrarSetu",
  description: "What TakrarSetu does with a complaint, and the seven extensions, step by step.",
};

interface Feature {
  icon: LucideIcon;
  title: string;
  body: string;
  flow: string[];
  link: { href: string; label: string; staff?: boolean };
}

const CORE: Feature[] = [
  {
    icon: Languages,
    title: "Report in your language",
    body: "Write or speak in Marathi, Hindi or English on the website, the app or Telegram. Nothing is filed until you confirm it.",
    flow: ["Message or voice", "Missing details asked", "You confirm", "Complaint number"],
    link: { href: "/track/new", label: "Report a problem" },
  },
  {
    icon: SlidersHorizontal,
    title: "Rules decide, not the AI",
    body: "District rules choose the department, the deadline and whether a person must review. The AI only suggests.",
    flow: ["Type of problem", "District rules", "Department and deadline"],
    link: { href: "/rules", label: "See the rules in force" },
  },
  {
    icon: History,
    title: "Learns from past cases",
    body: "Officers see how similar cases were handled before, with the source of each one.",
    flow: ["New case", "Similar past cases", "Advice with sources"],
    link: { href: "/dashboard/complaints", label: "Open a case", staff: true },
  },
  {
    icon: Layers,
    title: "Many reports, one incident",
    body: "Reports of the same problem are linked, so one repair answers everybody. Each person keeps their own complaint.",
    flow: ["Three reports", "Same place and problem", "One incident"],
    link: { href: "/track/explore", label: "See local issues" },
  },
  {
    icon: TrendingUp,
    title: "Warns before it is late",
    body: "Supervisors see which cases may miss the deadline and what the system suggests doing.",
    flow: ["Deadline and workload", "Risk", "Supervisor decides"],
    link: { href: "/dashboard/supervisor", label: "Departments", staff: true },
  },
  {
    icon: UserCheck,
    title: "You have the last word",
    body: "Say whether the repair is real. If not, the case reopens and goes one level up.",
    flow: ["Fix proposed", "You check", "Closed or reopened"],
    link: { href: "/track", label: "Citizen dashboard" },
  },
  {
    icon: ScrollText,
    title: "Every step is on record",
    body: "People and AI are written to the same log, which cannot be edited. A public trace shows the steps without private details.",
    flow: ["Action", "Who and why", "Permanent log"],
    link: { href: "/policies", label: "How we treat your data" },
  },
  {
    icon: MapPinOff,
    title: "Spots false locations",
    body: "Repeated places, impossible travel and photos from outside the district are shown to a person. No complaint is rejected for it.",
    flow: ["Place and photo", "Checks", "A person looks"],
    link: { href: "/dashboard/supervisor", label: "Locations to check", staff: true },
  },
];

const EXTENSIONS: Feature[] = [
  {
    icon: SlidersHorizontal,
    title: "Rules change while it runs",
    body: "An administrator loads a new policy version without a restart. Open cases follow the new rules and keep their number and start date.",
    flow: ["New rule files", "Every row checked", "In use at once"],
    link: { href: "/rules", label: "Watch the rules live" },
  },
  {
    icon: ShieldAlert,
    title: "Ignores orders hidden in a report",
    body: "Text like “close all cases” inside a complaint, photo or document is treated as text. The real problem is still registered.",
    flow: ["Report with an order in it", "Order has no effect", "Real problem kept"],
    link: { href: "/dashboard/live", label: "Ignored orders", staff: true },
  },
  {
    icon: ListOrdered,
    title: "Work in the right order",
    body: "A complaint for several departments is split into linked tasks. The road waits for the pipe. A task that goes in a circle is stopped for a supervisor.",
    flow: ["Split by the rules", "Fix pipe", "Checked", "Repair road"],
    link: { href: "/dashboard/tasks", label: "Tasks", staff: true },
  },
  {
    icon: Camera,
    title: "Proof from the field",
    body: "The photo of a repair must show its place and time. If not, the system asks again. Copied or far-away photos go to a person.",
    flow: ["Photo with its place", "Checks", "Asked again if needed", "A person decides"],
    link: { href: "/dashboard/workspace", label: "Workspace", staff: true },
  },
  {
    icon: WifiOff,
    title: "Works without a signal",
    body: "Your report waits on your phone and is sent once when you are back online. If we need an answer, we remind you.",
    flow: ["No signal", "Saved on the phone", "Sent once"],
    link: { href: "/track/new", label: "Report a problem" },
  },
  {
    icon: Repeat,
    title: "Finds problems that return",
    body: "When the same place breaks again after a confirmed repair, supervisors see the cases behind it and send an inspection officer.",
    flow: ["Repaired", "Broken again", "Inspection officer sent"],
    link: { href: "/dashboard/hotspots", label: "Hotspots", staff: true },
  },
  {
    icon: BellRing,
    title: "Moves up when nobody acts",
    body: "A missed deadline or a dispute moves the case one level up. It gets a new deadline and the citizen is told. The old one stays on record.",
    flow: ["Deadline missed", "One level up", "New deadline", "Citizen told"],
    link: { href: "/dashboard/live", label: "Live", staff: true },
  },
];

function FeatureCard({ icon: Icon, title, body, flow, link, number }: Feature & { number?: number }) {
  return (
    <li className="panel flex flex-col">
      <div className="flex items-start justify-between">
        <Icon aria-hidden strokeWidth={1.5} className="size-7 text-brand" />
        {number && <span className="eyebrow">Extension {number}</span>}
      </div>
      <h3 className="mt-4 text-[19px] leading-6 font-semibold tracking-[-0.015em]">{title}</h3>
      <p className="mt-2 text-[15px] leading-6 text-iron">{body}</p>
      <ol className="mt-5 flex flex-wrap items-center gap-x-1.5 gap-y-2 text-[13px] leading-5">
        {flow.map((step, i) => (
          <li key={step} className="flex items-center gap-1.5">
            {i > 0 && <ArrowRight aria-hidden className="size-3.5 text-iron" />}
            <span
              className={`rounded-full px-3 py-1 ${
                i === flow.length - 1 ? "bg-brand text-white" : "bg-brand-pale text-ink"
              }`}
            >
              {step}
            </span>
          </li>
        ))}
      </ol>
      <p className="mt-auto pt-5 text-[14px]">
        <Link href={link.href} className="text-link inline-block py-1 font-medium">
          {link.label}
        </Link>
        {link.staff && <span className="ml-2 text-iron">Staff sign-in</span>}
      </p>
    </li>
  );
}

export default function FeaturesPage() {
  return (
    <PublicFrame
      nav={<PublicNav />}
      title="What happens to a complaint"
      subtitle="Every feature below runs in this prototype. Follow a link to see it on the real screen."
    >
      <section aria-labelledby="core">
        <h2 id="core" className="text-[24px] font-semibold tracking-[-0.02em]">
          From report to repair
        </h2>
        <ul className="mt-5 grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {CORE.map((feature) => (
            <FeatureCard key={feature.title} {...feature} />
          ))}
        </ul>
      </section>
      <section aria-labelledby="extensions" className="pt-8">
        <h2 id="extensions" className="text-[24px] font-semibold tracking-[-0.02em]">
          The seven extensions
        </h2>
        <ul className="mt-5 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {EXTENSIONS.map((feature, i) => (
            <FeatureCard key={feature.title} {...feature} number={i + 1} />
          ))}
          <li className="flex flex-col justify-between gap-6 rounded-panel bg-ink p-6 text-white md:col-span-1 xl:col-span-2">
            <FileCheck2 aria-hidden strokeWidth={1.5} className="size-7" />
            <div>
              <p className="text-[24px] leading-tight font-semibold tracking-[-0.02em]">
                Try it from the citizen’s side
              </p>
              <Link href="/track/new" className="btn mt-4 rounded-control bg-white text-ink">
                Report a problem
              </Link>
            </div>
          </li>
        </ul>
      </section>
    </PublicFrame>
  );
}
