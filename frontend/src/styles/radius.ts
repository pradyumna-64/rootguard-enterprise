export const RADIUS = {
  none: "0px",
  sm: "4px",   // 0.25rem
  md: "8px",   // 0.5rem
  lg: "12px",  // 0.75rem
  xl: "16px",  // 1rem
  full: "9999px",
} as const;

export type RadiusToken = typeof RADIUS;
