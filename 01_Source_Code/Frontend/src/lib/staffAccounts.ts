import type { CanonicalRole } from "./types.ts";

export type StaffLevel = Exclude<CanonicalRole, "citizen" | "system_admin">;

export interface AreaChoice {
  unit_id: string;
  name: string;
  unit_type: string;
  parent_id: string | null;
  roles: StaffLevel[];
}

/** Where a missing gram panchayat or municipal body may be added. */
export interface AreaParent {
  unit_id: string;
  name: string;
  unit_type: string;
  adds: "gram_panchayat" | "urban_local_body";
}

export interface StaffAccount {
  username: string;
  display_name: string;
  canonical_role: StaffLevel;
  department_code: string | null;
  area: string | null;
  must_change_password: boolean;
  is_active: boolean;
  created_by: string;
  created_at: string;
}

export interface StaffAccounts {
  roles: StaffLevel[];
  areas: AreaChoice[];
  parents: AreaParent[];
  accounts: StaffAccount[];
}

export type WorksFor = "gram_panchayat" | "municipal";

const MUNICIPAL = new Set(["urban_local_body", "municipal_zone", "ward"]);

/** What kinds of places the caller can post a local officer to. */
export function worksForChoices({ areas, parents }: StaffAccounts): WorksFor[] {
  const places = areas.filter((area) => area.roles.includes("local_officer"));
  const rural =
    places.some((area) => !MUNICIPAL.has(area.unit_type)) || parents.some((p) => p.adds === "gram_panchayat");
  const town =
    places.some((area) => MUNICIPAL.has(area.unit_type)) || parents.some((p) => p.adds === "urban_local_body");
  return [...(rural ? (["gram_panchayat"] as const) : []), ...(town ? (["municipal"] as const) : [])];
}

/** The places for a level. For an officer, only one kind, and only below the chosen taluka or town. */
export function placesFor(
  areas: AreaChoice[],
  role: StaffLevel,
  worksFor: WorksFor | null = null,
  inside: string | null = null,
): AreaChoice[] {
  const parentOf = new Map(areas.map((area) => [area.unit_id, area.parent_id]));
  const isInside = (area: AreaChoice) => {
    for (let id: string | null | undefined = area.parent_id; id; id = parentOf.get(id)) {
      if (id === inside) return true;
    }
    return false;
  };
  return areas.filter(
    (area) =>
      area.roles.includes(role) &&
      (!worksFor || MUNICIPAL.has(area.unit_type) === (worksFor === "municipal")) &&
      (!inside || isInside(area)),
  );
}
