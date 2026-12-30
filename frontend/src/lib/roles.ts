import type { Role } from "./types.ts";

export const ROLE_LABEL: Record<Role, string> = {
  student: "Citizen",
  officer: "Officer",
  supervisor: "Supervisor",
  admin: "Administrator",
  authority_head: "Senior officer",
  collector: "District collector",
};

export function isSenior(role: Role): boolean {
  return role === "authority_head" || role === "collector";
}

/** The first page of a role. */
export function homeFor(role: Role): string {
  if (role === "student") return "/track";
  return isSenior(role) ? "/dashboard/district" : "/dashboard";
}

/** Where to go after sign-in. Only a path on this website is accepted, never another address. */
export function afterSignIn(role: Role, search: string): string {
  const next = new URLSearchParams(search).get("next");
  if (!next || !/^\/(track|dashboard)(\/[\w-]+)*$/.test(next)) return homeFor(role);
  return next.startsWith("/track") === (role === "student") ? next : homeFor(role);
}
