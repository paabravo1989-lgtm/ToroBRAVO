"use strict";

const CACHE_PREFIX = "toro-bravo:scanner:v1:";
const CLIENT_ID_KEY = "toro-bravo:scanner-client-id";

function scannerCacheKey(horizon, market, symbols) {
  const normalizedSymbols = String(symbols || "")
    .split(",")
    .map((value) => value.trim().toUpperCase())
    .filter(Boolean)
    .sort()
    .join(",");
  return CACHE_PREFIX + encodeURIComponent([
    String(horizon || "MEDIUM").toUpperCase(),
    String(market || "ALL").toUpperCase(),
    normalizedSymbols,
  ].join("|"));
}

function readScannerCache(storage, key) {
  try {
    const raw = storage?.getItem(key);
    if (!raw) return null;
    const value = JSON.parse(raw);
    if (!value || value.version !== 1 || !value.payload || !Array.isArray(value.payload.items)) {
      return null;
    }
    return value;
  } catch {
    return null;
  }
}

function writeScannerCache(storage, key, payload, savedAt = new Date().toISOString()) {
  try {
    const value = { version: 1, savedAt, payload };
    storage?.setItem(key, JSON.stringify(value));
    return value;
  } catch {
    // A private-browsing quota or disabled localStorage must not break scanning.
    return null;
  }
}

function getScannerClientId(storage) {
  try {
    const existing = storage?.getItem(CLIENT_ID_KEY);
    if (existing) return existing;
    const randomPart = Math.random().toString(36).slice(2, 12);
    const value = "tb-" + Date.now().toString(36) + "-" + randomPart;
    storage?.setItem(CLIENT_ID_KEY, value);
    return value;
  } catch {
    return "tb-ephemeral";
  }
}

function initialDashboardEndpoints(apiBase) {
  return [apiBase + "/health", apiBase + "/paper/account"];
}

module.exports = {
  scannerCacheKey,
  readScannerCache,
  writeScannerCache,
  getScannerClientId,
  initialDashboardEndpoints,
};
