export const TYPOGRAPHY = {
  hero: {
    fontSize: "2.5rem", // 40px
    lineHeight: "3rem",
    fontWeight: "700",
    letterSpacing: "-0.025em",
  },
  pageTitle: {
    fontSize: "2rem", // 32px
    lineHeight: "2.5rem",
    fontWeight: "700",
    letterSpacing: "-0.02em",
  },
  sectionTitle: {
    fontSize: "1.5rem", // 24px
    lineHeight: "2rem",
    fontWeight: "600",
    letterSpacing: "-0.015em",
  },
  cardTitle: {
    fontSize: "1.125rem", // 18px
    lineHeight: "1.75rem",
    fontWeight: "600",
    letterSpacing: "-0.01em",
  },
  body: {
    fontSize: "0.875rem", // 14px
    lineHeight: "1.25rem",
    fontWeight: "400",
    letterSpacing: "0em",
  },
  caption: {
    fontSize: "0.75rem", // 12px
    lineHeight: "1rem",
    fontWeight: "400",
    letterSpacing: "0.01em",
  },
} as const;

export type TypographyToken = typeof TYPOGRAPHY;
