import type { ReactElement } from "react";

export interface ScannerAssetError {
  symbol: string;
  provider: string;
  error_type: string;
  http_status: number | null;
  latency_ms: number | null;
  error: string;
}

export interface ScannerFailure {
  status: string;
  code: string;
  message: string;
  errors: ScannerAssetError[];
}

export declare function parseScannerFailure(
  httpStatus: number,
  payload: unknown,
): ScannerFailure;

export declare function ScannerErrorList(
  props: { errors: ScannerAssetError[] },
): ReactElement | null;
