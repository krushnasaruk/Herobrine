import type { Role } from "./types.ts";

export const ROLE_LABEL: Record<Role, string> = {
  student: "Citizen",
  officer: "Local officer",
  supervisor: "Local supervisor",
  admin: "System administrator",
  authority_head: "Authority head",
  collector: "Collector",
};

/** Where a case is after 0, 1, 2 and 3 missed deadlines. */
export const LEVELS = ["With the officer", "With a supervisor", "With an authority head", "In the human help queue"];

/** Every staff role, lowest authority first, as developers choose it to look around. */
export const STAFF_ROLES = ["officer", "supervisor", "authority_head", "collector", "admin"] as const;

export function isSenior(role: Role): boolean {
  return role === "authority_head" || role === "collector";
}

/** The first page of a role. */
export function homeFor(role: Role): string {
  if (role === "student") return "/track";
  if (role === "admin") return "/dashboard/admin";
  return isSenior(role) ? "/dashboard/district" : "/dashboard";
}

/** Where to go after sign-in. Only a path on this website is accepted, never another address. */
export function afterSignIn(role: Role, search: string): string {
  const next = new URLSearchParams(search).get("next");
  if (!next || !/^\/(track|dashboard)(\/[\w-]+)*$/.test(next)) return homeFor(role);
  return next.startsWith("/track") === (role === "student") ? next : homeFor(role);
}
