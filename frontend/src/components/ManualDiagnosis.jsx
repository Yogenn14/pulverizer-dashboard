import { useState } from "react";
import { api, prettify } from "../api.js";
import StatusCard from "./StatusCard.jsx";

export default function ManualDiagnosis({ state }) {
  const [values, setValues] = useState(() =>
    Object.fromEntries(state.features.map((f) => [f, String(state.telemetry[f] ?? 0)]))
  );
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const run = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const features = Object.fromEntries(state.features.map((f) => [f, parseFloat(values[f]) || 0]));
      setResult(await api.predict(features));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const copyLive = () =>
    setValues(Object.fromEntries(state.features.map((f) => [f, String(state.telemetry[f] ?? 0)])));

  return (
    <div className="row-2">
      <form className="card" onSubmit={run}>
        <div className="card-head">
          <div className="card-label">Enter sensor readings</div>
          <button type="button" className="btn ghost" onClick={copyLive}>Copy live values</button>
        </div>
        <p className="muted small-text">
          Test a "what-if" condition without the camera. This does not change the live monitor or the audit log.
        </p>
        <div className="form-grid">
          {state.features.map((f) => (
            <label key={f}>
              <span>{prettify(f)}</span>
              <input
                type="number"
                step="any"
                value={values[f] ?? ""}
                onChange={(e) => setValues((v) => ({ ...v, [f]: e.target.value }))}
              />
            </label>
          ))}
        </div>
        <button className="btn primary wide" disabled={busy}>{busy ? "Diagnosing…" : "Run diagnosis"}</button>
        {error && <p className="error">{error}</p>}
      </form>

      {result ? (
        <StatusCard title="Diagnosis result" {...result} />
      ) : (
        <section className="card empty">
          <p className="muted">Fill in the readings and press <b>Run diagnosis</b> to see the predicted fault and the recommended action.</p>
        </section>
      )}
    </div>
  );
}
