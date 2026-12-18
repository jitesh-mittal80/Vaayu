import { useEffect, useRef, useState } from "react";
import mockContract from "../../contract/mock_response.json";

const API_BASE = (import.meta.env.VITE_API_URL || "").replace(/\/+$/, "");

const GROUNDS = [
  { id: "", label: "📍 Use my GPS location" },
  { id: "main_cricket_ground",    label: "Main Cricket Ground (Dwarka, Delhi)" },
  { id: "practice_turf_nets",     label: "Practice Turf / Nets (Dwarka, Delhi)" },
  { id: "indoor_sports_complex",  label: "Indoor Nets / Complex (Dwarka, Delhi)" },
];

const SIMULATE_OPTIONS = [
  { value: "",                label: "Live / Normal" },
  { value: "dense_fog",       label: "Simulate: Dense Fog" },
  { value: "stale_station",   label: "Simulate: Stale Station" },
  { value: "heatwave",        label: "Simulate: Heatwave" },
  { value: "no_nearby_station", label: "Simulate: No Nearby Station" },
  { value: "clean_day",       label: "Simulate: Clean Day" },
];

const DECISION_THEME = {
  PRACTICE:       { bg: "var(--green-bg)",  border: "var(--green-border)",  color: "var(--green)",  emoji: "✅", label: "Practice" },
  MODIFY:         { bg: "var(--yellow-bg)", border: "var(--yellow-border)", color: "var(--yellow)", emoji: "⚠️", label: "Modify Session" },
  MOVE_INDOORS:   { bg: "var(--red-bg)",    border: "var(--red-border)",    color: "var(--red)",    emoji: "🏠", label: "Move Indoors" },
  CHECK_MANUALLY: { bg: "var(--indigo-bg)", border: "var(--indigo-border)", color: "var(--indigo)", emoji: "🔍", label: "Check Manually" },
};

function aqiCategory(aqi) {
  if (aqi == null) return { label: "No Data", color: "var(--text-muted)" };
  if (aqi <= 50)  return { label: "Good",        color: "#16a34a" };
  if (aqi <= 100) return { label: "Satisfactory", color: "#65a30d" };
  if (aqi <= 200) return { label: "Moderate",    color: "#ca8a04" };
  if (aqi <= 300) return { label: "Poor",        color: "#ea580c" };
  if (aqi <= 400) return { label: "Very Poor",   color: "#dc2626" };
  return               { label: "Severe",        color: "#7f1d1d" };
}

function aqiBadgeColor(decision) {
  return DECISION_THEME[decision]?.color || "var(--text-muted)";
}

function speakText(text, audioBase64) {
  if (audioBase64) {
    const a = new Audio(`data:audio/mp3;base64,${audioBase64}`);
    a.play().catch(() => {});
    return;
  }
  if ("speechSynthesis" in window && text) {
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    window.speechSynthesis.speak(u);
  }
}

// ── Shared card ───────────────────────────────────────────────────────────
function Card({ children, style = {} }) {
  return (
    <div style={{
      background: "var(--surface)", border: "1px solid var(--border)",
      borderRadius: "var(--radius)", padding: "16px 18px",
      boxShadow: "var(--shadow-sm)", ...style,
    }}>
      {children}
    </div>
  );
}

// ── Weather chips ─────────────────────────────────────────────────────────
function WeatherChip({ icon, label, value, warning }) {
  return (
    <div style={{
      flex: "1 1 110px", minWidth: 100, padding: "12px 14px",
      border: `1px solid ${warning ? "var(--red-border)" : "var(--border)"}`,
      borderRadius: "var(--radius-sm)",
      background: warning ? "var(--red-bg)" : "var(--surface)",
      boxShadow: "var(--shadow-sm)",
    }}>
      <div style={{ fontSize: 20, marginBottom: 4 }}>{icon}</div>
      <div style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.5px" }}>{label}</div>
      <div style={{ fontSize: 17, fontWeight: 700, color: warning ? "var(--red)" : "var(--text)", marginTop: 2 }}>{value ?? "—"}</div>
    </div>
  );
}

