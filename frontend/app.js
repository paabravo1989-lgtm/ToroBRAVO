(() => {
  const byId = (id) => document.getElementById(id);
  const form = byId("analysis-form");
  const button = byId("analyze-button");
  const statusBox = byId("connection-status");
  const statusText = byId("status-text");
  const apiBase = (window.TORO_BRAVO_CONFIG?.apiBaseUrl || "").replace(/\/+$/, "");

  const formatNumber = (value, digits = 2) => {
    if (!Number.isFinite(Number(value))) return "—";
    return new Intl.NumberFormat("en-US", { maximumFractionDigits: digits }).format(Number(value));
  };

  const setStatus = (message, state = "") => {
    statusText.textContent = message;
    statusBox.className = "connection-status" + (state ? " " + state : "");
  };

  const setText = (id, value) => {
    byId(id).textContent = value;
  };

  const renderBreakdown = (breakdown) => {
    const container = byId("breakdown-list");
    container.replaceChildren();
    const items = [
      { key: "trend", label: "Tendencia", max: 40 },
      { key: "momentum", label: "Momentum", max: 25 },
      { key: "volume", label: "Volumen", max: 15 }
    ];
    for (const item of items) {
      const value = Number(breakdown[item.key] ?? 0);
      const row = document.createElement("div");
      row.className = "breakdown-row";
      const name = document.createElement("span");
      name.className = "breakdown-name";
      name.textContent = item.label;
      const track = document.createElement("div");
      track.className = "breakdown-track";
      const fill = document.createElement("div");
      fill.className = "breakdown-fill";
      fill.style.width = Math.max(0, Math.min(100, (value / item.max) * 100)) + "%";
      track.appendChild(fill);
      const amount = document.createElement("span");
      amount.className = "breakdown-value";
      amount.textContent = value + " / " + item.max;
      row.append(name, track, amount);
      container.appendChild(row);
    }
  };

  const renderAnalysis = (payload) => {
    const data = payload.analysis;
    const indicators = data.indicators;
    const macd = indicators.macd;
    setText("score-value", String(data.score));
    byId("score-bar").style.width = Math.max(0, Math.min(100, Number(data.score))) + "%";
    setText("last-price", formatNumber(data.last_close, 4));
    setText("rsi-value", formatNumber(indicators.rsi_14, 2));
    setText("relative-volume", formatNumber(indicators.relative_volume, 2) + "x");
    setText("ema-9", formatNumber(indicators.ema_9, 4));
    setText("ema-21", formatNumber(indicators.ema_21, 4));
    setText("ema-50", formatNumber(indicators.ema_50, 4));
    setText("ema-200", formatNumber(indicators.ema_200, 4));
    setText("macd-line", formatNumber(macd.line, 6));
    setText("macd-signal", formatNumber(macd.signal, 6));
    setText("macd-hist", formatNumber(macd.histogram, 6));
    setText("raw-score", breakdownLabel(data.score_breakdown));
    setText("candles-count", payload.candles_used + " velas analizadas");
    setText("market-label", payload.symbol + " · " + payload.timeframe.toUpperCase());
    setText("last-candle", payload.latest_candle_timestamp
      ? "Vela: " + new Date(payload.latest_candle_timestamp).toLocaleString()
      : "Último dato recibido");
    setText("score-caption", data.score_type === "heuristic_0_100_not_probability"
      ? "Índice heurístico; no es una probabilidad."
      : "Puntuación cuantitativa experimental.");
    setText("source-label", "Fuente: " + payload.source);
    renderBreakdown(data.score_breakdown);
    byId("empty-state").classList.add("hidden");
    byId("analysis-results").classList.remove("hidden");
  };

  const breakdownLabel = (breakdown) => {
    return Number(breakdown.raw_score) + " / " + Number(breakdown.raw_maximum) + " pts sin normalizar";
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const symbol = byId("symbol").value.trim().toUpperCase();
    const timeframe = byId("timeframe").value;

    if (!apiBase || !/^https?:\/\//i.test(apiBase)) {
      setStatus("La API todavía no está configurada. Revisa la publicación o inicia el backend local.", "error");
      return;
    }
    if (!/^[A-Z0-9]{2,20}\/[A-Z0-9]{2,20}$/.test(symbol)) {
      setStatus("Escribe el par con formato BTC/USDT.", "error");
      return;
    }

    button.disabled = true;
    button.querySelector("span").textContent = "Analizando…";
    setStatus("Conectando con la API y consultando datos públicos…", "loading");
    try {
      const query = new URLSearchParams({ symbol, timeframe, limit: "300" });
      const response = await fetch(apiBase + "/api/v1/analysis?" + query.toString(), {
        method: "GET",
        headers: { "Accept": "application/json" }
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(payload.detail || "La API respondió con HTTP " + response.status);
      }
      renderAnalysis(payload);
      setStatus("Análisis completado · " + payload.candles_used + " velas recibidas", "");
    } catch (error) {
      setStatus("No se pudo completar el análisis: " + (error.message || "error de conexión"), "error");
    } finally {
      button.disabled = false;
      button.querySelector("span").textContent = "Ejecutar análisis";
    }
  });

  setStatus(apiBase ? "API configurada: " + apiBase : "API pendiente de configurar", apiBase ? "" : "error");
})();
