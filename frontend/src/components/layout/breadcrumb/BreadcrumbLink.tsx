import React from "react";
import Link from "next/link";
import { COLORS } from "@/styles/colors";

export interface BreadcrumbLinkProps {
  href: string;
  children: React.ReactNode;
}

/**
 * BreadcrumbLink Component - Phase 2
 * Renders interactive parent route links with keyboard accessibility and Cyan focus outline rings.
 */
export function BreadcrumbLink({ href, children }: BreadcrumbLinkProps) {
  return (
    <Link
      href={href}
      className="text-xs font-medium truncate transition-colors hover:text-cyan-400 focus:outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 rounded px-1 py-0.5"
      style={{ color: COLORS.text.secondary.dark }}
    >
      {children}
    </Link>
  );
}