// ── Station row in Why drawer ─────────────────────────────────────────────
function StationRow({ s }) {
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  const reportedAtMs = Date.parse(s.reported_at);
  const ageMinutes = Number.isFinite(reportedAtMs)
    ? Math.max(0, (nowMs - reportedAtMs) / 60_000).toFixed(1)
    : s.age_minutes;
  const reportedTime = Number.isFinite(reportedAtMs)
    ? new Date(reportedAtMs).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : null;
  const bar = Math.round(s.weight_pct);
  const heavy = bar > 40;
  return (
    <div style={{ padding: "10px 0", borderBottom: "1px solid var(--border)" }}>
      <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
        <div style={{ fontWeight: 600, fontSize: 13, flex: 1, wordBreak: "break-word" }}>
          {s.station_id.replace(/_/g, " ")}
        </div>
        <div style={{
          fontSize: 12, fontWeight: 700, padding: "2px 7px", borderRadius: 999,
          background: heavy ? "#dbeafe" : "#f1f5f9",
          color: heavy ? "#1d4ed8" : "var(--text-muted)",
        }}>{bar}% weight</div>
      </div>
      <div style={{ marginTop: 4, fontSize: 12, color: "var(--text-muted)", display: "flex", gap: 10, flexWrap: "wrap" }}>
        <span>AQI <strong style={{ color: aqiCategory(s.raw_aqi).color }}>{s.raw_aqi}</strong></span>
        <span>📍 {s.distance_km} km</span>
        <span title={reportedTime ? `CPCB reported this station at ${reportedTime}` : undefined}>
          🕒 {ageMinutes} min old{reportedTime ? ` · reported ${reportedTime}` : ""}
        </span>
        <span>{s.upwind_aligned ? "🌬️ Upwind" : "↩ Cross/Down"}</span>
      </div>
      <div style={{ marginTop: 5, height: 4, background: "var(--border)", borderRadius: 999 }}>
        <div style={{ height: "100%", width: `${bar}%`, borderRadius: 999, background: heavy ? "#3b82f6" : "#94a3b8" }} />
      </div>
    </div>
  );
}

// ── Nearby ground card ────────────────────────────────────────────────────
function NearbyCard({ result, isBest, rank }) {
  const theme = DECISION_THEME[result.decision] || DECISION_THEME.CHECK_MANUALLY;
  const aqiCat = aqiCategory(result.weighted_aqi);
  const [showStations, setShowStations] = useState(false);
  return (
    <div style={{
      border: `2px solid ${isBest ? theme.border : "var(--border)"}`,
      borderRadius: "var(--radius)",
      background: isBest ? theme.bg : "var(--surface)",
      padding: "14px 16px",
      boxShadow: isBest ? "var(--shadow)" : "var(--shadow-sm)",
      position: "relative",
    }}>
      {isBest && (
        <div style={{
          position: "absolute", top: -11, left: 14,
          background: theme.color, color: "#fff",
          fontSize: 11, fontWeight: 800, padding: "2px 10px", borderRadius: 999,
        }}>
          🏆 BEST NEARBY
        </div>
      )}

      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10 }}>
        <div style={{ flex: 1 }}>
          <div style={{ fontWeight: 700, fontSize: 14, color: "var(--text)" }}>
            {rank}. {result.name}
          </div>
          <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
            {result.direction !== "Here" && `${result.direction} · `}
            {result.distance_km === 0 ? "Your location" : `${result.distance_km} km away`}
            {" · "}
            <span style={{ color: aqiCat.color, fontWeight: 600 }}>{aqiCat.label}</span>
          </div>
        </div>

        <div style={{ textAlign: "right", flexShrink: 0 }}>
          <div style={{ fontSize: 22, fontWeight: 800, color: aqiCat.color, lineHeight: 1 }}>
            {result.weighted_aqi != null ? Math.round(result.weighted_aqi) : "N/A"}
          </div>
          <div style={{ fontSize: 10, color: "var(--text-muted)" }}>AQI</div>
        </div>
      </div>

      <div style={{ marginTop: 10, display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
        <span style={{
          fontSize: 13, fontWeight: 700,
          padding: "3px 10px", borderRadius: 999,
          background: theme.bg, color: theme.color,
          border: `1px solid ${theme.border}`,
        }}>
          {theme.emoji} {theme.label}
        </span>
        <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
          {result.confidence_tier} confidence
        </span>
        {(result.weather_flags || []).filter(f => f !== "NO_FRESH_STATION_DATA").map(f => (
          <span key={f} style={{ fontSize: 11, color: "var(--red)", fontWeight: 600 }}>⚑ {f.replace(/_/g, " ")}</span>
        ))}
      </div>

      {/* AQI bar */}
      <div style={{ marginTop: 10 }}>
        <div style={{ height: 6, background: "var(--border)", borderRadius: 999, overflow: "hidden" }}>
          <div style={{
            height: "100%",
            width: `${Math.min(100, ((result.weighted_aqi || 0) / 500) * 100)}%`,
            background: aqiCat.color,
            borderRadius: 999,
            transition: "width 0.4s",
          }} />
        </div>
        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10, color: "var(--text-muted)", marginTop: 2 }}>
          <span>0</span><span>100</span><span>200</span><span>300</span><span>400</span><span>500</span>
        </div>
      </div>

      {result.stations_breakdown?.length > 0 && (
        <button
          onClick={() => setShowStations(v => !v)}
          style={{ marginTop: 10, fontSize: 12, padding: "4px 10px", background: "transparent",
            border: `1px solid ${theme.border}`, color: theme.color, borderRadius: "var(--radius-sm)" }}
        >
          {showStations ? "▲ Hide stations" : `▼ ${result.stations_breakdown.length} nearest stations`}
        </button>
      )}
      {showStations && (
        <div style={{ marginTop: 8 }}>
          {result.stations_breakdown.map(s => <StationRow key={s.station_id} s={s} />)}
        </div>
      )}
    </div>
  );
}

