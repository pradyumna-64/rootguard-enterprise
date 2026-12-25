export const COLORS = {
  // Base Background & Surfaces
  background: {
    dark: "#09090b",
    light: "#ffffff",
  },
  surface: {
    dark: "#121215",
    light: "#f8fafc",
  },
  elevatedSurface: {
    dark: "#1c1c21",
    light: "#f1f5f9",
  },

  // Brand Palette
  primary: {
    DEFAULT: "#06b6d4", // Cyber Cyan
    hover: "#0891b2",
    light: "#67e8f9",
  },
  secondary: {
    DEFAULT: "#3b82f6", // Electric Blue
    hover: "#2563eb",
    light: "#93c5fd",
  },
  accent: {
    DEFAULT: "#8b5cf6", // Neon Violet
    hover: "#7c3aed",
    light: "#c4b5fd",
  },

  // Operational Status Colors
  status: {
    success: "#10b981",  // Green
    warning: "#f59e0b",  // Amber
    critical: "#ef4444", // Red
    info: "#06b6d4",     // Cyan
  },

  // Typography Colors
  text: {
    primary: {
      dark: "#f8fafc",
      light: "#0f172a",
    },
    secondary: {
      dark: "#94a3b8",
      light: "#475569",
    },
    muted: {
      dark: "#64748b",
      light: "#94a3b8",
    },
  },

  // Borders & Dividers
  border: {
    dark: "#27272a",
    light: "#e2e8f0",
  },
} as const;

export type ColorToken = typeof COLORS;
