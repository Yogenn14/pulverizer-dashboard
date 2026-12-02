import { useEffect, useRef, useState } from "react";
import { api, prettify } from "../api.js";

function Metric({ label, value }) {
  return (
    <div className="metric">
      <div className="card-label">{label}</div>
      <div className="metric-value mono">{value}</div>
    </div>
  );
}

export default function ModelPanel({ onModelChanged }) {
  const [info, setInfo] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [drag, setDrag] = useState(false);
  const [cmVersion, setCmVersion] = useState(Date.now());
  const input = useRef();

  const load = () => api.model().then(setInfo).catch((e) => setMsg({ type: "error", text: e.message }));
  useEffect(() => { load(); }, []);

  const upload = async (file) => {
    if (!file) return;
    setBusy(true);
    setMsg(null);
    try {
      const res = await api.train(file);
      setInfo(res);
      setCmVersion(Date.now());
      onModelChanged?.();
      const acc = res.metrics.accuracy;
      setMsg({
        type: "ok",
        text: `Trained on ${res.metrics.rows} rows from "${file.name}"` + (acc != null ? ` — test accuracy ${(acc * 100).toFixed(2)}%` : ""),
      });
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };

  const reset = async () => {
    setBusy(true);
    try {
      setInfo(await api.resetModel());
      setCmVersion(Date.now());
      onModelChanged?.();
      setMsg({ type: "ok", text: "Model retrained on the built-in baseline dataset." });
    } catch (e) {
      setMsg({ type: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  if (!info) return <div className="card empty">Loading model…</div>;
  const m = info.metrics || {};
  const report = m.report || {};
  const classRows = Object.entries(report).filter(([k]) => !["accuracy", "macro avg", "weighted avg"].includes(k));

  return (
    <div className="grid">
      <section className="card">
        <div className="card-head">
          <div className="card-label">Random Forest model</div>
          <button className="btn ghost" onClick={reset} disabled={busy}>Reset to baseline data</button>
        </div>
        <div className="metrics">
          <Metric label="Test accuracy" value={m.accuracy != null ? `${(m.accuracy * 100).toFixed(2)}%` : "—"} />
          <Metric label="Training rows" value={m.rows ?? "—"} />
          <Metric label="Fault classes" value={(m.classes || []).length} />
          <Metric label="Features" value={info.features.length} />
        </div>
        <p className="muted small-text">
          Source: <b>{m.source || "—"}</b>{m.trained_at ? ` · trained ${m.trained_at.replace("T", " ")}` : ""}
        </p>
      </section>

      <section
        className={`card dropzone ${drag ? "drag" : ""} ${busy ? "busy" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files[0]); }}
        onClick={() => !busy && input.current?.click()}
      >
        <input ref={input} type="file" accept=".csv,.xlsx,.xls" hidden onChange={(e) => upload(e.target.files[0])} />
        <div className="drop-icon">⇪</div>
        <h3>{busy ? "Training model…" : "Drop your Excel / CSV training dataset here"}</h3>
        <p className="muted small-text">
          Columns: sensor readings, then <code>Status</code> (the problem) and <code>Action</code> (the solution).
          Timestamp/date columns are ignored automatically.
        </p>
        {msg && <p className={msg.type === "error" ? "error" : "success"}>{msg.text}</p>}
      </section>

      <div className="row-2">
        <section className="card">
          <div className="card-label">Confusion matrix</div>
          {m.has_confusion_matrix ? (
            <img className="cm" src={`/api/model/confusion-matrix?v=${cmVersion}`} alt="Confusion matrix" />
          ) : (
            <p className="muted">Available after training on a dataset with 5 or more rows.</p>
          )}
        </section>

        <section className="card">
          <div className="card-label">Per-class performance (test split)</div>
          {classRows.length ? (
            <table className="table">
              <thead>
                <tr><th>Class</th><th>Precision</th><th>Recall</th><th>F1</th><th>Support</th></tr>
              </thead>
              <tbody>
                {classRows.map(([cls, r]) => (
                  <tr key={cls}>
                    <td>{cls}</td>
                    <td className="mono">{r.precision.toFixed(2)}</td>
                    <td className="mono">{r.recall.toFixed(2)}</td>
                    <td className="mono">{r["f1-score"].toFixed(2)}</td>
                    <td className="mono">{r.support}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="muted">No test-split report for this model.</p>
          )}
          {m.test_rows != null && m.test_rows < 10 && (
            <p className="warn-text small-text">
              Only {m.test_rows} test rows — accuracy on such a small split isn't reliable. Use a bigger dataset for a meaningful score.
            </p>
          )}
        </section>
      </div>

      <section className="card">
        <div className="card-label">Problem → solution mapping (from your dataset)</div>
        <table className="table">
          <thead><tr><th>Problem</th><th>Recommended action</th></tr></thead>
          <tbody>
            {Object.entries(info.solution_mapping).map(([p, s]) => (
              <tr key={p}><td><b>{p}</b></td><td>{s}</td></tr>
            ))}
          </tbody>
        </table>
        <div className="card-label" style={{ marginTop: 16 }}>Feature order expected from OCR</div>
        <ol className="feature-list">
          {info.features.map((f) => <li key={f}>{prettify(f)}</li>)}
        </ol>
      </section>
    </div>
  );
}
