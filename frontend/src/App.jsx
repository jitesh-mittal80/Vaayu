import { useEffect, useRef, useState } from "react";
import mockContract from "../../contract/mock_response.json";

const base = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");
const GROUNDS = [
  { id: "", label: "Auto (from query)" },
  { id: "main_cricket_ground", label: "Main Cricket Ground" },
  { id: "practice_turf_nets", label: "Practice Turf / Nets" },
  { id: "indoor_sports_complex", label: "Indoor Nets / Complex" },
];

const DECISION_STYLES = {
  PRACTICE: { bg: "#dcfce7", border: "#16a34a", text: "#14532d" },
  MODIFY: { bg: "#fef9c3", border: "#ca8a04", text: "#713f12" },
  MOVE_INDOORS: { bg: "#fee2e2", border: "#dc2626", text: "#7f1d1d" },
  CHECK_MANUALLY: { bg: "#e0e7ff", border: "#4f46e5", text: "#312e81" },
};

function speakText(text, audioBase64) {
  if (audioBase64) {
    const audio = new Audio(`data:audio/mp3;base64,${audioBase64}`);
    audio.play().catch(() => { });
    return;
  }
  if (typeof window !== "undefined" && "speechSynthesis" in window && text) {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.rate = 1.0;
    window.speechSynthesis.speak(utter);
  }
}

