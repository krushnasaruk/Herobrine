import React from "react";
import type { AreaCounts } from "@/lib/collector";

export function CountTable({ rows, label }: { rows: AreaCounts[]; label: string }) {
  if (rows.length === 0) return <p className="text-[15px] text-iron">No complaints yet.</p>;
  return (
    <div className="max-h-[480px] overflow-auto" tabIndex={0} role="region" aria-label={label}>
      <table className="data-table min-w-[420px]">
        <thead>
          <tr>
            <th scope="col">Name</th>
            <th scope="col">Open</th>
            <th scope="col">Late</th>
            <th scope="col">Escalated</th>
            <th scope="col">All</th>
          </tr>
        </thead>
        <tbody className="tabular-nums">
          {rows.map((row) => (
            <tr key={row.name}>
              <th scope="row">{row.name}</th>
              <td>{row.open}</td>
              <td className={row.late ? "font-semibold text-danger" : ""}>{row.late}</td>
              <td>{row.escalated}</td>
              <td>{row.total}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
