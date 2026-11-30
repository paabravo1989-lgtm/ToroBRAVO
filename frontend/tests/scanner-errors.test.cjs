"use strict";

const assert = require("node:assert/strict");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const { test } = require("node:test");
const { parseScannerFailure, ScannerErrorList } = require("../lib/scanner-errors.cjs");

test("HTTP 503 PROVIDER_UNAVAILABLE renders per-asset errors, not a generic network error", () => {
  const responseBody = {
    detail: {
      code: "PROVIDER_UNAVAILABLE",
      status: "PROVEEDOR_NO_DISPONIBLE",
      message: "No se pudo obtener ningún activo. Revisa los proveedores.",
      selected_count: 1,
      successful_count: 0,
      errors: [{
        symbol: "BTC-USD",
        provider: "Binance",
        error_type: "ExchangeNotAvailable",
        http_status: 451,
        latency_ms: 15234.6,
        error: "Binance market-data endpoint returned HTTP 451",
      }],
    },
  };

  const failure = parseScannerFailure(503, responseBody);
  assert.equal(failure.code, "PROVIDER_UNAVAILABLE");
  assert.equal(failure.status, "PROVEEDOR_NO_DISPONIBLE");
  assert.equal(failure.errors.length, 1);

  const html = renderToStaticMarkup(
    React.createElement(ScannerErrorList, { errors: failure.errors }),
  );

  assert.match(html, /data-testid="scanner-errors"/);
  assert.match(html, /BTC-USD/);
  assert.match(html, /Binance/);
  assert.match(html, /ExchangeNotAvailable/);
  assert.match(html, /HTTP 451/);
  assert.match(html, /15234\.6 ms/);
  assert.match(html, /HTTP 451/);
  assert.doesNotMatch(failure.message, /No fue posible conectar con los proveedores/);
  assert.doesNotMatch(html, /No fue posible conectar con los proveedores/);
});
