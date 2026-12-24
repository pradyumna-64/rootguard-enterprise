/**
 * API Client — Sprint F5.7
 *
 * Lightweight, fetch-based HTTP client for RootGuard Enterprise FastAPI backend.
 * Provides automatic JWT Bearer header injection, configurable request timeouts,
 * classified error handling, and helper methods for Auth/User/Org compatibility.
 */

import { API_BASE_URL, buildApiUrl, normalizeApiBaseUrl } from "@/config/api";

export interface Organization {
  id: string;
  name: string;
  slug?: string;
  role?: string;
}

export interface PermissionProfile {
  id: string;
  name: string;
  code: string;
  description?: string | null;
}

export interface RoleProfile {
  id: string;
  name: string;
  code: string;
  description?: string | null;
  is_system_role?: boolean;
  organization_id?: string | null;
  permissions?: PermissionProfile[];
}

export interface OrganizationDetailProfile {
  id: string;
  name: string;
  slug: string;
  is_active: boolean;
  is_demo?: boolean;
}

export interface OrganizationMemberProfile {
  id: string;
  organization_id: string;
  user_id: string;
  joined_at?: string;
  role?: RoleProfile | null;
  organization?: OrganizationDetailProfile | null;
}

export interface UserProfile {
  id: string;
  email: string;
  fullName?: string;
  full_name?: string;
  name?: string;
  role?: string;
  avatarUrl?: string;
  is_active?: boolean;
  is_superuser?: boolean;
  memberships?: OrganizationMemberProfile[];
}

export interface ApiClientConfig {
  baseUrl?: string;
  defaultTimeoutMs?: number;
}

export class NetworkError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "NetworkError";
  }
}

export class ApiError extends Error {
  status: number;
  data: unknown;

  constructor(status: number, message: string, data?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}

const DEFAULT_TIMEOUT_MS = 5000;

export class ApiClient {
  private baseUrl: string;
  private defaultTimeoutMs: number;

  constructor(config?: ApiClientConfig) {
    this.baseUrl = config?.baseUrl
      ? normalizeApiBaseUrl(config.baseUrl)
      : API_BASE_URL;
    this.defaultTimeoutMs = config?.defaultTimeoutMs || DEFAULT_TIMEOUT_MS;
  }

  private getAuthToken(): string | null {
    if (typeof window === "undefined") return null;
    try {
      return (
        localStorage.getItem("rg_access_token") ||
        localStorage.getItem("auth_token") ||
        localStorage.getItem("rootguard_access_token")
      );
    } catch {
      return null;
    }
  }

  private buildHeaders(customHeaders?: HeadersInit): Headers {
    const headers = new Headers(customHeaders);
    if (!headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    const token = this.getAuthToken();
    if (token && !headers.has("Authorization")) {
      headers.set("Authorization", `Bearer ${token}`);
    }

    return headers;
  }

  async request<T>(
    endpoint: string,
    options: RequestInit = {},
    timeoutMs?: number
  ): Promise<T> {
    const url = buildApiUrl(endpoint, this.baseUrl);

    const controller = new AbortController();
    const effectiveTimeout = timeoutMs || this.defaultTimeoutMs;
    const timeoutId = setTimeout(() => controller.abort(), effectiveTimeout);

    try {
      const response = await fetch(url, {
        ...options,
        headers: this.buildHeaders(options.headers),
        signal: controller.signal,
      });

      clearTimeout(timeoutId);

      if (!response.ok) {
        let errorData: unknown;
        try {
          errorData = await response.json();
        } catch {
          errorData = null;
        }

        const detailMsg =
          (errorData as { detail?: string })?.detail ||
          `HTTP ${response.status}: ${response.statusText}`;

        throw new ApiError(response.status, detailMsg, errorData);
      }

      if (response.status === 204) {
        return {} as T;
      }

      return (await response.json()) as T;
    } catch (err: unknown) {
      clearTimeout(timeoutId);

      if (err instanceof ApiError) {
        throw err;
      }

      if (err instanceof DOMException && err.name === "AbortError") {
        throw new NetworkError(
          `Request to ${endpoint} timed out after ${effectiveTimeout}ms.`
        );
      }

      if (err instanceof TypeError) {
        throw new NetworkError(
          `Failed to connect to backend service at ${url}. ${err.message}`
        );
      }

      throw new NetworkError(
        `Network failure executing request to ${endpoint}.`
      );
    }
  }

  async get<T>(endpoint: string, options?: RequestInit, timeoutMs?: number): Promise<T> {
    return this.request<T>(endpoint, { ...options, method: "GET" }, timeoutMs);
  }

  async post<T, B = unknown>(
    endpoint: string,
    body?: B,
    options?: RequestInit,
    timeoutMs?: number
  ): Promise<T> {
    return this.request<T>(
      endpoint,
      {
        ...options,
        method: "POST",
        body: body ? JSON.stringify(body) : undefined,
      },
      timeoutMs
    );
  }

  // --- Auth & Profile Helpers for Frontend Auth Context & Component Compatibility ---
  async login(
    email: string,
    pass: string,
    _tokenArg?: any
  ): Promise<{ access_token: string; refresh_token: string }> {
    const res = await this.post<{ access_token: string; refresh_token?: string }>(
      "/auth/login",
      { email, password: pass }
    );
    return {
      access_token: res.access_token,
      refresh_token: res.refresh_token || "",
    };
  }

  async register(
    email: string,
    pass: string,
    name: string,
    _tokenArg?: any
  ): Promise<{ access_token: string; refresh_token: string }> {
    const res = await this.post<{ access_token: string; refresh_token?: string }>(
      "/auth/register",
      { email, password: pass, full_name: name }
    );
    return {
      access_token: res.access_token,
      refresh_token: res.refresh_token || "",
    };
  }

  async logout(_tokenArg?: any, _optArg?: any): Promise<void> {
    try {
      await this.post("/auth/logout");
    } catch {
      // Ignore logout backend error
    }
  }

  async getProfile(_tokenArg?: any): Promise<UserProfile> {
    const p = await this.get<UserProfile>("/users/me");
    const resolvedName = p.full_name || p.fullName || p.email || "";
    return {
      ...p,
      full_name: resolvedName,
      fullName: resolvedName,
    };
  }

  async listOrganizations(_tokenArg?: any): Promise<Organization[]> {
    const list = await this.get<Organization[]>("/organizations");
    return list || [];
  }

  async createOrganization(nameOrToken: string, arg2?: any): Promise<Organization> {
    let orgName = nameOrToken;
    if (arg2 && typeof arg2 === "string" && arg2.trim().length > 0) {
      orgName = arg2;
    }
    return await this.post<Organization>("/organizations", { name: orgName.trim() });
  }
}

export const apiClient = new ApiClient();
