"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth-context";

/**
 * LoginForm Component - Sprint F4.1
 * 
 * Accessible enterprise login form executing authentication via useAuth().
 */
export function LoginForm() {
  const { login } = useAuth();
  const isRegistrationEnabled = process.env.NEXT_PUBLIC_ENABLE_REGISTRATION !== "false";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!email || !password) {
      setError("Please fill in all required fields.");
      return;
    }

    try {
      setIsSubmitting(true);
      await login(email, password);
    } catch (err: unknown) {
      const errorMessage =
        err instanceof Error ? err.message : "Invalid credentials";
      setError(errorMessage);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-4" noValidate>
      {/* Live Error Alert Banner */}
      {error && (
        <div
          role="alert"
          aria-live="assertive"
          className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 text-xs font-medium"
        >
          {error}
        </div>
      )}

      {/* Email Input */}
      <div className="space-y-1.5">
        <label
          htmlFor="login-email"
          className="block text-xs font-medium text-zinc-300"
        >
          Work Email <span className="text-red-400">*</span>
        </label>
        <input
          id="login-email"
          name="email"
          type="email"
          required
          aria-required="true"
          aria-invalid={!!error}
          aria-describedby={error ? "login-error" : undefined}
          autoComplete="email"
          placeholder="admin@rootguard.io"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className="w-full px-3 py-2 rounded-lg bg-white/5 border border-zinc-800 text-zinc-100 text-sm placeholder-zinc-500 outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 transition-colors"
        />
      </div>

      {/* Password Input */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between">
          <label
            htmlFor="login-password"
            className="block text-xs font-medium text-zinc-300"
          >
            Password <span className="text-red-400">*</span>
          </label>
        </div>
        <input
          id="login-password"
          name="password"
          type="password"
          required
          aria-required="true"
          aria-invalid={!!error}
          autoComplete="current-password"
          placeholder="••••••••"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          className="w-full px-3 py-2 rounded-lg bg-white/5 border border-zinc-800 text-zinc-100 text-sm placeholder-zinc-500 outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 transition-colors"
        />
      </div>

      {/* Submit Button */}
      <button
        type="submit"
        disabled={isSubmitting}
        className="w-full py-2.5 px-4 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-zinc-950 font-semibold text-sm transition-colors outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer shadow-lg shadow-cyan-500/20"
      >
        {isSubmitting ? (
          <div className="flex items-center justify-center space-x-2">
            <div className="w-4 h-4 border-2 border-zinc-950 border-t-transparent rounded-full animate-spin" />
            <span>Signing in...</span>
          </div>
        ) : (
          <span>Sign In</span>
        )}
      </button>

      {/* Registration Link (hidden when NEXT_PUBLIC_ENABLE_REGISTRATION=false) */}
      {isRegistrationEnabled ? (
        <div className="text-center pt-2 text-xs text-zinc-400">
          <span>Don&apos;t have an account? </span>
          <Link
            href="/register"
            className="font-medium text-cyan-400 hover:underline outline-none focus:ring-1 focus:ring-cyan-500 rounded"
          >
            Create one now
          </Link>
        </div>
      ) : (
        <div className="text-center pt-2 text-xs text-zinc-500">
          Public registration is disabled for this demonstration environment.
        </div>
      )}
    </form>
  );
}
