import { useEffect, useState } from "react";
import { useLiveState, severity } from "./api.js";
import LiveMonitor from "./components/LiveMonitor.jsx";
import ManualDiagnosis from "./components/ManualDiagnosis.jsx";
import ModelPanel from "./components/ModelPanel.jsx";
import AuditLog from "./components/AuditLog.jsx";

const TABS = [
  { id: "live", label: "Live Monitor" },
  { id: "diagnose", label: "Manual Diagnosis" },
  { id: "model", label: "Model & Training" },
  { id: "log", label: "Audit Log" },
];

function Clock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, []);
  return <span className="mono">{now.toLocaleString()}</span>;
}

export default function App() {
  const [tab, setTab] = useState("live");
  const live = useLiveState();
  const s = live.state;
  const sev = severity(s?.problem);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <div className={`brand-dot sev-${sev}`} />
          <div>
            <h1>Pulverizer Diagnostics</h1>
            <p>Real-time OCR telemetry · Random Forest fault classification</p>
          </div>
        </div>
        <div className="badges">
          <span className={`badge ${live.connected ? "on" : "off"}`}>
            {live.connected ? "Backend connected" : "Backend offline"}
          </span>
          {s && (
            <>
              <span className={`badge ${s.settings.source === "simulated" ? "info" : s.camera_ok ? "on" : "off"}`}>
                {s.settings.source === "simulated" ? "Simulated feed" : s.camera_ok ? "Camera live" : "No camera"}
              </span>
              <span className={`badge ${s.ocr_ok ? "on" : "off"}`}>{s.ocr_ok ? "OCR ready" : "Tesseract missing"}</span>
              {s.settings.paused && <span className="badge warn">Paused</span>}
            </>
          )}
          <span className="clock"><Clock /></span>
        </div>
      </header>

      <nav className="tabs">
        {TABS.map((t) => (
          <button key={t.id} className={tab === t.id ? "active" : ""} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </nav>

      <main>
        {!s ? (
          <div className="card empty">
            <h2>Waiting for the backend…</h2>
            <p>
              Start the Python server with <code>uvicorn app.main:app --port 8000</code> in the <code>backend</code> folder.
              This page reconnects automatically.
            </p>
          </div>
        ) : (
          <>
            {tab === "live" && <LiveMonitor state={s} history={live.history} />}
            {tab === "diagnose" && <ManualDiagnosis state={s} />}
            {tab === "model" && <ModelPanel onModelChanged={live.resetHistory} />}
            {tab === "log" && <AuditLog />}
          </>
        )}
      </main>
    </div>
  );
}
