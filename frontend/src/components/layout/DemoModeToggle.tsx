"use client";

import React from "react";
import { useDemoStore } from "@/stores/demo-store";
import { Sparkles, Activity } from "lucide-react";

export function DemoModeToggle() {
  const { isDemoMode, toggleDemoMode } = useDemoStore();

  return (
    <button
      onClick={toggleDemoMode}
      title={
        isDemoMode
          ? "Click to switch to Live Mode (Real Telemetry)"
          : "Click to switch to Demo Mode (Apex Storefront Seed)"
      }
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-semibold rounded-full transition-all border shadow-sm ${
        isDemoMode
          ? "bg-purple-900/40 text-purple-300 border-purple-500/50 hover:bg-purple-900/60"
          : "bg-emerald-950/40 text-emerald-300 border-emerald-500/50 hover:bg-emerald-950/60"
      }`}
    >
      {isDemoMode ? (
        <>
          <Sparkles className="w-3.5 h-3.5 text-purple-400 animate-pulse" />
          <span>DEMO MODE</span>
        </>
      ) : (
        <>
          <Activity className="w-3.5 h-3.5 text-emerald-400" />
          <span>LIVE MODE</span>
        </>
      )}
    </button>
  );
}