export default function App() {
  const [query, setQuery] = useState("Can we do 90 min fielding at Main Ground at 7 AM?");
  const [groundId, setGroundId] = useState("");
  const [simulate, setSimulate] = useState("");
  const [data, setData] = useState(mockContract);
  const [loading, setLoading] = useState(false);
  const [listening, setListening] = useState(false);
  const [error, setError] = useState("");
  const recognitionRef = useRef(null);

  useEffect(() => {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) return;
    const rec = new SpeechRec();
    rec.lang = "en-IN";
    rec.interimResults = false;
    rec.onresult = (event) => {
      const spoken = event.results[0][0].transcript;
      setQuery(spoken);
      runAdvisement({ nextQuery: spoken, isVoice: true });
    };
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    recognitionRef.current = rec;
  }, []);

  async function runAdvisement({ nextQuery = query, isVoice = false } = {}) {
    setLoading(true);
    setError("");
    try {
      if (!base) {
        // Local fallback using mock contract + client-side simulation preview
        const simData = {
          ...mockContract,
          transcript: nextQuery,
          decision: simulate === "dense_fog" ? "MOVE_INDOORS" : mockContract.decision,
          weather_flags:
            simulate === "dense_fog"
              ? ["FOG_SAFETY_RISK", "HIGH_STAGNATION"]
              : simulate === "stale_station"
                ? ["NO_FRESH_STATION_DATA"]
                : mockContract.weather_flags,
          notices: [
            ...(mockContract.notices || []),
            ...(simulate ? [`Preview simulation mode: ${simulate}`] : []),
          ],
        };
        setData(simData);
        if (isVoice) speakText(simData.spoken_summary, simData.audio_base64);
        return;
      }


      const endpoint = isVoice ? `${base}/voice-advise` : `${base}/advise`;
      const res = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          query: nextQuery,
          ground_id: groundId || undefined,
          simulate: simulate || undefined,
        }),
      });
      if (!res.ok) {
        const errorText = await res.text();
        console.error("Backend error:", errorText);

        throw new Error(`API error (${res.status}): ${errorText}`);
      }
      const payload = await res.json();
      setData(payload);
      if (isVoice) speakText(payload.spoken_summary, payload.audio_base64);
    } catch (err) {
      setError(err.message || "Failed to fetch advisement");
    } finally {
      setLoading(false);
    }
  }

  function handlePushToTalk() {
    if (!recognitionRef.current) {
      runAdvisement({ isVoice: true });
      return;
    }
    if (listening) {
      recognitionRef.current.stop();
      setListening(false);
    } else {
      setListening(true);
      recognitionRef.current.start();
    }
  }

  const badgeStyle = DECISION_STYLES[data.decision] || DECISION_STYLES.CHECK_MANUALLY;
  const w = data.weather || {};

  return (
    <div style={{ maxWidth: 920, margin: "0 auto", padding: 24, fontFamily: "system-ui, sans-serif" }}>
      <header style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <div>
          <h1 style={{ margin: 0, fontSize: 26 }}>Clear Air Window</h1>
          <p style={{ margin: "4px 0 0", color: "#4b5563" }}>
            Field-ready cricket air quality & weather advisory
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          {data.is_cached && (
            <span style={{ background: "#fef3c7", color: "#92400e", padding: "4px 10px", borderRadius: 999, fontSize: 12, fontWeight: 600 }}>
              Cached Snapshot
            </span>
          )}
          <span style={{ fontSize: 12, color: "#6b7280" }}>
            {data.reading_time ? `Updated: ${data.reading_time}` : ""}
          </span>
        </div>
      </header>

      {/* Query & Voice Controls */}
      <section style={{ marginTop: 20, padding: 16, border: "1px solid #e5e7eb", borderRadius: 12, background: "#fafafa" }}>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask about practice, fielding, fog, or ground safety..."
            style={{ flex: "1 1 320px", padding: "10px 12px", borderRadius: 8, border: "1px solid #d1d5db" }}
          />
          <select
            value={groundId}
            onChange={(e) => setGroundId(e.target.value)}
            style={{ padding: "10px 12px", borderRadius: 8, border: "1px solid #d1d5db", background: "#fff" }}
          >
            {GROUNDS.map((g) => (
              <option key={g.id} value={g.id}>{g.label}</option>
            ))}
          </select>
          <select
            value={simulate}
            onChange={(e) => setSimulate(e.target.value)}
            style={{ padding: "10px 12px", borderRadius: 8, border: "1px solid #d1d5db", background: "#fff" }}
          >
            <option value="">Live / Normal</option>
            <option value="dense_fog">Simulate: Dense Fog</option>
            <option value="stale_station">Simulate: Stale Station</option>
          </select>
        </div>

        <div style={{ display: "flex", gap: 10, marginTop: 12, flexWrap: "wrap" }}>
          <button
            onClick={() => runAdvisement({ isVoice: false })}
            disabled={loading}
            style={{ padding: "10px 16px", borderRadius: 8, border: "none", background: "#111827", color: "#fff", cursor: "pointer", fontWeight: 600 }}
          >
            {loading ? "Checking..." : "Get Advisory"}
          </button>
          <button
            onClick={handlePushToTalk}
            disabled={loading}
            style={{
              padding: "10px 16px",
              borderRadius: 8,
              border: "1px solid #2563eb",
              background: listening ? "#2563eb" : "#eff6ff",
              color: listening ? "#fff" : "#1d4ed8",
              cursor: "pointer",
              fontWeight: 600,
            }}
          >
            {listening ? "Listening... (Tap to stop)" : "Push to Talk"}
          </button>
          <button
            onClick={() => speakText(data.spoken_summary, data.audio_base64)}
            style={{ padding: "10px 14px", borderRadius: 8, border: "1px solid #d1d5db", background: "#fff", cursor: "pointer" }}
          >
            Play Summary
          </button>
        </div>
        {error && <p style={{ color: "#dc2626", marginTop: 10, marginBottom: 0 }}>{error}</p>}
      </section>

      {/* Decision Verdict */}
      <section
        style={{
          marginTop: 18,
          padding: 18,
          borderRadius: 12,
          background: badgeStyle.bg,
          border: `1px solid ${badgeStyle.border}`,
          color: badgeStyle.text,
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", flexWrap: "wrap", gap: 8 }}>
          <div style={{ fontSize: 24, fontWeight: 800 }}>{data.decision}</div>
          <div style={{ fontSize: 14, fontWeight: 600 }}>
            Weighted AQI: {data.weighted_aqi ?? "N/A"} · Confidence: {data.confidence_tier} ({data.confidence_score})
          </div>
        </div>
        <p style={{ margin: "10px 0 6px", fontWeight: 600 }}>“{data.spoken_summary}”</p>
        <p style={{ margin: 0, fontSize: 14 }}>{data.explanation}</p>
        <div style={{ marginTop: 10, fontSize: 13 }}>
          <strong>Recommended Ground:</strong> {data.best_ground}
          {(data.weather_flags || []).length > 0 && (
            <span style={{ marginLeft: 14 }}>
              <strong>Flags:</strong> {data.weather_flags.join(", ")}
            </span>
          )}
        </div>
      </section>

      {/* 5-Factor Weather Strip */}
      <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))", gap: 10, marginTop: 16 }}>
        <div style={{ padding: 12, border: "1px solid #e5e7eb", borderRadius: 10 }}>
          <div style={{ fontSize: 12, color: "#6b7280" }}>Temp</div>
          <div style={{ fontSize: 18, fontWeight: 700 }}>{w.temp_c ?? "-"} °C</div>
        </div>
        <div style={{ padding: 12, border: "1px solid #e5e7eb", borderRadius: 10 }}>
          <div style={{ fontSize: 12, color: "#6b7280" }}>Humidity</div>
          <div style={{ fontSize: 18, fontWeight: 700 }}>{w.humidity_pct ?? "-"}%</div>
        </div>
        <div style={{ padding: 12, border: "1px solid #e5e7eb", borderRadius: 10 }}>
          <div style={{ fontSize: 12, color: "#6b7280" }}>Wind</div>
          <div style={{ fontSize: 18, fontWeight: 700 }}>
            {w.wind_speed_kmh ?? "-"} km/h {w.wind_dir_label || ""}
          </div>
        </div>
        <div style={{ padding: 12, border: "1px solid #e5e7eb", borderRadius: 10 }}>
          <div style={{ fontSize: 12, color: "#6b7280" }}>Visibility</div>
          <div style={{ fontSize: 18, fontWeight: 700 }}>{w.visibility_km ?? "-"} km</div>
        </div>
      </section>

      {/* Station Breakdown & Citations */}
      <section style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: 16, marginTop: 18 }}>
        <div style={{ padding: 16, border: "1px solid #e5e7eb", borderRadius: 12 }}>
          <h3 style={{ marginTop: 0 }}>Station Breakdown</h3>
          {(data.stations_breakdown || []).length === 0 ? (
            <p style={{ color: "#6b7280", marginBottom: 0 }}>No station rows returned.</p>
          ) : (
            (data.stations_breakdown || []).map((st) => (
              <div key={st.station_id} style={{ padding: "8px 0", borderBottom: "1px solid #f3f4f6", fontSize: 14 }}>
                <strong>{st.station_id}</strong> — AQI {st.raw_aqi} ({st.weight_pct}% weight)
                <div style={{ fontSize: 12, color: "#6b7280" }}>
                  {st.distance_km} km · {st.age_minutes} min old · {st.upwind_aligned ? "Upwind" : "Downwind/Cross"}
                </div>
              </div>
            ))
          )}
        </div>

        <div style={{ padding: 16, border: "1px solid #e5e7eb", borderRadius: 12 }}>
          <h3 style={{ marginTop: 0 }}>Policy Citations & Notices</h3>
          <ul style={{ marginTop: 0, paddingLeft: 18, fontSize: 14 }}>
            {(data.citations || []).map((c, i) => (
              <li key={i}>{c}</li>
            ))}
          </ul>
          {(data.notices || []).length > 0 && (
            <div style={{ marginTop: 10, fontSize: 12, color: "#4b5563" }}>
              <strong>Notices:</strong> {(data.notices || []).join(" | ")}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}

