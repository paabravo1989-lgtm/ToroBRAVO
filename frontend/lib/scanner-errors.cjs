"use strict";

const React = require("react");

function parseScannerFailure(httpStatus, payload) {
  const detail = payload && typeof payload.detail === "object" ? payload.detail : {};
  const rawErrors = Array.isArray(detail.errors) ? detail.errors : [];
  const errors = rawErrors.map((item) => ({
    symbol: String(item.symbol || "—"),
    provider: String(item.provider || "Proveedor no identificado"),
    error_type: String(item.error_type || "Error"),
    http_status: Number.isFinite(Number(item.http_status)) && item.http_status !== null
      ? Number(item.http_status)
      : null,
    latency_ms: Number.isFinite(Number(item.latency_ms)) && item.latency_ms !== null
      ? Number(item.latency_ms)
      : null,
    error: String(item.error || item.detail || "El proveedor no devolvió detalle."),
  }));
  const message = typeof detail.message === "string"
    ? detail.message
    : typeof payload?.detail === "string"
      ? payload.detail
      : `El scanner respondió HTTP ${httpStatus}; no se pudo completar la consulta de mercado.`;

  return {
    status: String(detail.status || "PROVEEDOR_NO_DISPONIBLE"),
    code: String(detail.code || ""),
    message,
    errors,
  };
}

function ScannerErrorList({ errors }) {
  if (!Array.isArray(errors) || errors.length === 0) return null;

  return React.createElement(
    "div",
    { className: "scanner-errors", "data-testid": "scanner-errors" },
    React.createElement("b", null, `Errores por activo (${errors.length})`),
    ...errors.map((item, index) => React.createElement(
      "p",
      { key: `${item.symbol || "asset"}-${index}` },
      React.createElement("b", null, item.symbol || "—"),
      ` · ${item.provider || "Proveedor no identificado"} · ${item.error_type || "Error"}`,
      item.http_status ? ` · HTTP ${item.http_status}` : "",
      item.latency_ms != null ? ` · ${item.latency_ms} ms` : "",
      React.createElement("br"),
      React.createElement("span", null, item.error || "Sin detalle del proveedor."),
    )),
  );
}

module.exports = { parseScannerFailure, ScannerErrorList };
