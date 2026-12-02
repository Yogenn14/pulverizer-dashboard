import { useEffect, useRef, useState } from "react";

async function request(path, options = {}) {
  const res = await fetch(path, options);
  const isJson = res.headers.get("content-type")?.includes("application/json");
  const body = isJson ? await res.json() : await res.text();
  if (!res.ok) throw new Error(body?.detail || body || `Request failed (${res.status})`);
  return body;
}

const json = (method, data) => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(data),
});

export const api = {
  state: () => request("/api/state"),
  history: (limit = 120) => request(`/api/history?limit=${limit}`),
  model: () => request("/api/model"),
  updateSettings: (s) => request("/api/settings", json("PUT", s)),
  predict: (features) => request("/api/predict", json("POST", { features })),
  resetModel: () => request("/api/model/reset", { method: "POST" }),
  logs: (limit = 200) => request(`/api/logs?limit=${limit}`),
  train: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request("/api/model/train", { method: "POST", body: fd });
  },
};

/** Live snapshot over WebSocket, with automatic reconnect. */
export function useLiveState() {
  const [state, setState] = useState(null);
  const [connected, setConnected] = useState(false);
  const [history, setHistory] = useState([]);
  const lastUpdate = useRef(null);

  useEffect(() => {
    let ws;
    let retry;
    let closed = false;

    api.history(120).then(setHistory).catch(() => {});

    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws/live`);
      ws.onopen = () => setConnected(true);
      ws.onmessage = (e) => {
        const s = JSON.parse(e.data);
        setState(s);
        // append to the trend history whenever the backend logs a new reading
        if (s.last_update && s.last_update !== lastUpdate.current) {
          lastUpdate.current = s.last_update;
          setHistory((h) =>
            [...h, { timestamp: s.last_update, telemetry: s.telemetry, problem: s.problem, confidence: s.confidence }].slice(-240)
          );
        }
      };
      ws.onclose = () => {
        setConnected(false);
        if (!closed) retry = setTimeout(connect, 1500);
      };
      ws.onerror = () => ws.close();
    };
    connect();
    return () => {
      closed = true;
      clearTimeout(retry);
      ws?.close();
    };
  }, []);

  const resetHistory = () => setHistory([]);
  return { state, connected, history, resetHistory };
}

export const prettify = (name) => String(name).replace(/_/g, " ");

export const isNormal = (problem) => /normal/i.test(problem || "");

export function severity(problem) {
  if (!problem || /initializ/i.test(problem)) return "idle";
  if (isNormal(problem)) return "ok";
  if (/overload|chok|trip|fire/i.test(problem)) return "critical";
  return "warn";
}
