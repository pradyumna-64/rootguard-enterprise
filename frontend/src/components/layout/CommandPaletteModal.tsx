"use client";

import React, { useEffect, useMemo, useRef } from "react";
import { useRouter } from "next/navigation";
import { useTheme } from "next-themes";
import {
  Dialog,
  DialogContent,
  DialogOverlay,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  useCommandPaletteStore,
  type SearchCategory,
} from "@/stores/command-palette-store";
import { useNotificationStore } from "@/stores/notification-store";
import { NAVIGATION_ITEMS } from "@/constants/navigation";
import { ICONS } from "@/constants/icons";
import { CornerDownLeft } from "lucide-react";

interface SearchItem {
  id: string;
  title: string;
  description: string;
  keywords: string[];
  category: "navigation" | "incidents" | "actions";
  categoryGroup: string;
  icon: keyof typeof ICONS | "sun" | "moon" | "user" | "building" | "keyboard";
  badge?: string;
  href?: string;
  action?: () => void;
}

/**
 * CommandPaletteModal Component - Sprint F3.3
 * 
 * Accessible Enterprise Command Palette and Global Search System.
 * Powered by Radix UI Dialog primitives with combobox/listbox ARIA semantics,
 * deterministic substring matching, keyboard arrow navigation, and Next.js routing.
 */
