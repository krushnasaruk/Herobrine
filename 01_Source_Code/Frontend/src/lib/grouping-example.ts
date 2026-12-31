/**
 * Made-up complaints for the "how grouping works" example on the incidents page.
 *
 * The part scores were recorded from the real duplicate check (local E5 embeddings and the default
 * weights in 01_Source_Code/Backend/app/core/config.py), comparing each complaint with FIRST_REPORT.
 */

export type MatchPart = "meaning" | "place" | "time" | "type";
export type GroupingResult = "joined" | "officer" | "separate";

export const MATCH_PARTS: ReadonlyArray<{ key: MatchPart; name: string; weight: number }> = [
  { key: "meaning", name: "Meaning", weight: 0.45 },
  { key: "place", name: "Place", weight: 0.3 },
  { key: "time", name: "Time", weight: 0.15 },
  { key: "type", name: "Type of problem", weight: 0.1 },
];

export const RESULT_NAMES: Record<GroupingResult, string> = {
  joined: "Joined automatically",
  officer: "An officer decides",
  separate: "Kept separate",
};

export const FIRST_REPORT = {
  text: "Water pipe burst near Vazirabad Chowk, water is flowing on the road since morning",
  place: "Vazirabad Chowk, Nanded",
};

export interface ExampleReport {
  id: string;
  text: string;
  lang: "en" | "mr";
  english?: string;
  place: string;
  parts: Record<MatchPart, number>;
  result: GroupingResult;
  why: string;
}

export const LATER_REPORTS: readonly ExampleReport[] = [
  {
    id: "same",
    text: "The water pipeline near Vazirabad Chowk is broken and water is flowing on the road",
    lang: "en",
    place: "Vazirabad Chowk, Nanded",
    parts: { meaning: 0.9228, place: 1, time: 1, type: 1 },
    result: "joined",
    why: "Different words, but the same leak: same place, same day, same type of problem.",
  },
  {
    id: "marathi",
    text: "वजीराबाद चौकाजवळ पाण्याची पाईप फुटली आहे, रस्त्यावर पाणी वाहत आहे",
    lang: "mr",
    english: "A water pipe has burst near Vazirabad Chowk, water is flowing on the road.",
    place: "Vazirabad Chowk, Nanded",
    parts: { meaning: 0.7713, place: 1, time: 1, type: 1 },
    result: "officer",
    why:
      "The match is high even across languages, but the meaning score is below the 84% needed to " +
      "join without a person. It is marked as a likely duplicate for an officer to confirm.",
  },
  {
    id: "elsewhere",
    text: "Water pipe burst, water is flowing on the road since morning",
    lang: "en",
    place: "Bhokar bus stand",
    parts: { meaning: 0.8259, place: 0, time: 1, type: 1 },
    result: "separate",
    why: "Almost the same words, but another place. It is a different leak and needs its own repair.",
  },
  {
    id: "streetlight",
    text: "Streetlight near Vazirabad Chowk has not been working for three nights",
    lang: "en",
    place: "Vazirabad Chowk, Nanded",
    parts: { meaning: 0.5023, place: 1, time: 1, type: 0 },
    result: "separate",
    why: "Same place, but another problem for another team.",
  },
  {
    id: "vague",
    text: "Water pipe leaking, please send someone",
    lang: "en",
    place: "our area",
    parts: { meaning: 0.6081, place: 0, time: 1, type: 1 },
    result: "officer",
    why: "It could be the same leak, but “our area” does not say where. The system does not guess.",
  },
];

export function matchScore(parts: Record<MatchPart, number>): number {
  return MATCH_PARTS.reduce((sum, part) => sum + part.weight * parts[part.key], 0);
}

export function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}
