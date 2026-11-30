"use strict";

const assert = require("node:assert/strict");
const { test } = require("node:test");
const {
  scannerCacheKey,
  readScannerCache,
  writeScannerCache,
  getScannerClientId,
  initialDashboardEndpoints,
} = require("../lib/scanner-cache.cjs");

function memoryStorage() {
  const values = new Map();
  return {
    getItem(key) { return values.has(key) ? values.get(key) : null; },
    setItem(key, value) { values.set(key, String(value)); },
    values,
  };
}

test("scanner cache is scoped by horizon, market and explicit symbols", () => {
  const all = scannerCacheKey("MEDIUM", "ALL", "");
  const swing = scannerCacheKey("SWING", "ALL", "");
  const equities = scannerCacheKey("MEDIUM", "US_EQUITY", "");
  const subset = scannerCacheKey("MEDIUM", "ALL", "AAPL,MSFT");

  assert.notEqual(all, swing);
  assert.notEqual(all, equities);
  assert.notEqual(all, subset);
  assert.equal(
    scannerCacheKey("MEDIUM", "ALL", " msft, AAPL "),
    subset,
    "symbol order and whitespace should not fork the browser cache",
  );
});

test("scanner result survives reload through browser storage and retains saved timestamp", () => {
  const storage = memoryStorage();
  const key = scannerCacheKey("MEDIUM", "ALL", "");
  const payload = {
    status: "COMPLETO",
    generated_at: "2026-11-30T12:00:00Z",
    last_data_timestamp: "2026-11-30T11:59:00Z",
    items: [{ symbol: "AAPL", price: 100 }],
    errors: [],
  };
  const saved = writeScannerCache(storage, key, payload, "2026-11-30T12:01:00Z");
  const restored = readScannerCache(storage, key);

  assert.equal(saved.savedAt, "2026-11-30T12:01:00Z");
  assert.deepEqual(restored.payload, payload);
  assert.equal(restored.savedAt, saved.savedAt);
});

test("invalid browser cache is ignored without throwing", () => {
  const storage = memoryStorage();
  const key = scannerCacheKey("LONG", "CRYPTO", "");
  storage.setItem(key, "{invalid");
  assert.equal(readScannerCache(storage, key), null);
  assert.equal(writeScannerCache(undefined, key, { items: [] }), null);
});

test("browser client id is stable across tabs and reloads using the same storage", () => {
  const storage = memoryStorage();
  const first = getScannerClientId(storage);
  const second = getScannerClientId(storage);

  assert.ok(first.startsWith("tb-"));
  assert.equal(second, first);
});

test("page-load request policy contains health and account only, never the scanner", () => {
  const endpoints = initialDashboardEndpoints("https://api.example.test");
  assert.deepEqual(endpoints, [
    "https://api.example.test/health",
    "https://api.example.test/paper/account",
  ]);
  assert.equal(endpoints.some((url) => url.includes("/scan")), false);
});
