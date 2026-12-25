"use client";

import React, { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";

export interface AuthGuardProps {
  children: React.ReactNode;
}

/**
 * AuthGuard Component - Sprint F4.1
 * 
 * Enforces client-side route protection boundaries consuming useAuth() session state.
 * 
 * Routing Rules:
 * - /dashboard/* + unauthenticated -> redirect to /login
 * - /login or /register + authenticated -> redirect to /dashboard
 * - loading === true -> render accessible loading skeleton
 */
export function AuthGuard({ children }: AuthGuardProps) {
  const { user, accessToken, loading } = useAuth();
  const pathname = usePathname();
  const router = useRouter();

  useEffect(() => {
    if (loading) return;

    const isAuthenticated = !!user || !!accessToken;
    const isAuthPage = pathname === "/login" || pathname === "/register";
    const isProtectedDashboardPage = pathname.startsWith("/dashboard");

    if (!isAuthenticated && isProtectedDashboardPage) {
      router.push("/login");
    } else if (isAuthenticated && isAuthPage) {
      router.push("/dashboard");
    }
  }, [user, accessToken, loading, pathname, router]);

  // Loading Skeleton View during initial session check
  if (loading) {
    return (
      <div
        role="status"
        aria-label="Checking authentication status"
        className="flex items-center justify-center min-h-screen bg-zinc-950 text-zinc-400"
      >
        <div className="flex flex-col items-center space-y-3">
          <div className="w-8 h-8 border-2 border-cyan-500 border-t-transparent rounded-full animate-spin" />
          <span className="text-xs font-mono text-zinc-500">
            Initializing Session...
          </span>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
