import { useEffect, useMemo, useState } from "react";
import { api, prettify, severity } from "../api.js";

export default function AuditLog() {
  const [log, setLog] = useState({ columns: [], rows: [] });
  const [filter, setFilter] = useState("all");
  const [auto, setAuto] = useState(true);

  useEffect(() => {
    const load = () => api.logs(300).then(setLog).catch(() => {});
    load();
    if (!auto) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [auto]);

  const problemIdx = log.columns.indexOf("Predicted_Problem");
  const problems = useMemo(
    () => [...new Set(log.rows.map((r) => r[problemIdx]))].filter(Boolean),
    [log, problemIdx]
  );
  const rows = filter === "all" ? log.rows : log.rows.filter((r) => r[problemIdx] === filter);

  return (
    <section className="card">
      <div className="card-head">
        <div className="card-label">Diagnostic audit trail ({rows.length} rows shown)</div>
        <div className="row-gap">
          <select value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="all">All conditions</option>
            {problems.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
          <label className="check">
            <input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> Auto-refresh
          </label>
          <a className="btn primary" href="/api/logs/download">Download CSV</a>
        </div>
      </div>
      <div className="table-wrap">
        <table className="table log">
          <thead>
            <tr>{log.columns.map((c) => <th key={c}>{prettify(c)}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i}>
                {r.map((cell, j) => (
                  <td key={j} className={j === problemIdx ? `sev-text-${severity(cell)}` : j === 0 ? "mono nowrap" : ""}>
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {!rows.length && <p className="muted center">No log entries yet.</p>}
      </div>
    </section>
  );
}
