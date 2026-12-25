export const APP_NAME = "RootGuard Enterprise";
export const APP_DESCRIPTION = "AI Incident Intelligence Platform";
export const APP_VERSION = "1.0.0";

export const APP_CONFIG = {
  name: "RootGuard Enterprise",
  shortName: "RootGuard",
  version: "1.0.0",
  tagline: "AI Incident Intelligence & Autonomous Remediation Platform",
  company: "RootGuard Enterprise Inc.",
  supportEmail: "support@rootguard.enterprise",
  repository: "https://github.com/pradyumna-64/rootguard-enterprise",
  copyright: "© 2026 RootGuard Enterprise. All rights reserved.",
} as const;

export type AppConfig = typeof APP_CONFIG;
