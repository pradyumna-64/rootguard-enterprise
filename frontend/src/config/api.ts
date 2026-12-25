const API_PREFIX = "/api/v1";
const DEV_DEFAULT_API_URL = `http://localhost:8000${API_PREFIX}`;
const PROD_DEFAULT_API_URL = API_PREFIX;

/**
 * Normalize a configured API URL into a consistent base URL ending in `/api/v1`
 * without trailing slashes or duplicated `/api/v1` segments.
 *
 * Defaults to same-origin `/api/v1` in production and `http://localhost:8000/api/v1`
 * in local development/test environments.
 */
export function normalizeApiBaseUrl(
  rawUrl?: string,
  isProduction: boolean = process.env.NODE_ENV === "production"
): string {
  const defaultBase = isProduction ? PROD_DEFAULT_API_URL : DEV_DEFAULT_API_URL;
  const trimmed = (rawUrl ?? "").trim();

  if (!trimmed) {
    return defaultBase;
  }

  let clean = trimmed.replace(/\/+$/, "");
  if (!clean) {
    return API_PREFIX;
  }

  while (clean.endsWith(`${API_PREFIX}${API_PREFIX}`)) {
    clean = clean.slice(0, -API_PREFIX.length);
  }

  return clean.endsWith(API_PREFIX) ? clean : `${clean}${API_PREFIX}`;
}

export const API_BASE_URL = normalizeApiBaseUrl(process.env.NEXT_PUBLIC_API_URL);
export const API_TIMEOUT_MS = 15000;

/**
 * Build a full API endpoint URL using the canonical base URL while avoiding
 * duplicated `/api/v1/api/v1` path segments.
 */
export function buildApiUrl(endpoint: string, baseUrl: string = API_BASE_URL): string {
  if (/^https?:\/\//i.test(endpoint)) {
    return endpoint;
  }

  const normalizedBase = normalizeApiBaseUrl(baseUrl);
  let cleanEndpoint = endpoint.trim();
  cleanEndpoint = cleanEndpoint.startsWith("/") ? cleanEndpoint : `/${cleanEndpoint}`;
  cleanEndpoint = cleanEndpoint.replace(/^\/+/, "/");

  while (cleanEndpoint === API_PREFIX || cleanEndpoint.startsWith(`${API_PREFIX}/`)) {
    cleanEndpoint = cleanEndpoint.slice(API_PREFIX.length) || "/";
  }

  if (cleanEndpoint === "/") {
    return normalizedBase;
  }

  return `${normalizedBase}${cleanEndpoint}`;
}

/**
 * Resolve WebSocket base URL for explicit WS overrides, full HTTP API bases,
 * or same-origin relative `/api/v1` deployments in the browser.
 */
export function getWsBaseUrl(): string {
  const explicitWs = process.env.NEXT_PUBLIC_WS_URL?.trim();
  if (explicitWs) {
    return explicitWs.replace(/\/+$/, "");
  }

  if (/^https?:\/\//i.test(API_BASE_URL)) {
    return `${API_BASE_URL.replace(/^http/i, "ws")}/ws`;
  }

  if (typeof window !== "undefined" && window.location) {
    const wsProtocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${wsProtocol}//${window.location.host}${API_BASE_URL}/ws`;
  }

  return `${API_BASE_URL}/ws`;
}

export const WS_BASE_URL = getWsBaseUrl();
