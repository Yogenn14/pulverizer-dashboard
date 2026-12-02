import { severity } from "../api.js";

export function ConfidenceBar({ value, sev }) {
  return (
    <div className="conf">
      <div className="conf-track">
        <div className={`conf-fill sev-${sev}`} style={{ width: `${Math.min(100, value)}%` }} />
      </div>
      <span className="mono">{value.toFixed(1)}%</span>
    </div>
  );
}

export function Probabilities({ probabilities, current }) {
  const entries = Object.entries(probabilities || {}).sort((a, b) => b[1] - a[1]);
  if (!entries.length) return null;
  return (
    <div className="probs">
      {entries.map(([cls, p]) => (
        <div key={cls} className={`prob-row ${cls === current ? "current" : ""}`}>
          <span className="prob-label">{cls}</span>
          <div className="prob-track">
            <div className={`prob-fill sev-${severity(cls)}`} style={{ width: `${p}%` }} />
          </div>
          <span className="mono prob-val">{p.toFixed(0)}%</span>
        </div>
      ))}
    </div>
  );
}

export default function StatusCard({ problem, solution, confidence, probabilities, title = "Predicted condition" }) {
  const sev = severity(problem);
  return (
    <section className={`card status sev-border-${sev}`}>
      <div className="card-label">{title}</div>
      <div className={`problem sev-text-${sev}`}>{problem}</div>
      <div className="solution">
        <span className="card-label">Recommended action</span>
        <p>{solution}</p>
      </div>
      <div className="card-label">Model confidence</div>
      <ConfidenceBar value={confidence} sev={sev} />
      <div className="card-label" style={{ marginTop: 18 }}>Class probabilities</div>
      <Probabilities probabilities={probabilities} current={problem} />
    </section>
  );
}
