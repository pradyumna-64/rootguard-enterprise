"use client";

import React, { useEffect } from "react";
import Link from "next/link";
import { useRouter, usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { OrganizationSwitcher } from "@/components/OrganizationSwitcher";
import {
  Shield,
  LayoutDashboard,
  Building2,
  FolderGit2,
  GitBranch,
  User,
  LogOut,
  Lock,
  ChevronRight,
} from "lucide-react";

export default function DashboardLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const { user, loading, logout, activeOrg } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!loading && !user) {
      router.push("/login");
    }
  }, [user, loading, router]);

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-background">
        <div className="flex items-center gap-2 text-muted-foreground">
          <div className="h-4 w-4 animate-spin rounded-full border-2 border-primary border-t-transparent" />
          Authenticating session...
        </div>
      </div>
    );
  }

  if (!user) {
    return null;
  }

  return (
    <div className="flex min-h-screen flex-col bg-background">
      {/* Top Header Navigation */}
      <header className="sticky top-0 z-40 flex h-16 items-center justify-between border-b border-border bg-card px-6 shadow-sm">
        <div className="flex items-center gap-6">
          <Link href="/dashboard" className="flex items-center gap-2 font-bold text-lg text-foreground">
            <Shield className="h-6 w-6 text-primary" />
            <span>RootGuard</span>
          </Link>
          <div className="h-4 w-px bg-border" />
          <OrganizationSwitcher />

          {/* Breadcrumb Hierarchy */}
          <div className="hidden lg:flex items-center gap-1.5 text-xs text-muted-foreground">
            <span>{activeOrg?.name || "Workspace"}</span>
            <ChevronRight className="h-3 w-3" />
            <span>Projects</span>
            {pathname === "/dashboard/flow-studio" && (
              <>
                <ChevronRight className="h-3 w-3" />
                <span className="text-foreground font-semibold">Business Flow Studio</span>
              </>
            )}
          </div>
        </div>

        <div className="flex items-center gap-4">
          <span className="text-sm font-medium text-muted-foreground">
            {user.full_name}
          </span>
          <button
            onClick={() => logout()}
            className="flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium text-destructive hover:bg-destructive/10 transition"
          >
            <LogOut className="h-3.5 w-3.5" />
            Logout
          </button>
        </div>
      </header>

      <div className="flex flex-1">
        {/* Left Navigation Sidebar */}
        <aside className="w-64 border-r border-border bg-card p-4 space-y-4 hidden md:block">
          <div className="space-y-1">
            <div className="px-3 py-1 text-xs font-semibold uppercase text-muted-foreground">
              Workspace & Projects
            </div>

            <Link
              href="/dashboard"
              className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                pathname === "/dashboard"
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:bg-accent hover:text-foreground"
              }`}
            >
              <LayoutDashboard className="h-4 w-4" />
              Overview
            </Link>

            {/* Hierarchical Project & Flow Studio Navigation */}
            <div className="pl-3 space-y-1 border-l-2 border-border/60 ml-3 my-1">
              <Link
                href="/dashboard/flow-studio"
                className={`flex items-center gap-2 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  pathname === "/dashboard/flow-studio"
                    ? "bg-primary/10 text-primary font-semibold"
                    : "text-muted-foreground hover:bg-accent hover:text-foreground"
                }`}
              >
                <GitBranch className="h-3.5 w-3.5" />
                Business Flow Studio
              </Link>
            </div>

            <Link
              href="/dashboard/profile"
              className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                pathname === "/dashboard/profile"
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:bg-accent hover:text-foreground"
              }`}
            >
              <Building2 className="h-4 w-4" />
              Organizations
            </Link>

            <Link
              href="/dashboard/profile"
              className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                pathname === "/dashboard/profile"
                  ? "text-muted-foreground"
                  : "text-muted-foreground hover:bg-accent hover:text-foreground"
              }`}
            >
              <User className="h-4 w-4" />
              Profile & Access
            </Link>
          </div>

          {/* Module Prepared Navigation Placeholders */}
          <div className="space-y-1 pt-2 border-t border-border">
            <div className="px-3 py-1 text-xs font-semibold uppercase text-muted-foreground">
              Future Modules
            </div>

            <Link
              href="/dashboard/telemetry"
              className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                pathname === "/dashboard/telemetry"
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:bg-accent hover:text-foreground"
              }`}
            >
              <FolderGit2 className="h-4 w-4" />
              Telemetry Stream
            </Link>

            {/* Incidents Placeholder */}
            <div className="flex items-center justify-between rounded-lg px-3 py-2 text-sm font-medium text-muted-foreground/60 bg-accent/30 cursor-not-allowed">
              <div className="flex items-center gap-2.5">
                <Shield className="h-4 w-4 text-muted-foreground/40" />
                <span>Incident Intelligence</span>
              </div>
              <span className="flex items-center gap-1 rounded bg-secondary px-1.5 py-0.5 text-[10px] font-semibold text-muted-foreground">
                <Lock className="h-2.5 w-2.5" />
                Sprint 5
              </span>
            </div>
          </div>
        </aside>

        {/* Main Content Area */}
        <main className="flex-1 p-8">{children}</main>
      </div>
    </div>
  );
}