// ── Chat message ──────────────────────────────────────────────────────────
function ChatMsg({ msg }) {
  const isUser = msg.role === "user";
  return (
    <div style={{ display: "flex", justifyContent: isUser ? "flex-end" : "flex-start", marginBottom: 10 }}>
      <div style={{
        maxWidth: "82%", padding: "9px 13px",
        borderRadius: isUser ? "12px 12px 2px 12px" : "12px 12px 12px 2px",
        background: isUser ? "var(--accent)" : "var(--surface)",
        color: isUser ? "#fff" : "var(--text)",
        border: isUser ? "none" : "1px solid var(--border)",
        fontSize: 14, lineHeight: 1.5, whiteSpace: "pre-wrap",
      }}>
        {msg.text}
      </div>
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// App
// ═══════════════════════════════════════════════════════════════════════════
export default function App() {
  const [activeTab, setActiveTab] = useState("advisory");   // "advisory" | "nearby"
  const [query, setQuery] = useState("Can we do 90 min fielding at Main Ground at 7 AM?");
  const [groundId, setGroundId] = useState("");
  const [simulate, setSimulate] = useState("");
  const [data, setData] = useState(null);
  const [nearbyData, setNearbyData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [nearbyLoading, setNearbyLoading] = useState(false);
  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");
  const [nearbyError, setNearbyError] = useState("");
  const [serverOnline, setServerOnline] = useState(null);
  const [showWhy, setShowWhy] = useState(false);
  const [userCoords, setUserCoords] = useState(null);
  const [chatHistory, setChatHistory] = useState([
    { role: "assistant", text: "Hi! Ask me about ground conditions, AQI, or fog risk. I'll check live data and advise your cricket squad." },
  ]);
  const [chatInput, setChatInput] = useState("");
  const recognitionRef = useRef(null);
  const chatEndRef = useRef(null);

  // Health check
  useEffect(() => {
    fetch(`${API_BASE}/health`)
      .then(r => r.ok ? r.json() : Promise.reject())
      .then(() => setServerOnline(true))
      .catch(() => setServerOnline(false));
  }, []);

  // GPS on mount
  useEffect(() => {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(
      pos => setUserCoords({ lat: pos.coords.latitude, lon: pos.coords.longitude }),
      () => {},
      { timeout: 8000, maximumAge: 300000 },
    );
  }, []);

  // Speech recognition
  useEffect(() => {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) return;
    const rec = new SpeechRec();
    rec.lang = "en-IN";
    rec.interimResults = false;
    rec.onresult = e => {
      const spoken = e.results[0][0].transcript;
      setQuery(spoken);
      runAdvisement({ nextQuery: spoken, isVoice: true });
    };
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    recognitionRef.current = rec;
  }, []);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chatHistory]);

  // ── Resolve lat/lon from GPS or skip ──────────────────────────────────────
  async function resolveCoords() {
    if (groundId) return { lat: null, lon: null };
    if (userCoords) return userCoords;
    try {
      const pos = await new Promise((res, rej) =>
        navigator.geolocation.getCurrentPosition(res, rej, { timeout: 5000 })
      );
      const coords = { lat: pos.coords.latitude, lon: pos.coords.longitude };
      setUserCoords(coords);
      return coords;
    } catch {
      return { lat: null, lon: null };
    }
  }

  // ── Advisory fetch ────────────────────────────────────────────────────────
  async function runAdvisement({ nextQuery = query, isVoice = false } = {}) {
    setLoading(true);
    setError("");
    try {
      const { lat, lon } = await resolveCoords();
      const endpoint = isVoice ? `${API_BASE}/voice-advise` : `${API_BASE}/advise`;
      const body = {
        query: nextQuery,
        ground_id: groundId || undefined,
        simulate: simulate || undefined,
        ...(lat != null && lon != null ? { lat, lon } : {}),
      };
      const res = await fetch(endpoint, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error(`Server ${res.status}: ${await res.text()}`);
      const payload = await res.json();
      setData(payload);
      setServerOnline(true);
      if (isVoice) speakText(payload.spoken_summary, payload.audio_base64);
      return payload;
    } catch (err) {
      setServerOnline(false);
      setError(err.message?.includes("Failed to fetch")
        ? "Backend offline. Run: python -m backend.server"
        : err.message || "Unknown error");
      return null;
    } finally {
      setLoading(false);
    }
  }

  // ── Nearby scan ────────────────────────────────────────────────────────────
  async function runNearbyScan() {
    setNearbyLoading(true);
    setNearbyError("");
    try {
      const { lat, lon } = await resolveCoords();
      if (lat == null || lon == null) {
        setNearbyError("Location permission is needed to find nearby grounds. Please allow GPS access.");
        return;
      }
      const res = await fetch(`${API_BASE}/nearby`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lat, lon, max_km: 25, max_results: 8 }),
      });
      if (!res.ok) throw new Error(`Server ${res.status}: ${await res.text()}`);
      const payload = await res.json();
      setNearbyData(payload);
      setServerOnline(true);
    } catch (err) {
      setServerOnline(false);
      setNearbyError(err.message?.includes("Failed to fetch")
        ? "Backend offline. Run: python -m backend.server"
        : err.message || "Unknown error");
    } finally {
      setNearbyLoading(false);
    }
  }

  // ── Chat ──────────────────────────────────────────────────────────────────
  async function sendChat(e) {
    e.preventDefault();
    const text = chatInput.trim();
    if (!text) return;
    setChatHistory(h => [...h, { role: "user", text }]);
    setChatInput("");
    const payload = await runAdvisement({ nextQuery: text });
    if (payload) {
      const flags = (payload.weather_flags || []).filter(f => !f.includes("FRESH")).join(", ");
      const aqi = payload.weighted_aqi != null ? `AQI ${Math.round(payload.weighted_aqi)}` : "unknown AQI";
      const loc = payload.ground_name && payload.ground_name !== "Main Cricket Ground"
        ? `📍 ${payload.ground_name}` : "";
      setChatHistory(h => [...h, {
        role: "assistant",
        text: `${loc ? loc + "\n" : ""}${payload.spoken_summary}\n\n📊 ${aqi} · ${payload.confidence_tier} confidence${flags ? `\n⚑ ${flags}` : ""}`,
      }]);
    } else {
      setChatHistory(h => [...h, { role: "assistant", text: "Couldn't reach the server. Is the backend running?" }]);
    }
  }

  function handlePushToTalk() {
    if (!recognitionRef.current) { runAdvisement({ isVoice: true }); return; }
    if (listening) { recognitionRef.current.stop(); setListening(false); }
    else { setListening(true); recognitionRef.current.start(); }
  }

  // ── Derived ───────────────────────────────────────────────────────────────
  const theme = DECISION_THEME[data?.decision] || DECISION_THEME.CHECK_MANUALLY;
  const w = data?.weather || {};
  const aqi = data?.weighted_aqi;
  const aqiCat = aqiCategory(aqi);
  const fogWarn = (data?.weather_flags || []).includes("FOG_SAFETY_RISK");
  const stagnationWarn = (data?.weather_flags || []).includes("HIGH_STAGNATION");

  return (
    <div style={{ maxWidth: 1000, margin: "0 auto", padding: "20px 16px 60px" }}>

      {/* ── Offline banner ─────────────────────────────────────────────── */}
      {serverOnline === false && (
        <div style={{ marginBottom: 16, padding: "12px 16px", background: "#1f0a0a",
          border: "1px solid var(--red-border)", borderRadius: "var(--radius)", color: "var(--red)", fontSize: 14 }}>
          <strong>⚡ Backend offline.</strong> Open a terminal in the <code>Vaayu/</code> folder and run:
          <code style={{ display: "block", marginTop: 6, padding: "6px 10px", background: "#2d1010", borderRadius: 6, fontSize: 13 }}>
            python -m backend.server
          </code>
        </div>
      )}

      {/* ── Header ─────────────────────────────────────────────────────── */}
      <header style={{ marginBottom: 18, display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 10 }}>
        <div>
          <h1 style={{ fontSize: 24, fontWeight: 800 }}>🌬️ Clear Air Window</h1>
          <p style={{ color: "var(--text-muted)", marginTop: 2, fontSize: 13 }}>
            Live AQI + Weather Advisory for Outdoor Cricket · India
          </p>
        </div>
        <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
          {userCoords && (
            <span style={{ background: "#dbeafe", color: "#1e40af", border: "1px solid #93c5fd",
              padding: "3px 9px", borderRadius: 999, fontSize: 12, fontWeight: 600 }}>
              📍 GPS: {userCoords.lat.toFixed(3)}, {userCoords.lon.toFixed(3)}
            </span>
          )}
          {data?.weather?.location_name && (
            <span style={{ background: "var(--surface)", color: "var(--text-muted)", border: "1px solid var(--border)",
              padding: "3px 9px", borderRadius: 999, fontSize: 12 }}>
              🌤 Weather near: <strong>{data.weather.location_name}</strong>
            </span>
          )}
          {data?.reading_time && (
            <span
              title="This is when the app fetched the CPCB snapshot. Individual station readings can have earlier CPCB report times."
              style={{ color: "var(--text-muted)", fontSize: 12 }}
            >
              AQI snapshot fetched: {new Date(data.reading_time).toLocaleTimeString()}
              {data?.weather_fetched_at && ` · Weather: ${new Date(data.weather_fetched_at).toLocaleTimeString()}`}
            </span>
          )}
          {!!simulate && (
            <span style={{ background: "#fef3c7", color: "#92400e", border: "1px solid #fcd34d",
              padding: "3px 9px", borderRadius: 999, fontSize: 12, fontWeight: 700 }}>
              🧪 SIMULATED
            </span>
          )}
        </div>
      </header>

      {/* ── Tabs ───────────────────────────────────────────────────────── */}
      <div style={{ display: "flex", gap: 0, marginBottom: 16, borderBottom: "2px solid var(--border)" }}>
        {[
          { key: "advisory", label: "🏏 My Ground Advisory" },
          { key: "nearby",   label: "🗺 Find Best Nearby Ground" },
          { key: "chat",     label: "💬 Ask Advisor" },
        ].map(tab => (
          <button key={tab.key} onClick={() => setActiveTab(tab.key)} style={{
            padding: "9px 16px", border: "none", borderRadius: 0,
            borderBottom: activeTab === tab.key ? "2px solid var(--accent)" : "2px solid transparent",
            background: "transparent", fontWeight: activeTab === tab.key ? 700 : 400,
            color: activeTab === tab.key ? "var(--accent)" : "var(--text-muted)",
            marginBottom: -2, fontSize: 14, cursor: "pointer",
          }}>
            {tab.label}
          </button>
        ))}
      </div>

      {/* ══════════════════════════════════════════════════════════════════
          TAB 1: Advisory
      ══════════════════════════════════════════════════════════════════ */}
      {activeTab === "advisory" && (
        <>
          {/* Controls */}
          <Card style={{ marginBottom: 16 }}>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <input
                value={query}
                onChange={e => setQuery(e.target.value)}
                onKeyDown={e => e.key === "Enter" && runAdvisement()}
                placeholder="e.g. Can we do 90-min fielding at Dwarka at 6 AM?"
                style={{ flex: "1 1 280px" }}
              />
              <select value={groundId} onChange={e => setGroundId(e.target.value)} style={{ flex: "0 1 200px" }}>
                {GROUNDS.map(g => <option key={g.id} value={g.id}>{g.label}</option>)}
              </select>
              <select value={simulate} onChange={e => setSimulate(e.target.value)} style={{ flex: "0 1 210px" }}>
                {SIMULATE_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
            </div>
            <div style={{ display: "flex", gap: 8, marginTop: 10, flexWrap: "wrap" }}>
              <button onClick={() => runAdvisement()} disabled={loading}
                style={{ padding: "9px 18px", background: "var(--accent)", color: "#fff", border: "none" }}>
                {loading ? "Checking…" : "Get Advisory"}
              </button>
              <button onClick={handlePushToTalk} disabled={loading} style={{
                padding: "9px 14px",
                background: listening ? "#1d4ed8" : "var(--surface)",
                color: listening ? "#fff" : "var(--accent)",
                border: `1px solid ${listening ? "#1d4ed8" : "var(--accent)"}`,
              }}>
                {listening ? "🎙 Listening…" : "🎙 Push to Talk"}
              </button>
              <button onClick={() => speakText(data?.spoken_summary, data?.audio_base64)}
                style={{ padding: "9px 14px", background: "var(--surface)", color: "var(--text)", border: "1px solid var(--border)" }}>
                🔊 Play Summary
              </button>
            </div>
            {error && (
              <div style={{ marginTop: 10, padding: "9px 12px", background: "var(--red-bg)",
                border: "1px solid var(--red-border)", borderRadius: "var(--radius-sm)", color: "var(--red)", fontSize: 13 }}>
                ⚠ {error}
              </div>
            )}
          </Card>

          {/* Empty state */}
          {!data && (
            <Card style={{ textAlign: "center", padding: "36px 20px", color: "var(--text-muted)", marginBottom: 16 }}>
              <div style={{ fontSize: 44, marginBottom: 12 }}>🏏</div>
              <p style={{ fontSize: 15, margin: 0 }}>
                Press <strong>Get Advisory</strong> to check current conditions.
              </p>
              <p style={{ fontSize: 13, marginTop: 8, color: "var(--text-muted)" }}>
                Or switch to <strong>Find Best Nearby Ground</strong> to compare locations.
              </p>
            </Card>
          )}

          {/* Decision banner */}
          {data && (
            <>
              <div style={{
                marginBottom: 16, padding: "18px 20px", borderRadius: "var(--radius)",
                background: theme.bg, border: `2px solid ${theme.border}`, boxShadow: "var(--shadow-sm)",
              }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 12 }}>
                  <div style={{ flex: 1 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                      <span style={{ fontSize: 32 }}>{theme.emoji}</span>
                      <div>
                        <div style={{ fontSize: 22, fontWeight: 800, color: theme.color }}>{theme.label}</div>
                        <div style={{ fontSize: 13, color: "var(--text-muted)", marginTop: 2 }}>
                          {data.ground_name && <span>📍 <strong>{data.ground_name}</strong></span>}
                          {data.ground_lat != null && (
                            <span style={{ marginLeft: 6, fontWeight: 400 }}>
                              ({data.ground_lat.toFixed(3)}, {data.ground_lon.toFixed(3)})
                            </span>
                          )}
                          <span style={{ marginLeft: 8 }}>→ Recommended: <strong>{data.best_ground?.replace(/_/g," ")}</strong></span>
                        </div>
                      </div>
                    </div>
                    <p style={{ marginTop: 12, fontSize: 15, fontStyle: "italic" }}>
                      "{data.spoken_summary}"
                    </p>
                    {data.explanation && (
                      <p style={{ marginTop: 6, fontSize: 13, color: "var(--text-muted)" }}>{data.explanation}</p>
                    )}
                  </div>

                  <div style={{ display: "flex", flexDirection: "column", gap: 8, alignItems: "flex-end" }}>
                    <div style={{ textAlign: "center", padding: "10px 16px", background: "var(--surface)",
                      border: "1px solid var(--border)", borderRadius: "var(--radius-sm)" }}>
                      <div style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 700, textTransform: "uppercase" }}>Weighted AQI</div>
                      <div style={{ fontSize: 28, fontWeight: 800, color: aqiCat.color, lineHeight: 1 }}>
                        {aqi != null ? Math.round(aqi) : "N/A"}
                      </div>
                      <div style={{ fontSize: 12, fontWeight: 600, color: aqiCat.color }}>{aqiCat.label}</div>
                    </div>
                    <div style={{ padding: "5px 12px", background: "var(--surface)", border: "1px solid var(--border)",
                      borderRadius: 999, fontSize: 13, fontWeight: 600, color: "var(--text-muted)" }}>
                      {data.confidence_tier} confidence ({data.confidence_score})
                    </div>
                  </div>
                </div>

                {(data.weather_flags || []).length > 0 && (
                  <div style={{ marginTop: 12, display: "flex", flexWrap: "wrap", gap: 8 }}>
                    {data.weather_flags.map(f => (
                      <span key={f} style={{
                        padding: "3px 10px", borderRadius: 999, fontSize: 12, fontWeight: 700,
                        background: f === "FOG_SAFETY_RISK" ? "var(--red-bg)" : f === "HIGH_STAGNATION" ? "var(--yellow-bg)" : "#f3f4f6",
                        color: f === "FOG_SAFETY_RISK" ? "var(--red)" : f === "HIGH_STAGNATION" ? "var(--yellow)" : "var(--text-muted)",
                        border: `1px solid ${f === "FOG_SAFETY_RISK" ? "var(--red-border)" : f === "HIGH_STAGNATION" ? "var(--yellow-border)" : "var(--border)"}`,
                      }}>
                        {f === "FOG_SAFETY_RISK" ? "🌫 " : f === "HIGH_STAGNATION" ? "🌡 " : f === "HEAT_RISK" ? "🔥 " : ""}
                        {f.replace(/_/g, " ")}
                      </span>
                    ))}
                  </div>
                )}

                <button onClick={() => setShowWhy(v => !v)} style={{
                  marginTop: 14, padding: "7px 14px", background: "transparent",
                  border: `1px solid ${theme.border}`, color: theme.color, borderRadius: "var(--radius-sm)", fontSize: 13,
                }}>
                  {showWhy ? "▲ Hide station breakdown" : "▼ Why this score?"}
                </button>
              </div>

              {showWhy && (
                <Card style={{ marginBottom: 16 }}>
                  <h3 style={{ marginBottom: 12, fontSize: 15 }}>Station Breakdown — How was this AQI calculated?</h3>
                  {!data.stations_breakdown?.length
                    ? <p style={{ color: "var(--text-muted)", fontSize: 14 }}>No station data.</p>
                    : data.stations_breakdown.map(s => <StationRow key={s.station_id} s={s} />)
                  }
                  <p style={{ marginTop: 10, fontSize: 12, color: "var(--text-muted)" }}>
                    Weight % = exp(−distance / D_eff) × exp(−age / 90 min) × upwind bonus.
                  </p>
                </Card>
              )}

              {/* 5 Weather chips */}
              <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginBottom: 16 }}>
                <WeatherChip icon="🌡" label="Temperature" value={w.temp_c != null ? `${w.temp_c} °C` : null} />
                <WeatherChip icon="💧" label="Humidity" value={w.humidity_pct != null ? `${w.humidity_pct}%` : null} warning={stagnationWarn} />
                <WeatherChip icon="💨" label="Wind" value={w.wind_speed_kmh != null ? `${w.wind_speed_kmh} km/h ${w.wind_dir_label || ""}` : null} />
                <WeatherChip icon="👁" label="Visibility" value={w.visibility_km != null ? `${w.visibility_km} km` : null} warning={fogWarn} />
                <WeatherChip icon="🏏" label="Field Safety"
                  value={fogWarn ? "⛔ Unsafe" : stagnationWarn ? "⚠ Caution" : aqi != null && aqi > 200 ? "⚠ Poor Air" : "✅ OK"}
                  warning={fogWarn} />
              </div>

              {/* Citations + notices */}
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 14, marginBottom: 16 }}>
                <Card>
                  <h3 style={{ fontSize: 14, marginBottom: 10 }}>📋 Policy Citations</h3>
                  {!data.citations?.length
                    ? <p style={{ fontSize: 13, color: "var(--text-muted)" }}>None.</p>
                    : <ul style={{ margin: 0, padding: "0 0 0 16px", fontSize: 13, lineHeight: 1.7 }}>
                        {data.citations.map((c, i) => <li key={i}>{c}</li>)}
                      </ul>
                  }
                </Card>
                {data.notices?.length > 0 && (
                  <Card>
                    <h3 style={{ fontSize: 14, marginBottom: 10 }}>📌 Notices</h3>
                    <ul style={{ margin: 0, padding: "0 0 0 16px", fontSize: 13, lineHeight: 1.7, color: "var(--text-muted)" }}>
                      {data.notices.map((n, i) => <li key={i}>{n}</li>)}
                    </ul>
                  </Card>
                )}
              </div>
            </>
          )}
        </>
      )}

      {/* ══════════════════════════════════════════════════════════════════
          TAB 2: Nearby ground finder
      ══════════════════════════════════════════════════════════════════ */}
      {activeTab === "nearby" && (
        <>
          <Card style={{ marginBottom: 16 }}>
            <p style={{ margin: "0 0 12px", fontSize: 14, color: "var(--text-muted)" }}>
              Scans up to 25 km around your GPS location across all CPCB monitoring points.
              Results are ranked by air quality — <strong>cleanest first</strong>.
            </p>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              {userCoords
                ? <span style={{ fontSize: 13, color: "var(--text-muted)" }}>
                    📍 Scanning from: {userCoords.lat.toFixed(4)}, {userCoords.lon.toFixed(4)}
                  </span>
                : <span style={{ fontSize: 13, color: "var(--yellow)" }}>
                    ⚠ GPS not available — allow location permission and try again.
                  </span>
              }
              <button
                onClick={runNearbyScan}
                disabled={nearbyLoading}
                style={{ padding: "9px 20px", background: "var(--accent)", color: "#fff", border: "none" }}
              >
                {nearbyLoading ? "Scanning…" : "🗺 Find Best Nearby Grounds"}
              </button>
            </div>
            {nearbyError && (
              <div style={{ marginTop: 10, padding: "9px 12px", background: "var(--red-bg)",
                border: "1px solid var(--red-border)", borderRadius: "var(--radius-sm)", color: "var(--red)", fontSize: 13 }}>
                ⚠ {nearbyError}
              </div>
            )}
          </Card>

          {nearbyData && (
            <>
              {/* Weather context */}
              {nearbyData.weather && (
                <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginBottom: 16 }}>
                  <WeatherChip icon="🌡" label="Temperature" value={nearbyData.weather.temp_c != null ? `${nearbyData.weather.temp_c} °C` : null} />
                  <WeatherChip icon="💧" label="Humidity"    value={nearbyData.weather.humidity_pct != null ? `${nearbyData.weather.humidity_pct}%` : null} />
                  <WeatherChip icon="💨" label="Wind"        value={nearbyData.weather.wind_speed_kmh != null ? `${nearbyData.weather.wind_speed_kmh} km/h ${nearbyData.weather.wind_dir_label || ""}` : null} />
                  <WeatherChip icon="👁" label="Visibility"  value={nearbyData.weather.visibility_km != null ? `${nearbyData.weather.visibility_km} km` : null}
                    warning={(nearbyData.weather.visibility_km || 10) < 0.5} />
                </div>
              )}

              {!nearbyData.results?.length ? (
                <Card style={{ textAlign: "center", padding: "32px", color: "var(--text-muted)" }}>
                  <p>No monitoring stations found within 25 km of your location.</p>
                </Card>
              ) : (
                <>
                  <div style={{ marginBottom: 12, fontSize: 14, color: "var(--text-muted)" }}>
                    Found <strong>{nearbyData.results.length}</strong> locations · ranked by air quality (best first)
                    {nearbyData.reading_time && ` · AQI snapshot fetched ${new Date(nearbyData.reading_time).toLocaleTimeString()}`}
                  </div>
                  <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
                    {nearbyData.results.map((result, i) => (
                      <NearbyCard key={`${result.name}-${i}`} result={result} rank={i + 1} isBest={i === 0} />
                    ))}
                  </div>
                </>
              )}
            </>
          )}

          {!nearbyData && !nearbyLoading && (
            <Card style={{ textAlign: "center", padding: "36px 20px", color: "var(--text-muted)" }}>
              <div style={{ fontSize: 44, marginBottom: 12 }}>🗺</div>
              <p style={{ fontSize: 15, margin: 0 }}>
                Press <strong>Find Best Nearby Grounds</strong> to scan your area.
              </p>
              <p style={{ fontSize: 13, marginTop: 8 }}>
                Compares air quality at multiple spots within 25 km and ranks them cleanest-first.
              </p>
            </Card>
          )}
        </>
      )}

      {/* ══════════════════════════════════════════════════════════════════
          TAB 3: Chat
      ══════════════════════════════════════════════════════════════════ */}
      {activeTab === "chat" && (
        <Card>
          <h3 style={{ fontSize: 15, marginBottom: 12 }}>💬 Ask the Advisor</h3>
          <p style={{ fontSize: 13, color: "var(--text-muted)", marginBottom: 12 }}>
            Ask about any place — timing, ground, AQI, fog, or stagnation. Name a location to check it; otherwise your GPS location is used.
          </p>
          <div style={{ height: 340, overflowY: "auto", padding: "4px 0", marginBottom: 10 }}>
            {chatHistory.map((msg, i) => <ChatMsg key={i} msg={msg} />)}
            <div ref={chatEndRef} />
          </div>
          <form onSubmit={sendChat} style={{ display: "flex", gap: 8 }}>
            <input
              value={chatInput}
              onChange={e => setChatInput(e.target.value)}
              placeholder="e.g. Is Dwarka Sector 8 safe for practice at 6 AM?"
              style={{ flex: 1 }}
            />
            <button type="submit" disabled={loading || !chatInput.trim()}
              style={{ padding: "9px 16px", background: "var(--accent)", color: "#fff", border: "none" }}>
              Send
            </button>
          </form>
          {error && (
            <div style={{ marginTop: 8, fontSize: 13, color: "var(--red)" }}>⚠ {error}</div>
          )}
        </Card>
      )}

    </div>
  );
}
