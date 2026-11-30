export type ScannerPayload = {
  status?: string;
  message?: string;
  generated_at?: string;
  last_data_timestamp?: string | null;
  items: unknown[];
  errors?: unknown[];
  [key: string]: unknown;
};

export type ScannerCacheEntry = {
  version: 1;
  savedAt: string;
  payload: ScannerPayload;
};

export function scannerCacheKey(
  horizon: string,
  market: string,
  symbols?: string,
): string;

export function readScannerCache(
  storage: Storage | undefined,
  key: string,
): ScannerCacheEntry | null;

export function writeScannerCache(
  storage: Storage | undefined,
  key: string,
  payload: ScannerPayload,
  savedAt?: string,
): ScannerCacheEntry | null;

export function getScannerClientId(storage: Storage | undefined): string;

export function initialDashboardEndpoints(apiBase: string): string[];
