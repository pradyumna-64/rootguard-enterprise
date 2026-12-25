"use client";

import React, { useState, useEffect } from "react";
import Link from "next/link";
import { useTheme } from "next-themes";
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuShortcut,
} from "@/components/ui/dropdown-menu";
import { ICONS } from "@/constants/icons";
import { useAuth } from "@/lib/auth-context";

/**
 * Helper utility to derive 2-letter uppercase initials from full name or email.
 */
function getInitials(name?: string | null, email?: string | null): string {
  if (name && name.trim().length > 0) {
    const parts = name.trim().split(/\s+/);
    if (parts.length >= 2) {
      return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
    }
    return parts[0].slice(0, 2).toUpperCase();
  }
  if (email && email.trim().length >= 2) {
    return email.slice(0, 2).toUpperCase();
  }
  return "RG";
}

/**
 * UserMenuDropdown Component - Sprint F4.1 Integration
 * 
 * Renders the user account avatar button and Radix UI dropdown menu,
 * dynamically bound to useAuth() context identity and active organization.
 * 
 * Features:
 * - Avatar trigger with dynamic user initials and accessible aria attributes
 * - Dynamic identity header (user.full_name, user.email, activeOrg.name)
 * - Exactly 7 menu options:
 *   1. Profile (/dashboard/settings/profile)
 *   2. Organization (/dashboard/settings/organization)
 *   3. Preferences (/dashboard/settings/preferences)
 *   4. Theme Toggle (Consumes SAME next-themes useTheme() state as ThemeToggle.tsx)
 *   5. Keyboard Shortcuts (Disabled informational placeholder displaying "Ctrl+/")
 *   6. Help & Support (Presentation-only placeholder without invented URLs)
 *   7. Logout (Triggers useAuth().logout())
 */
export function UserMenuDropdown() {
  const [mounted, setMounted] = useState(false);
  const { theme, setTheme, resolvedTheme } = useTheme();
  const { user, activeOrg, logout } = useAuth();

  useEffect(() => {
    setMounted(true);
  }, []);

  const currentTheme = resolvedTheme || theme || "dark";
  const isDark = currentTheme === "dark";

  const toggleTheme = () => {
    setTheme(isDark ? "light" : "dark");
  };

  const SunIcon = ICONS.sun;
  const MoonIcon = ICONS.moon;
  const UserIcon = ICONS.user;
  const SettingsIcon = ICONS.settings;
  const HelpIcon = ICONS.help;
  const LogoutIcon = ICONS.logout;

  const initials = getInitials(user?.full_name, user?.email);
  const displayName = user?.full_name || "Enterprise User";
  const displayEmail = user?.email || "admin@rootguard.io";

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          aria-label={`User Account Menu (${displayName})`}
          className="relative inline-flex items-center justify-center w-8 h-8 md:w-9 md:h-9 rounded-lg bg-cyan-500/10 border border-cyan-500/30 text-cyan-400 font-bold text-xs md:text-sm hover:bg-cyan-500/20 hover:border-cyan-500/50 transition-colors outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 select-none shrink-0"
        >
          <span>{initials}</span>
        </button>
      </DropdownMenuTrigger>

      <DropdownMenuContent
        align="end"
        sideOffset={8}
        className="w-56 bg-zinc-900 border-zinc-800 text-zinc-100 shadow-xl"
      >
        {/* User Identity Header */}
        <DropdownMenuLabel className="font-normal p-2">
          <div className="flex flex-col space-y-1">
            <p className="text-sm font-semibold leading-none text-zinc-100 truncate">
              {displayName}
            </p>
            <p className="text-xs leading-none text-zinc-400 font-mono truncate">
              {displayEmail}
            </p>
            {activeOrg && (
              <p className="text-[10px] uppercase tracking-wider font-mono text-cyan-400/80 pt-1 truncate">
                {activeOrg.name}
              </p>
            )}
          </div>
        </DropdownMenuLabel>

        <DropdownMenuSeparator className="bg-zinc-800" />

        {/* Option 1: Profile */}
        <DropdownMenuItem asChild className="cursor-pointer focus:bg-white/10 focus:text-zinc-100">
          <Link href="/dashboard/settings/profile" className="flex items-center space-x-2">
            <UserIcon className="w-4 h-4 text-zinc-400" />
            <span>Profile</span>
          </Link>
        </DropdownMenuItem>

        {/* Option 2: Organization */}
        <DropdownMenuItem asChild className="cursor-pointer focus:bg-white/10 focus:text-zinc-100">
          <Link href="/dashboard/settings/organization" className="flex items-center space-x-2">
            <SettingsIcon className="w-4 h-4 text-zinc-400" />
            <span>Organization</span>
          </Link>
        </DropdownMenuItem>

        {/* Option 3: Preferences */}
        <DropdownMenuItem asChild className="cursor-pointer focus:bg-white/10 focus:text-zinc-100">
          <Link href="/dashboard/settings/preferences" className="flex items-center space-x-2">
            <SettingsIcon className="w-4 h-4 text-zinc-400" />
            <span>Preferences</span>
          </Link>
        </DropdownMenuItem>

        <DropdownMenuSeparator className="bg-zinc-800" />

        {/* Option 4: Theme Toggle (Consumes SAME next-themes useTheme() state) */}
        <DropdownMenuItem
          onClick={toggleTheme}
          className="cursor-pointer focus:bg-white/10 focus:text-zinc-100 flex items-center justify-between"
        >
          <div className="flex items-center space-x-2">
            {mounted && isDark ? (
              <SunIcon className="w-4 h-4 text-zinc-400" />
            ) : (
              <MoonIcon className="w-4 h-4 text-zinc-400" />
            )}
            <span>{mounted && isDark ? "Light Mode" : "Dark Mode"}</span>
          </div>
          <span className="text-[10px] uppercase tracking-wider font-mono text-zinc-500">
            {mounted ? (isDark ? "Dark" : "Light") : ""}
          </span>
        </DropdownMenuItem>

        {/* Option 5: Keyboard Shortcuts (Disabled Informational Placeholder) */}
        <DropdownMenuItem disabled className="opacity-50 cursor-not-allowed flex items-center justify-between">
          <div className="flex items-center space-x-2">
            <span className="w-4 h-4 text-zinc-400 flex items-center justify-center font-mono text-xs">⌘</span>
            <span>Keyboard Shortcuts</span>
          </div>
          <DropdownMenuShortcut className="text-zinc-500 text-xs">Ctrl+/</DropdownMenuShortcut>
        </DropdownMenuItem>

        {/* Option 6: Help & Support (Presentation-Only Placeholder) */}
        <DropdownMenuItem className="cursor-pointer focus:bg-white/10 focus:text-zinc-100 flex items-center space-x-2">
          <HelpIcon className="w-4 h-4 text-zinc-400" />
          <span>Help & Support</span>
        </DropdownMenuItem>

        <DropdownMenuSeparator className="bg-zinc-800" />

        {/* Option 7: Logout (Invokes useAuth().logout()) */}
        <DropdownMenuItem
          onClick={() => logout()}
          className="cursor-pointer text-red-400 focus:bg-red-500/10 focus:text-red-300 flex items-center space-x-2"
        >
          <LogoutIcon className="w-4 h-4" />
          <span>Log out</span>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
