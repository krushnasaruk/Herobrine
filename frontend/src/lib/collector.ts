/* Sorting and grouping for the collector's pages. No requests and no React here. */

export interface Counts {
  total: number;
  open: number;
  late: number;
  escalated: number;
  reopened?: number;
}

export interface AreaCounts extends Counts {
  name: string;
}

interface CaseFacts {
  complaint_id: string;
  owner_id: string | null;
  level: number;
  due_at: string | null;
  late: boolean;
  sensitive: boolean;
  dispute_count?: number;
}

/** Why a case is on the critical list, most serious first. */
export const MATTERS = [
  ["help", "Help queue"],
  ["sensitive", "Sensitive"],
  ["reopened", "Reopened twice or more"],
  ["late", "Late"],
  ["raised", "Moved up"],
] as const;
export type Matter = (typeof MATTERS)[number][0];

/** The server returns at most this many cases per list. */
export const CASE_LIMIT = 50;

/** These are also the only cases that the server lets a collector open. */
export function mattersOf(item: CaseFacts): Matter[] {
  const help = item.level === 3 && !item.owner_id;
  const found: Record<Matter, boolean> = {
    help,
    sensitive: item.sensitive,
    reopened: (item.dispute_count ?? 0) >= 2,
    late: item.late,
    raised: item.level > 0 && !help,
  };
  return MATTERS.map(([key]) => key).filter((key) => found[key]);
}

const LABEL = Object.fromEntries(MATTERS) as Record<Matter, string>;

/** The reasons in words, without those that a case row already shows. */
export function matterTags(item: CaseFacts): string[] {
  return mattersOf(item)
    .filter((key) => key !== "late" && key !== "raised")
    .map((key) => LABEL[key]);
}

/** Joins several case lists into one, each case once, the most serious first. */
export function criticalCases<T extends CaseFacts>(...lists: T[][]): T[] {
  const cases = new Map(lists.flat().map((item) => [item.complaint_id, item]));
  const rank = (item: T) => MATTERS.findIndex(([key]) => key === mattersOf(item)[0]);
  return [...cases.values()]
    .filter((item) => mattersOf(item).length > 0)
    .sort(
      (a, b) =>
        rank(a) - rank(b) ||
        b.level - a.level ||
        (a.due_at ?? "9").localeCompare(b.due_at ?? "9") ||
        a.complaint_id.localeCompare(b.complaint_id),
    );
}

/** The 16 talukas with a rough place on a grid, north at the top. It is a sketch, not a survey map. */
export const TALUKA_GRID: ReadonlyArray<{ name: string; row: number; column: number }> = [
  { name: "Mahur", row: 1, column: 3 },
  { name: "Kinwat", row: 1, column: 4 },
  { name: "Hadgaon", row: 2, column: 2 },
  { name: "Himayatnagar", row: 2, column: 3 },
  { name: "Ardhapur", row: 3, column: 1 },
  { name: "Bhokar", row: 3, column: 3 },
  { name: "Nanded", row: 4, column: 1 },
  { name: "Mudkhed", row: 4, column: 2 },
  { name: "Umri", row: 4, column: 3 },
  { name: "Dharmabad", row: 4, column: 4 },
  { name: "Loha", row: 5, column: 1 },
  { name: "Naigaon", row: 5, column: 3 },
  { name: "Biloli", row: 5, column: 4 },
  { name: "Kandhar", row: 6, column: 1 },
  { name: "Mukhed", row: 6, column: 2 },
  { name: "Degloor", row: 6, column: 3 },
];

/** Splits the areas of the server into all 16 talukas, also those without complaints, and the rest. */
export function splitAreas(areas: AreaCounts[]): { talukas: AreaCounts[]; others: AreaCounts[] } {
  const short = (name: string) => name.replace(/ Taluka$/, "");
  const known = new Set(TALUKA_GRID.map((tile) => tile.name));
  const byName = new Map(areas.map((area) => [short(area.name), area]));
  return {
    talukas: TALUKA_GRID.map(({ name }) => ({
      ...(byName.get(name) ?? { total: 0, open: 0, late: 0, escalated: 0 }),
      name,
    })),
    others: areas.filter((area) => !known.has(short(area.name))),
  };
}

/** Share in whole percent, or null when there is nothing to divide. */
export function percent(part: number, whole: number): number | null {
  return whole > 0 ? Math.round((part / whole) * 100) : null;
}

/** 0 for none, then 1 to 3 for a low, middle or high share of the largest value. */
export function shade(value: number, max: number): 0 | 1 | 2 | 3 {
  if (value <= 0 || max <= 0) return 0;
  return Math.min(3, Math.ceil((value / max) * 3)) as 1 | 2 | 3;
}
