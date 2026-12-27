import { Platform } from "react-native";

const DEFAULT_URL = Platform.OS === "android" ? "http://10.0.2.2:8001" : "http://localhost:8001";

export const API_URL = (process.env.EXPO_PUBLIC_API_URL || DEFAULT_URL).replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;
  code: string;
  detail: any;

  constructor(message: string, status = 0, code = "request_failed", detail: any = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

let authToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;

export function getToken(): string | null {
  return authToken;
}

export function setToken(token: string | null): void {
  authToken = token;
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return "Something went wrong. Please try again.";
}

export function resolveUrl(path: string): string {
  if (/^https?:\/\//.test(path)) return path;
  return `${API_URL}${path.startsWith("/") ? path : `/${path}`}`;
}

function messageFromDetail(detail: any, status: number): { message: string; code: string } {
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const message = typeof detail.message === "string" && detail.message ? detail.message : `Request failed (${status})`;
    const code = typeof detail.code === "string" && detail.code ? detail.code : "request_failed";
    return { message, code };
  }
  if (Array.isArray(detail)) {
    const parts = detail
      .map((d) => (d && typeof d === "object" ? String(d.msg || "") : String(d || "")))
      .filter(Boolean);
    if (parts.length) return { message: parts.join(". "), code: "validation_error" };
  }
  if (typeof detail === "string" && detail) return { message: detail, code: "request_failed" };
  return { message: `Request failed (${status})`, code: "request_failed" };
}

export type RequestOptions = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  json?: any;
  form?: FormData;
  auth?: boolean;
};

export async function request<T = any>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", json, form, auth = true } = options;
  const headers: Record<string, string> = { Accept: "application/json" };
  if (auth && authToken) headers.Authorization = `Bearer ${authToken}`;
  let body: any;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (form) {
    body = form;
  }

  let res: Response;
  try {
    res = await fetch(resolveUrl(path), { method, headers, body });
  } catch {
    throw new ApiError(`Cannot reach the server at ${API_URL}. Check that the backend is running and the API URL is correct.`, 0, "network_error");
  }

  const contentType = res.headers.get("content-type") || "";
  let payload: any = null;
  if (contentType.includes("application/json")) {
    try {
      payload = await res.json();
    } catch {
      payload = null;
    }
  } else {
    try {
      const text = await res.text();
      payload = text ? text : null;
    } catch {
      payload = null;
    }
  }

  if (!res.ok) {
    const detail = payload && typeof payload === "object" && "detail" in payload ? payload.detail : payload;
    const { message, code } = messageFromDetail(detail, res.status);
    if (res.status === 401 && auth) unauthorizedHandler?.();
    throw new ApiError(message, res.status, code, detail);
  }
  return payload as T;
}

export async function requestBytes(path: string): Promise<{ bytes: ArrayBuffer; contentType: string; filename: string | null }> {
  const headers: Record<string, string> = {};
  if (authToken) headers.Authorization = `Bearer ${authToken}`;
  let res: Response;
  try {
    res = await fetch(resolveUrl(path), { headers });
  } catch {
    throw new ApiError(`Cannot reach the server at ${API_URL}. Check that the backend is running and the API URL is correct.`, 0, "network_error");
  }
  if (!res.ok) {
    let payload: any = null;
    try {
      payload = await res.json();
    } catch {
      payload = null;
    }
    const detail = payload && typeof payload === "object" && "detail" in payload ? payload.detail : payload;
    const { message, code } = messageFromDetail(detail, res.status);
    if (res.status === 401) unauthorizedHandler?.();
    throw new ApiError(message, res.status, code, detail);
  }
  const disp = res.headers.get("content-disposition") || "";
  const match = /filename="?([^";]+)"?/i.exec(disp);
  return {
    bytes: await res.arrayBuffer(),
    contentType: contentDispositionContentType(res.headers.get("content-type")),
    filename: match ? decodeURIComponent(match[1]) : null,
  };
}

function contentDispositionContentType(value: string | null): string {
  if (!value) return "application/octet-stream";
  return value.split(";")[0].trim() || "application/octet-stream";
}

export const api = {
  get: <T = any>(path: string, options: Omit<RequestOptions, "method"> = {}) => request<T>(path, { ...options, method: "GET" }),
  post: <T = any>(path: string, json?: any, options: Omit<RequestOptions, "method" | "json"> = {}) => request<T>(path, { ...options, method: "POST", json }),
  put: <T = any>(path: string, json?: any, options: Omit<RequestOptions, "method" | "json"> = {}) => request<T>(path, { ...options, method: "PUT", json }),
  patch: <T = any>(path: string, json?: any, options: Omit<RequestOptions, "method" | "json"> = {}) => request<T>(path, { ...options, method: "PATCH", json }),
  delete: <T = any>(path: string, options: Omit<RequestOptions, "method"> = {}) => request<T>(path, { ...options, method: "DELETE" }),
};
