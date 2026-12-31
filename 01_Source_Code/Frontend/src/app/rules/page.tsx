import type { Metadata } from "next";
import { LiveRulesView } from "@/components/LiveRulesView";
import { PublicFrame } from "@/components/PublicFrame";
import { PublicNav } from "@/components/PublicNav";

export const metadata: Metadata = {
  title: "Rules in force | TakrarSetu",
  description: "The department, deadline and questions for each type of problem, as they are right now.",
};

export default function RulesPage() {
  return (
    <PublicFrame
      nav={<PublicNav />}
      title="Rules in force"
      subtitle="Who handles each type of problem, by when, and what proof is needed. When the district changes a rule, it changes here at once."
    >
      <LiveRulesView />
    </PublicFrame>
  );
}
