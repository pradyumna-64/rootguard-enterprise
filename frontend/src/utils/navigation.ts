import type { NavItem } from "@/constants/navigation";

/**
 * Calculates the active navigation item ID based on the current pathname.
 * Uses a segment-aware, longest-matching-href strategy.
 * 
 * Rules:
 * 1. Root route "/dashboard" matches ONLY exact pathname === "/dashboard"
 *    to prevent matching sibling routes like "/dashboard/incidents".
 * 2. Nested routes (e.g. "/dashboard/incidents/INC-4092") match items if
 *    pathname === item.href OR pathname.startsWith(item.href + "/").
 * 3. Query parameters (e.g. "?status=critical") are ignored by Next.js usePathname().
 * 4. If multiple entries match, the item with the longest matching href wins.
 * 5. If no item matches (404/unmatched route), returns null (no item active).
 * 
 * @param pathname Current route pathname from usePathname()
 * @param items List of navigation items from registry
 * @returns ID of active navigation item, or null if no item matches
 */
export function getActiveNavItemId(
  pathname: string,
  items: NavItem[]
): string | null {
  if (!pathname) return null;

  let bestMatchId: string | null = null;
  let maxMatchLength = -1;

  for (const item of items) {
    if (!item.href) continue;

    if (item.href === "/dashboard") {
      if (pathname === "/dashboard") {
        if (item.href.length > maxMatchLength) {
          maxMatchLength = item.href.length;
          bestMatchId = item.id;
        }
      }
    } else {
      if (pathname === item.href || pathname.startsWith(item.href + "/")) {
        if (item.href.length > maxMatchLength) {
          maxMatchLength = item.href.length;
          bestMatchId = item.id;
        }
      }
    }
  }

  return bestMatchId;
}
