export const SPACING = {
  0: "0px",
  1: "4px",   // 0.25rem
  2: "8px",   // 0.5rem
  3: "12px",  // 0.75rem
  4: "16px",  // 1rem
  6: "24px",  // 1.5rem
  8: "32px",  // 2rem
  10: "40px", // 2.5rem
  12: "48px", // 3rem
  16: "64px", // 4rem
  20: "80px", // 5rem
  24: "96px", // 6rem
} as const;

export const SPACING_SCALE = [4, 8, 12, 16, 24, 32, 40, 48, 64, 80, 96] as const;

export type SpacingToken = typeof SPACING;
