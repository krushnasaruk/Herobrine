/** Carries the text typed on the dashboard to the report form, once. */
let text = "";

export function startReport(description: string): void {
  text = description.trim();
}

export function takeReportStart(): string {
  const started = text;
  text = "";
  return started;
}
