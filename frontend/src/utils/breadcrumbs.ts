import type { NavItem } from "@/constants/navigation";

export interface BreadcrumbItem {
  id: string;
  title: string;
  href: string;
  isCurrent: boolean;
}

/**
 * resolveBreadcrumbs - Pure Route Resolution Utility for Sprint F2.3 Phase 2
 * 
 * PURE FUNCTION CONTRACT:
 * - MUST NOT call usePathname() or React hooks
 * - MUST NOT access Zustand stores
 * - MUST NOT access browser APIs (window, localStorage)
 * - MUST NOT perform API network calls
 * 
 * Route Mapping Rules:
 * - Root convention: /dashboard -> "Dashboard" (No "Home -> Dashboard" prefix)
 * - Known routes map to titles in NAVIGATION_ITEMS
 * - Dynamic IDs (e.g. INC-4092) preserved as exact uppercase tokens
 * - Unknown segments fall back gracefully to Title Case without throwing exceptions
 * - Query parameters ignored (pathname semantics)
 */
export function resolveBreadcrumbs(
  pathname: string,
  navigationItems: NavItem[] = []
): BreadcrumbItem[] {
  // 1. Clean raw pathname (strip query params and trailing slashes)
  const cleanPath = (pathname || "/dashboard").split("?")[0].replace(/\/+$/, "");

  // 2. Handle root route /dashboard
  if (!cleanPath || cleanPath === "" || cleanPath === "/dashboard") {
    return [
      {
        id: "dashboard",
        title: "Dashboard",
        href: "/dashboard",
        isCurrent: true,
      },
    ];
  }

  const rawSegments = cleanPath.split("/").filter(Boolean);

  // Ignore leading "dashboard" if present, as Dashboard is root level
  const segments = rawSegments[0] === "dashboard" ? rawSegments.slice(1) : rawSegments;

  const items: BreadcrumbItem[] = [
    {
      id: "dashboard",
      title: "Dashboard",
      href: "/dashboard",
      isCurrent: segments.length === 0,
    },
  ];

  let currentPath = "/dashboard";

  for (let i = 0; i < segments.length; i++) {
    const segment = segments[i];
    currentPath += `/${segment}`;
    const isCurrent = i === segments.length - 1;

    // Search in NAVIGATION_ITEMS for matching href or id
    const navMatch = navigationItems.find(
      (item) => item.href === currentPath || item.id === segment
    );

    let title = "";

    if (navMatch) {
      // Map known route titles to breadcrumb labels
      if (navMatch.title === "AI Root Cause Engine") {
        title = "AI Intelligence";
      } else if (navMatch.title === "Incident Reports") {
        title = "Reports";
      } else if (navMatch.title === "Analytics & SLA") {
        title = "Analytics";
      } else if (navMatch.title === "Service Topology") {
        title = "Topology";
      } else {
        title = navMatch.title;
      }
    } else {
      // Dynamic ID or Unknown Segment Fallback
      if (
        /^[A-Z0-9_-]+$/.test(segment) ||
        (segment.includes("-") && segment === segment.toUpperCase())
      ) {
        // Uppercase ID format e.g. INC-4092
        title = segment;
      } else {
        // Convert slug to Title Case e.g. custom-report -> Custom Report
        title = segment
          .split("-")
          .map((word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
          .join(" ");
      }
    }

    items.push({
      id: segment,
      title,
      href: currentPath,
      isCurrent,
    });
  }

  // 3. Depth Capping (Max Depth 4 Levels)
  if (items.length > 4) {
    const root = items[0];
    const leaf = items[items.length - 1];
    const prevLeaf = items[items.length - 2];
    const prevLeaf2 = items[items.length - 3];
    return [root, prevLeaf2, prevLeaf, leaf];
  }

  return items;
}
