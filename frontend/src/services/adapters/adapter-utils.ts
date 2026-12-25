/**
 * Adapter Utilities — Sprint F5 Multi-Tenant Context (DEF-UI-001)
 *
 * Provides safe access to the active workspace organization ID and
 * idempotent query-parameter builder for multi-tenant backend routes.
 */

export const ACTIVE_ORG_STORAGE_KEY = "rg_active_org_id";

/**
 * Safely retrieve the currently selected active organization ID from storage.
 * Does not guess or default to an arbitrary organization when missing.
 */
export function getActiveOrganizationId(explicitOrgId?: string | null): string | null {
  if (explicitOrgId && typeof explicitOrgId === "string" && explicitOrgId.trim().length > 0) {
    return explicitOrgId.trim();
  }
  if (typeof window === "undefined") {
    return null;
  }
  try {
    const stored = localStorage.getItem(ACTIVE_ORG_STORAGE_KEY);
    return stored && stored.trim().length > 0 ? stored.trim() : null;
  } catch {
    return null;
  }
}

/**
 * Appends `organization_id` to an endpoint URL string idempotently.
 * Preserves all existing query parameters, hashes, and base paths.
 * If `organization_id` is already present or no active organization ID is available,
 * returns the original URL without duplicating or guessing.
 */
export function withOrganizationContext(
  endpoint: string,
  explicitOrgId?: string | null
): string {
  const orgId = getActiveOrganizationId(explicitOrgId);
  if (!orgId) {
    return endpoint;
  }

  // Parse hash fragment if present
  const [baseAndQuery, hash] = endpoint.split("#", 2);
  const [path, queryString] = baseAndQuery.split("?", 2);

  const searchParams = new URLSearchParams(queryString || "");

  // Idempotency: If organization_id is already explicitly present, do not overwrite or duplicate
  if (!searchParams.has("organization_id")) {
    searchParams.set("organization_id", orgId);
  }

  const newQuery = searchParams.toString();
  const formattedUrl = newQuery ? `${path}?${newQuery}` : path;
  return hash !== undefined ? `${formattedUrl}#${hash}` : formattedUrl;
}

