"use client";

import React from "react";
import { COLORS } from "@/styles/colors";

export interface AuthCardProps {
  title: string;
  subtitle: string;
  children: React.ReactNode;
}

/**
 * AuthCard Component - Sprint F4.1
 * 
 * Reusable dark glassmorphism card layout container for authentication views.
 */
export function AuthCard({ title, subtitle, children }: AuthCardProps) {
  return (
    <div className="flex flex-col items-center justify-center min-h-screen p-4 bg-zinc-950 text-zinc-100">
      <div className="w-full max-w-md space-y-6">
        {/* Brand Header */}
        <div className="flex flex-col items-center text-center space-y-2">
          <div className="flex items-center space-x-2.5">
            <div className="w-9 h-9 rounded-lg bg-cyan-500/10 border border-cyan-500/30 flex items-center justify-center text-cyan-400 font-bold text-lg shadow-lg shadow-cyan-500/10">
              RG
            </div>
            <span className="text-xl font-bold tracking-tight text-zinc-100 font-mono">
              RootGuard Enterprise
            </span>
          </div>
          <h1 className="text-xl font-semibold tracking-tight text-zinc-100 mt-4">
            {title}
          </h1>
          <p className="text-xs text-zinc-400 max-w-xs">
            {subtitle}
          </p>
        </div>

        {/* Card Body */}
        <div
          className="p-6 rounded-xl border bg-zinc-900/60 backdrop-blur-md shadow-2xl space-y-4"
          style={{ borderColor: COLORS.border.dark }}
        >
          {children}
        </div>

        {/* System Footer */}
        <div className="text-center text-[11px] text-zinc-600 font-mono">
          <span>RootGuard Enterprise Incident Intelligence &bull; v0.1.0</span>
        </div>
      </div>
    </div>
  );
}
