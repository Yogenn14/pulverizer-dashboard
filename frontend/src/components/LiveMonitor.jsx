import { useMemo, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, prettify } from "../api.js";
import StatusCard from "./StatusCard.jsx";

const COLORS = ["#4fb3ff", "#ffb547", "#5ee08f", "#ff6b6b", "#c792ea", "#3ad1c8", "#f78c6c", "#e3e36a"];

function Controls({ settings }) {
  const [busy, setBusy] = useState(false);
  const set = async (patch) => {
    setBusy(true);
    try {
      await api.updateSettings(patch);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="card controls">
      <div className="control">
        <span className="card-label">Input source</span>
        <div className="seg">
          {[
            ["camera", "Camera + OCR"],
            ["simulated", "Simulated"],
          ].map(([v, l]) => (
            <button key={v} disabled={busy} className={settings.source === v ? "active" : ""} onClick={() => set({ source: v })}>
              {l}
            </button>
          ))}
        </div>
      </div>
      <div className="control">
        <span className="card-label">OCR preprocessing</span>
        <div className="seg">
          {[
            ["binary", "Fixed threshold"],
            ["adaptive", "Adaptive + blur"],
          ].map(([v, l]) => (
            <button key={v} disabled={busy} className={settings.preprocessing === v ? "active" : ""} onClick={() => set({ preprocessing: v })}>
              {l}
            </button>
          ))}
        </div>
      </div>
      <div className="control">
        <span className="card-label">Read every</span>
        <select value={settings.ocr_interval} onChange={(e) => set({ ocr_interval: Number(e.target.value) })}>
          {[1, 3, 5, 10, 20, 30].map((n) => (
            <option key={n} value={n}>{n} frames</option>
          ))}
        </select>
      </div>
      <div className="control">
        <span className="card-label">Camera</span>
        <select value={settings.camera_index} onChange={(e) => set({ camera_index: Number(e.target.value) })}>
          {[0, 1, 2, 3].map((n) => (
            <option key={n} value={n}>Index {n}</option>
          ))}
        </select>
      </div>
      <button className={`btn ${settings.paused ? "primary" : ""}`} onClick={() => set({ paused: !settings.paused })}>
        {settings.paused ? "▶ Resume" : "❚❚ Pause"}
      </button>
    </section>
  );
}

function VideoPanel({ state }) {
  const [view, setView] = useState("raw");
  const src = view === "raw" ? "/video.mjpg" : "/video/threshold.mjpg";
  return (
    <section className="card video">
      <div className="card-head">
        <div className="card-label">SCADA camera feed</div>
        <div className="seg small">
          <button className={view === "raw" ? "active" : ""} onClick={() => setView("raw")}>Raw</button>
          <button className={view === "thresh" ? "active" : ""} onClick={() => setView("thresh")}>OCR view</button>
        </div>
      </div>
      <div className="video-frame">
        <img key={src} src={src} alt="Live feed" />
        <span className="live-tag">● LIVE · {state.fps} fps</span>
      </div>
      <div className="card-label" style={{ marginTop: 12 }}>OCR text read</div>
      <pre className="ocr">{state.raw_ocr || "<No text detected>"}</pre>
    </section>
  );
}

function TelemetryGrid({ state, history }) {
  const prev = history.length > 1 ? history[history.length - 2].telemetry : null;
  return (
    <section className="tiles">
      {state.features.map((f) => {
        const v = state.telemetry[f];
        const d = prev && prev[f] !== undefined ? v - prev[f] : 0;
        return (
          <div key={f} className="tile">
            <div className="tile-label">{prettify(f)}</div>
            <div className="tile-value mono">{Number(v).toFixed(2)}</div>
            <div className={`tile-delta mono ${d > 0 ? "up" : d < 0 ? "down" : ""}`}>
              {d === 0 ? "—" : `${d > 0 ? "▲" : "▼"} ${Math.abs(d).toFixed(2)}`}
            </div>
          </div>
        );
      })}
    </section>
  );
}

function TrendChart({ features, history }) {
  const [selected, setSelected] = useState(() => features.slice(0, 3));
  const active = selected.filter((f) => features.includes(f));
  const data = useMemo(
    () => history.map((h) => ({ t: h.timestamp.slice(11), problem: h.problem, ...h.telemetry })),
    [history]
  );
  const toggle = (f) => setSelected((s) => (s.includes(f) ? s.filter((x) => x !== f) : [...s, f]));

  return (
    <section className="card">
      <div className="card-head">
        <div className="card-label">Telemetry trend</div>
        <span className="muted small-text">{history.length} readings</span>
      </div>
      <div className="chips">
        {features.map((f, i) => (
          <button
            key={f}
            className={`chip ${active.includes(f) ? "on" : ""}`}
            style={active.includes(f) ? { borderColor: COLORS[i % COLORS.length], color: COLORS[i % COLORS.length] } : {}}
            onClick={() => toggle(f)}
          >
            {prettify(f)}
          </button>
        ))}
      </div>
      <div style={{ height: 280 }}>
        {data.length < 2 ? (
          <div className="muted center">Collecting readings…</div>
        ) : (
          <ResponsiveContainer>
            <LineChart data={data} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="#263042" strokeDasharray="3 3" />
              <XAxis dataKey="t" stroke="#6b7a90" fontSize={11} minTickGap={40} />
              <YAxis stroke="#6b7a90" fontSize={11} width={48} />
              <Tooltip
                contentStyle={{ background: "#121925", border: "1px solid #2a3547", borderRadius: 8 }}
                labelFormatter={(l, p) => `${l} · ${p?.[0]?.payload?.problem ?? ""}`}
              />
              <Legend formatter={(v) => prettify(v)} wrapperStyle={{ fontSize: 12 }} />
              {features.map((f, i) =>
                active.includes(f) ? (
                  <Line key={f} type="monotone" dataKey={f} stroke={COLORS[i % COLORS.length]} dot={false} strokeWidth={2} isAnimationActive={false} />
                ) : null
              )}
            </LineChart>
          </ResponsiveContainer>
        )}
      </div>
    </section>
  );
}

export default function LiveMonitor({ state, history }) {
  return (
    <div className="grid">
      <Controls settings={state.settings} />
      <div className="row-2">
        <StatusCard
          problem={state.problem}
          solution={state.solution}
          confidence={state.confidence}
          probabilities={state.probabilities}
        />
        <VideoPanel state={state} />
      </div>
      <TelemetryGrid state={state} history={history} />
      <TrendChart key={state.features.join("|")} features={state.features} history={history} />
    </div>
  );
}
