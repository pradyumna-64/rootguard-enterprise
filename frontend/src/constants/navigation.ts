import type { IconKey } from "./icons";

export interface NavItem {
  id: string;
  title: string;
  href: string;
  icon: IconKey;
  badge?: string;
  section?: "main" | "intelligence" | "system";
  isExternal?: boolean;
}

export const NAVIGATION_ITEMS: NavItem[] = [
  {
    id: "dashboard",
    title: "Dashboard",
    href: "/dashboard",
    icon: "dashboard",
    section: "main",
  },
  {
    id: "incidents",
    title: "Incidents",
    href: "/dashboard/incidents",
    icon: "incidents",
    badge: "Live",
    section: "main",
  },
  {
    id: "topology",
    title: "Service Topology",
    href: "/dashboard/topology",
    icon: "topology",
    section: "main",
  },
  {
    id: "telemetry",
    title: "Telemetry Stream",
    href: "/dashboard/telemetry",
    icon: "telemetry",
    section: "main",
  },
  {
    id: "ai-reasoning",
    title: "AI Root Cause Engine",
    href: "/dashboard/ai-reasoning",
    icon: "aiReasoning",
    section: "intelligence",
  },
  {
    id: "remediation",
    title: "Remediation Engine",
    href: "/dashboard/remediation",
    icon: "remediation",
    section: "intelligence",
  },
  {
    id: "governance",
    title: "Policy & Governance",
    href: "/dashboard/governance",
    icon: "security",
    badge: "SOC2",
    section: "intelligence",
  },
  {
    id: "reports",
    title: "Incident Reports",
    href: "/dashboard/reports",
    icon: "reports",
    section: "intelligence",
  },
  {
    id: "analytics",
    title: "Analytics & SLA",
    href: "/dashboard/analytics",
    icon: "analytics",
    section: "intelligence",
  },
  {
    id: "settings",
    title: "Settings",
    href: "/dashboard/settings",
    icon: "settings",
    section: "system",
  },
];