export function CommandPaletteModal() {
  const router = useRouter();
  const { theme, setTheme } = useTheme();
  const inputRef = useRef<HTMLInputElement>(null);

  const {
    isOpen,
    query,
    category,
    selectedIndex,
    closePalette,
    setQuery,
    setCategory,
    setSelectedIndex,
  } = useCommandPaletteStore();

  // Read-Only consumption of notifications for incident search
  const { notifications } = useNotificationStore();

  const SearchIcon = ICONS.search;
  const ChevronRightIcon = ICONS.chevronRight;

  // Auto-focus search input on palette open
  useEffect(() => {
    if (isOpen) {
      setTimeout(() => {
        inputRef.current?.focus();
      }, 50);
    }
  }, [isOpen]);

  // Build Unified Search Item Registry
  const allSearchItems = useMemo<SearchItem[]>(() => {
    // 1. Navigation Pages
    const navItems: SearchItem[] = NAVIGATION_ITEMS.map((item) => ({
      id: `nav-${item.id}`,
      title: item.title,
      description: `Navigate to ${item.title} page (${item.href})`,
      keywords: ["navigation", "page", item.id, item.title.toLowerCase()],
      category: "navigation",
      categoryGroup: "Navigation Pages",
      icon: item.icon,
      badge: item.badge,
      href: item.href,
    }));

    // 2. Incidents & Telemetry Alerts (READ-ONLY from useNotificationStore)
    const incidentItems: SearchItem[] = notifications.map((notif) => ({
      id: `inc-${notif.id}`,
      title: notif.title,
      description: notif.message,
      keywords: [
        "incident",
        "alert",
        "telemetry",
        notif.severity,
        notif.id,
        notif.title.toLowerCase(),
      ],
      category: "incidents",
      categoryGroup: "Incidents & Telemetry",
      icon: "incidents",
      badge: notif.severity.toUpperCase(),
      href: notif.action_url || "/dashboard/incidents",
    }));

    // 3. Quick System Actions
    const actionItems: SearchItem[] = [
      {
        id: "act-theme-toggle",
        title: `Switch to ${theme === "dark" ? "Light" : "Dark"} Theme`,
        description: "Toggle application appearance mode",
        keywords: ["theme", "toggle", "dark", "light", "mode", "color"],
        category: "actions",
        categoryGroup: "Quick Actions",
        icon: theme === "dark" ? "sun" : "moon",
        badge: "Action",
        action: () => {
          setTheme(theme === "dark" ? "light" : "dark");
        },
      },
      {
        id: "act-profile",
        title: "User Profile Settings",
        description: "View and edit personal user profile",
        keywords: ["profile", "user", "account", "settings", "me"],
        category: "actions",
        categoryGroup: "Quick Actions",
        icon: "user",
        href: "/dashboard/settings/profile",
      },
      {
        id: "act-organization",
        title: "Organization Settings",
        description: "View enterprise organization and team settings",
        keywords: ["organization", "org", "team", "enterprise", "settings"],
        category: "actions",
        categoryGroup: "Quick Actions",
        icon: "building",
        href: "/dashboard/settings/organization",
      },
      {
        id: "act-shortcuts",
        title: "Keyboard Shortcuts Guide",
        description: "Display global keyboard shortcuts placeholder (Ctrl+/)",
        keywords: ["keyboard", "shortcuts", "hotkeys", "guide", "ctrl"],
        category: "actions",
        categoryGroup: "Quick Actions",
        icon: "keyboard",
        badge: "Ctrl+/",
        action: () => {
          // Informational presentation-only action
        },
      },
    ];

    return [...navItems, ...incidentItems, ...actionItems];
  }, [notifications, theme, setTheme]);

  // Filter Search Items based on Query and Category Tab
  const filteredItems = useMemo(() => {
    const trimmedQuery = query.trim().toLowerCase();

    return allSearchItems.filter((item) => {
      // Filter Tab Matching
      if (category !== "all" && item.category !== category) {
        return false;
      }

      // Query Substring Matching
      if (!trimmedQuery) return true;

      const titleMatch = item.title.toLowerCase().includes(trimmedQuery);
      const descMatch = item.description.toLowerCase().includes(trimmedQuery);
      const keywordMatch = item.keywords.some((k) =>
        k.toLowerCase().includes(trimmedQuery)
      );

      return titleMatch || descMatch || keywordMatch;
    });
  }, [allSearchItems, query, category]);

  // Deterministically Group Filtered Results by Category Group
  const groupedResults = useMemo(() => {
    const groups: { [key: string]: SearchItem[] } = {};
    filteredItems.forEach((item) => {
      if (!groups[item.categoryGroup]) {
        groups[item.categoryGroup] = [];
      }
      groups[item.categoryGroup].push(item);
    });
    return groups;
  }, [filteredItems]);

  // Execute selected command item
  const executeItem = (item: SearchItem) => {
    closePalette();
    if (item.action) {
      item.action();
    } else if (item.href) {
      router.push(item.href);
    }
  };

  // Safe selected item resolution
  const safeSelectedIndex =
    filteredItems.length > 0
      ? Math.max(0, Math.min(selectedIndex, filteredItems.length - 1))
      : 0;

  const activeItem = filteredItems[safeSelectedIndex];
  const activeOptionId = activeItem ? `result-option-${activeItem.id}` : undefined;

  // Handle Keyboard Arrow Navigation & Enter Key
  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (filteredItems.length === 0) return;

    if (e.key === "ArrowDown") {
      e.preventDefault();
      const nextIndex = (safeSelectedIndex + 1) % filteredItems.length;
      setSelectedIndex(nextIndex);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      const prevIndex =
        (safeSelectedIndex - 1 + filteredItems.length) % filteredItems.length;
      setSelectedIndex(prevIndex);
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (activeItem) {
        executeItem(activeItem);
      }
    }
  };

  const renderItemIcon = (iconName: SearchItem["icon"]) => {
    if (iconName in ICONS) {
      const IconComponent = ICONS[iconName as keyof typeof ICONS];
      return <IconComponent className="w-4 h-4" />;
    }
    // Fallback Lucide icon representations
    return <SearchIcon className="w-4 h-4" />;
  };

  return (
    <Dialog open={isOpen} onOpenChange={(open) => !open && closePalette()}>
      <DialogOverlay className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0" />

      <DialogContent className="fixed left-[50%] top-[12%] z-50 grid w-[92vw] max-w-2xl translate-x-[-50%] gap-0 border border-zinc-800 bg-zinc-950 p-0 text-zinc-100 shadow-2xl duration-200 rounded-xl overflow-hidden data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0 data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95 outline-none">
        <DialogTitle className="sr-only">
          Global Search Command Palette
        </DialogTitle>

        {/* 1. Header Search Input Bar */}
        <div className="flex items-center px-4 py-3 border-b border-zinc-800 bg-zinc-900/50">
          <SearchIcon
            className="w-4 h-4 text-zinc-400 shrink-0 mr-3"
            aria-hidden="true"
          />
          <input
            ref={inputRef}
            type="text"
            role="combobox"
            aria-expanded="true"
            aria-controls="command-results-list"
            aria-activedescendant={activeOptionId}
            aria-autocomplete="list"
            aria-label="Search infrastructure, incidents, telemetry"
            placeholder="Search infrastructure, incidents, telemetry..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            className="w-full bg-transparent text-sm text-zinc-100 placeholder-zinc-500 outline-none border-none focus:ring-0"
          />
          <kbd className="hidden sm:inline-flex items-center px-1.5 py-0.5 rounded border border-zinc-800 bg-zinc-900 text-[10px] font-mono text-zinc-400 shrink-0 ml-2">
            ESC
          </kbd>
        </div>

        {/* 2. Category Filter Tabs Bar */}
        <div className="flex items-center px-3 py-2 border-b border-zinc-800/80 bg-zinc-900/20 space-x-1">
          {(
            [
              { id: "all", label: "All" },
              { id: "navigation", label: "Navigation" },
              { id: "incidents", label: "Incidents" },
              { id: "actions", label: "Quick Actions" },
            ] as const
          ).map((tab) => {
            const isActive = category === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setCategory(tab.id as SearchCategory)}
                className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors outline-none focus:ring-2 focus:ring-cyan-500 ${
                  isActive
                    ? "bg-cyan-500/15 text-cyan-400 border border-cyan-500/30"
                    : "text-zinc-400 hover:text-zinc-200 hover:bg-white/5"
                }`}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        {/* 3. Listbox Results Container */}
        <div
          id="command-results-list"
          role="listbox"
          aria-label="Command search results"
          className="max-h-[360px] overflow-y-auto p-2 space-y-4"
        >
          {filteredItems.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-10 text-center px-4">
              <span className="text-3xl mb-2 opacity-30">🔍</span>
              <p className="text-xs text-zinc-300 font-medium">
                No results found for &ldquo;<span className="text-cyan-400">{query}</span>&rdquo;
              </p>
              <p className="text-[11px] text-zinc-500 mt-1">
                Try searching for &ldquo;incidents&rdquo;, &ldquo;topology&rdquo;, or &ldquo;theme&rdquo;
              </p>
            </div>
          ) : (
            Object.entries(groupedResults).map(([groupTitle, items]) => (
              <div key={groupTitle} className="space-y-1">
                <div className="px-3 py-1 text-[10px] font-semibold text-zinc-500 uppercase tracking-wider">
                  {groupTitle}
                </div>

                {items.map((item) => {
                  const globalIndex = filteredItems.findIndex(
                    (fi) => fi.id === item.id
                  );
                  const isSelected = globalIndex === safeSelectedIndex;

                  return (
                    <div
                      key={item.id}
                      id={`result-option-${item.id}`}
                      role="option"
                      aria-selected={isSelected}
                      onClick={() => executeItem(item)}
                      onMouseEnter={() => setSelectedIndex(globalIndex)}
                      className={`group flex items-center justify-between px-3 py-2.5 rounded-lg cursor-pointer transition-colors outline-none ${
                        isSelected
                          ? "bg-cyan-500/10 border border-cyan-500/40 text-zinc-100 ring-1 ring-cyan-500/50"
                          : "bg-transparent text-zinc-300 hover:bg-white/5 border border-transparent"
                      }`}
                    >
                      <div className="flex items-center space-x-3 min-w-0 mr-2">
                        <span
                          className={`flex items-center justify-center shrink-0 w-7 h-7 rounded-md border ${
                            isSelected
                              ? "bg-cyan-500/20 border-cyan-500/50 text-cyan-400"
                              : "bg-zinc-900 border-zinc-800 text-zinc-400"
                          }`}
                          aria-hidden="true"
                        >
                          {renderItemIcon(item.icon)}
                        </span>

                        <div className="flex flex-col min-w-0">
                          <span className="text-xs font-medium truncate">
                            {item.title}
                          </span>
                          <span className="text-[11px] text-zinc-500 truncate">
                            {item.description}
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center space-x-2 shrink-0">
                        {item.badge && (
                          <span className="px-1.5 py-0.5 rounded text-[9px] font-semibold font-mono bg-zinc-900 border border-zinc-800 text-zinc-400">
                            {item.badge}
                          </span>
                        )}
                        <ChevronRightIcon
                          className={`w-3.5 h-3.5 ${
                            isSelected ? "text-cyan-400" : "text-zinc-600"
                          }`}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            ))
          )}
        </div>

        {/* 4. Footer Guide */}
        <div className="flex items-center justify-between px-4 py-2 border-t border-zinc-800 bg-zinc-900/40 text-[11px] text-zinc-500">
          <div className="flex items-center space-x-3">
            <span className="flex items-center space-x-1">
              <kbd className="px-1 py-0.5 rounded bg-zinc-900 border border-zinc-800 font-mono text-[9px]">
                ↑
              </kbd>
              <kbd className="px-1 py-0.5 rounded bg-zinc-900 border border-zinc-800 font-mono text-[9px]">
                ↓
              </kbd>
              <span>Navigate</span>
            </span>
            <span className="flex items-center space-x-1">
              <kbd className="px-1 py-0.5 rounded bg-zinc-900 border border-zinc-800 font-mono text-[9px]">
                <CornerDownLeft className="w-2.5 h-2.5 inline" />
              </kbd>
              <span>Select</span>
            </span>
            <span className="flex items-center space-x-1">
              <kbd className="px-1 py-0.5 rounded bg-zinc-900 border border-zinc-800 font-mono text-[9px]">
                ESC
              </kbd>
              <span>Close</span>
            </span>
          </div>

          <span className="font-mono text-[10px] text-zinc-500">
            {filteredItems.length} {filteredItems.length === 1 ? "result" : "results"}
          </span>
        </div>
      </DialogContent>
    </Dialog>
  );
}
