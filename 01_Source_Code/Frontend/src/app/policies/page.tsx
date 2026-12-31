import type { Metadata } from "next";
import { PublicFrame } from "@/components/PublicFrame";
import { PublicNav } from "@/components/PublicNav";

export const metadata: Metadata = {
  title: "Privacy and rules | TakrarSetu",
  description: "What TakrarSetu stores, who sees it, and the rules for using it.",
};

const SECTIONS: Array<{ id: string; title: string; points: string[] }> = [
  {
    id: "stored",
    title: "What we store",
    points: [
      "Your complaint: the text, the place, the type of problem, and photos or voice notes you send.",
      "How to reach you: your WhatsApp or Telegram ID. For an account, our database keeps the account number that Google Firebase gives us and, from the app, your mobile number. We use it to show you the complaints you made by phone call. We do not check that the number is yours.",
      "For a photo taken in the app: the position and time, so an officer can check it. The copy that others see has no hidden position data.",
      "Google Firebase keeps the email address or username and the password of your account, and your name when you use Google sign-in. We never see your password.",
    ],
  },
  {
    id: "seen",
    title: "Who sees it",
    points: [
      "Officers of the department that handles your complaint, with your contact details masked.",
      "The collector and authority heads see cases in their area, without who reported them.",
      "Neighbours see a complaint only if you chose to share it. Phone numbers and emails in the text are hidden.",
      "Confidential types, such as women’s safety or child protection, are never shown to neighbours. A person always decides them.",
    ],
  },
  {
    id: "ai",
    title: "What AI does",
    points: [
      "It reads the text, suggests a type, finds similar cases and writes a short summary. The text is sent to an AI service for this.",
      "Fixed district rules choose the department and deadline. AI cannot reject, close or hide a complaint.",
      "Every AI step is recorded as AI, separate from what people did.",
    ],
  },
  {
    id: "use",
    title: "Fair use",
    points: [
      "Report real problems in Nanded district. Do not write private details of other people.",
      "Repeated reports of one place, or photos from somewhere else, are marked for an officer to check. That alone never rejects a complaint.",
      "Orders written inside a complaint, such as “close this case”, have no effect.",
      "In danger, call 112. This service is not for emergencies.",
    ],
  },
  {
    id: "rights",
    title: "Your choices",
    points: [
      "Say no to a proposed repair, and the case is opened again.",
      "Choose your language and turn alerts on or off under “Alert settings”.",
      "Records of decisions are kept so that nobody can quietly change them.",
      "This is a hackathon prototype, not a government service. Please do not send real confidential information. To have your data deleted, ask the project team that gave you the link.",
    ],
  },
];

export default function PoliciesPage() {
  return (
    <PublicFrame
      nav={<PublicNav />}
      title="Privacy and rules"
      subtitle="What this prototype stores, who sees it, and how to use it fairly. Last changed 30 December 2026."
    >
      <div className="max-w-[820px]">
        {SECTIONS.map(({ id, title, points }) => (
          <section key={id} id={id} className="scroll-mt-6 border-t border-brand-100 py-7 first:border-t-0 first:pt-0">
            <h2 className="text-[22px] font-semibold tracking-[-0.02em]">{title}</h2>
            <ul className="mt-3 list-disc space-y-2 pl-5 text-[16px] leading-7">
              {points.map((point) => (
                <li key={point}>{point}</li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </PublicFrame>
  );
}
