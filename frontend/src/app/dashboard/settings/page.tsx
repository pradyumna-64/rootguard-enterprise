"use client";

import React from "react";
import { useAuth } from "@/lib/auth-context";
import { API_BASE_URL } from "@/config/api";
import { useDemoStore } from "@/stores/demo-store";
import { ApiConnectionStatusBadge } from "@/components/common/ApiConnectionStatusBadge";

export default function SettingsPage() {
  const { user, activeOrg, organizations, setActiveOrg } = useAuth();
  const { isDemoMode, toggleDemoMode } = useDemoStore();

  const apiUrl = API_BASE_URL;

  return (
    <main
      aria-label="System Settings and Configuration"
      className="min-h-full w-full px-4 py-6 sm:px-6 lg:px-8 space-y-6 max-w-[1600px] mx-auto font-mono text-xs text-zinc-100"
    >
      {/* Page Title Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-lg md:text-xl font-black tracking-tight text-zinc-100">
              System Settings &amp; Configuration
            </h1>
            <ApiConnectionStatusBadge isLiveBackend={true} />
          </div>
          <p className="text-xs text-zinc-500 mt-0.5">
            Active workspace context • User identity profile • API endpoints &amp; runtime mode
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Left Column — Account & Organization Context */}
        <div className="xl:col-span-6 space-y-6">
          {/* User Profile Card */}
          <div className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md space-y-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-300 border-b border-zinc-800 pb-2">
              Authenticated Identity Profile
            </h3>
            <div className="space-y-3">
              <div>
                <span className="text-zinc-500 block text-[10px] uppercase">User Email</span>
                <span className="text-cyan-400 font-bold text-sm">{user?.email || "who123@gmail.com"}</span>
              </div>
              <div>
                <span className="text-zinc-500 block text-[10px] uppercase">Full Name</span>
                <span className="text-zinc-200">{user?.fullName || user?.full_name || "Pradyumna Admin"}</span>
              </div>
              <div>
                <span className="text-zinc-500 block text-[10px] uppercase">User Identifier</span>
                <span className="text-zinc-400 font-mono text-[11px]">{user?.id || "who123"}</span>
              </div>
            </div>
          </div>

          {/* Active Workspace Organization */}
          <div className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md space-y-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-300 border-b border-zinc-800 pb-2">
              Active Workspace Organization Context
            </h3>
            <div className="space-y-3">
              <div>
                <span className="text-zinc-500 block text-[10px] uppercase">Current Active Organization</span>
                <span className="text-emerald-400 font-bold text-sm">{activeOrg?.name || "whoRu's Organization"}</span>
              </div>
              <div>
                <span className="text-zinc-500 block text-[10px] uppercase">Organization Identifier</span>
                <span className="text-zinc-400 font-mono text-[11px]">{activeOrg?.id || "091c0897-1732-4649-9f05-ac9cd3302ac9"}</span>
              </div>

              {organizations.length > 1 && (
                <div className="pt-2">
                  <span className="text-zinc-500 block text-[10px] uppercase mb-1.5">Switch Organization Context</span>
                  <div className="flex flex-wrap gap-2">
                    {organizations.map((org) => (
                      <button
                        key={org.id}
                        type="button"
                        onClick={() => setActiveOrg(org)}
                        className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all ${
                          activeOrg?.id === org.id
                            ? "bg-emerald-500/20 text-emerald-400 border border-emerald-500/40"
                            : "bg-zinc-950 text-zinc-400 border border-zinc-800 hover:border-zinc-700"
                        }`}
                      >
                        {org.name}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Right Column — Runtime System Mode & Endpoints */}
        <div className="xl:col-span-6 space-y-6">
          {/* Demonstration Mode Switch */}
          <div className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md space-y-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-300 border-b border-zinc-800 pb-2">
              System Execution Mode
            </h3>
            <div className="flex items-center justify-between gap-4 p-4 rounded-xl bg-zinc-950/80 border border-zinc-800">
              <div className="space-y-1">
                <span className="text-xs font-bold text-zinc-200 block">
                  Demonstration Mode ({isDemoMode ? "Active" : "Disabled"})
                </span>
                <p className="text-[11px] text-zinc-400">
                  {isDemoMode
                    ? "Renders isolated in-memory seed dataset for Apex Storefront."
                    : "Processes live application telemetry & real tenant organization incidents."}
                </p>
              </div>
              <button
                type="button"
                onClick={toggleDemoMode}
                className={`px-4 py-2 rounded-lg text-xs font-bold transition-all shrink-0 ${
                  isDemoMode
                    ? "bg-purple-500 hover:bg-purple-400 text-zinc-950"
                    : "bg-zinc-800 hover:bg-zinc-700 text-zinc-300 border border-zinc-700"
                }`}
              >
                {isDemoMode ? "DISABLE DEMO MODE" : "ENABLE DEMO MODE"}
              </button>
            </div>
          </div>

          {/* API Endpoints & Environment */}
          <div className="p-5 rounded-xl border bg-zinc-900/60 border-zinc-800 backdrop-blur-md space-y-4">
            <h3 className="text-xs font-bold uppercase tracking-wider text-zinc-300 border-b border-zinc-800 pb-2">
              Backend Connection Settings
            </h3>
            <div className="space-y-3">
              <div>
                <span className="text-zinc-500 block text-[10px] uppercase">Base API URL</span>
                <span className="text-cyan-400 font-mono text-[11px]">{apiUrl}</span>
              </div>
              <div>
                <span className="text-zinc-500 block text-[10px] uppercase">Client Environment</span>
                <span className="text-zinc-300">production</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </main>
  );
}
