"use client";

import React, { useMemo } from "react";
import { Popover, PopoverTrigger, PopoverContent } from "@/components/ui/popover";
import { NotificationPanel } from "./NotificationPanel";
import { useNotificationStore } from "@/stores/notification-store";
import { useRealtimeNotifications } from "@/hooks/useRealtimeNotifications";
import { ICONS } from "@/constants/icons";
import { COLORS } from "@/styles/colors";

/**
 * NotificationTrigger Component - Sprint F3.2 Integration
 * 
 * Renders the topbar header bell icon button with an unread notification count badge,
 * Radix Popover container surface, realtime WebSocket subscriber hook, and a single
 * aria-live screen-reader announcement region.
 * 
 * Badge Formatting Rules:
 * - 0 unread: Hidden
 * - 1-99 unread: Exact count (e.g. "2")
 * - 100+ unread: "99+"
 */
export function NotificationTrigger() {
  const { unreadCount, notifications } = useNotificationStore();
  const { connectionStatus } = useRealtimeNotifications();

  const BellIcon = ICONS.bell;

  // Format badge text
  const badgeLabel = unreadCount > 99 ? "99+" : String(unreadCount);
  const ariaLabel =
    unreadCount > 0
      ? `Notifications (${unreadCount} unread)`
      : "Notifications";

  // Derive latest unread critical/warning alert for aria-live announcement
  const latestAlertAnnouncement = useMemo(() => {
    const latest = notifications.find(
      (n) => !n.read && (n.severity === "critical" || n.severity === "warning")
    );
    if (!latest) return "";
    return `New ${latest.severity} notification: ${latest.title}`;
  }, [notifications]);

  return (
    <>
      {/* Single ARIA Live Region for Realtime Screen-Reader Alerts */}
      <div
        aria-live="polite"
        aria-atomic="true"
        className="sr-only"
        data-testid="notification-live-region"
      >
        {latestAlertAnnouncement}
      </div>

      <Popover>
        <PopoverTrigger asChild>
          <button
            type="button"
            aria-label={ariaLabel}
            data-connection-status={connectionStatus}
            className="relative inline-flex items-center justify-center w-8 h-8 md:w-9 md:h-9 rounded-lg bg-white/5 border border-zinc-800 hover:border-zinc-700 hover:bg-white/10 transition-colors outline-none focus:ring-2 focus:ring-cyan-500 focus:ring-offset-1 focus:ring-offset-zinc-950 select-none shrink-0 cursor-pointer"
            style={{ borderColor: COLORS.border.dark }}
          >
            {/* Bell Icon */}
            <span
              className="flex items-center justify-center shrink-0 w-4 h-4 text-zinc-400"
              aria-hidden="true"
            >
              <BellIcon className="w-4 h-4" />
            </span>

            {/* Unread Count Badge */}
            {unreadCount > 0 && (
              <span className="absolute -top-1 -right-1 flex items-center justify-center min-w-[18px] h-[18px] px-1 rounded-full bg-cyan-500 text-zinc-950 font-bold text-[10px] leading-none shadow-md shadow-cyan-500/30 border border-zinc-950 select-none font-mono">
                <span>{badgeLabel}</span>
                <span className="sr-only">
                  {unreadCount} unread {unreadCount === 1 ? "notification" : "notifications"}
                </span>
              </span>
            )}
          </button>
        </PopoverTrigger>

        <PopoverContent
          align="end"
          sideOffset={8}
          className="p-0 border-none bg-transparent shadow-none w-auto"
        >
          <NotificationPanel />
        </PopoverContent>
      </Popover>
    </>
  );
}
