import type { ProactiveRecommendation } from "@/lib/types";

// The official past cases are practice data, and so is every estimate learned from them.
// They stay hidden unless the site is built with NEXT_PUBLIC_SHOW_PRACTICE_DATA=true.
export const SHOW_PRACTICE_DATA = process.env.NEXT_PUBLIC_SHOW_PRACTICE_DATA === "true";

const FROM_ESTIMATES = ["priority_review", "sla_risk_monitoring"];

/** Drops suggestions that rest only on an estimate, and keeps those about real complaints. */
export function realSuggestions(items: ProactiveRecommendation[]): ProactiveRecommendation[] {
  return SHOW_PRACTICE_DATA
    ? items
    : items.filter((item) => !FROM_ESTIMATES.includes(item.recommendation_type));
}
