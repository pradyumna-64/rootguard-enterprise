export const ANIMATION_DURATION = {
  fast: "150ms",
  sidebar: "250ms",
  normal: "300ms",
  slow: "500ms",
} as const;

export const ANIMATION_EASING = {
  easeInOut: "cubic-bezier(0.4, 0, 0.2, 1)",
  easeOut: "cubic-bezier(0, 0, 0.2, 1)",
  easeIn: "cubic-bezier(0.4, 0, 1, 1)",
  bounce: "cubic-bezier(0.34, 1.56, 0.64, 1)",
} as const;

export const ANIMATIONS = {
  duration: ANIMATION_DURATION,
  easing: ANIMATION_EASING,
  defaultTransition: "all 300ms cubic-bezier(0.4, 0, 0.2, 1)",
  sidebarTransition: "all 250ms cubic-bezier(0.4, 0, 0.2, 1)",
} as const;

export type AnimationToken = typeof ANIMATIONS;
