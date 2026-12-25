"use client";

import React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  useNotificationStore,
  type NotificationDTO,
  type NotificationFilter,
} from "@/stores/notification-store";
import { ICONS } from "@/constants/icons";
import { CheckCheck } from "lucide-react";

/**
 * NotificationPanel Component - Sprint F3.1
 * 
 * Renders the notification center popover panel content.
 * 
 * Features:
 * - Header title with unread badge count summary and disabled "Mark all as read" button when unreadCount === 0.
 * - Severity filter tabs ("All", "Unread", "Critical") operating as pure non-mutating view projections.
 * - Notification cards displaying severity color indicators, titles, messages, relative timestamps, and unread dots.
 * - Selection handling: Marks item as read and navigates to `action_url` if non-null.
 * - Accessible popover surface with `role="dialog"` and `aria-label="Notification Center"`.
 */
export function NotificationPanel() {
  const router = useRouter();
  const {
    notifications,
    filter,
    unreadCount,
    setFilter,
    markAsRead,
    markAllAsRead,
  } = useNotificationStore();

  const ChevronRightIcon = ICONS.chevronRight;

  // Pure View Filter Projections (Non-Mutating)
  const filteredNotifications = notifications.filter((item) => {
    if (filter === "unread") return !item.read;
    if (filter === "critical") return item.severity === "critical";
    return true;
  });

  const handleItemClick = (item: NotificationDTO) => {
    markAsRead(item.id);
    if (item.action_url) {
      router.push(item.action_url);
    }
  };

  const getSeverityBadge = (severity: NotificationDTO["severity"]) => {
    switch (severity) {
      case "critical":
        return {
          bg: "bg-red-500/10",
          border: "border-red-500/30",
          text: "text-red-400",
          dot: "bg-red-500",
          label: "Critical",
        };
      case "warning":
        return {
          bg: "bg-amber-500/10",
          border: "border-amber-500/30",
          text: "text-amber-400",
          dot: "bg-amber-500",
          label: "Warning",
        };
      case "info":
      default:
        return {
          bg: "bg-cyan-500/10",
          border: "border-cyan-500/30",
          text: "text-cyan-400",
          dot: "bg-cyan-500",
          label: "Info",
        };
    }
  };

  return (
    <div
      role="dialog"
      aria-label="Notification Center"
      className="flex flex-col w-[320px] sm:w-[360px] bg-zinc-950 border border-zinc-800 rounded-xl text-zinc-100 shadow-2xl overflow-hidden"
    >
      {/* Panel Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-zinc-800 bg-zinc-900/50">
        <div className="flex items-center space-x-2">
          <h3 className="text-sm font-semibold text-zinc-100">Notifications</h3>
          {unreadCount > 0 && (
            <span className="px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-cyan-500/20 text-cyan-400 border border-cyan-500/30 font-mono">
              {unreadCount} unread
            </span>
          )}
        </div>

        {/* Mark All as Read Control */}
        <button
          type="button"
          onClick={markAllAsRead}
          disabled={unreadCount === 0}
          className="inline-flex items-center space-x-1 text-xs font-medium text-cyan-400 hover:text-cyan-300 disabled:opacity-40 disabled:cursor-not-allowed disabled:pointer-events-none transition-colors outline-none focus:ring-2 focus:ring-cyan-500 rounded px-1.5 py-0.5"
          title="Mark all notifications as read"
        >
          <CheckCheck className="w-3.5 h-3.5" />
          <span>Mark all read</span>
        </button>
      </div>

      {/* Filter Tabs Bar */}
      <div className="flex items-center px-3 py-2 border-b border-zinc-800/80 bg-zinc-900/20 space-x-1">
        {(["all", "unread", "critical"] as NotificationFilter[]).map(
          (filterType) => {
            const isActive = filter === filterType;
            return (
              <button
                key={filterType}
                type="button"
                onClick={() => setFilter(filterType)}
                className={`px-2.5 py-1 rounded-md text-xs font-medium capitalize transition-colors outline-none focus:ring-2 focus:ring-cyan-500 ${
                  isActive
                    ? "bg-cyan-500/15 text-cyan-400 border border-cyan-500/30"
                    : "text-zinc-400 hover:text-zinc-200 hover:bg-white/5"
                }`}
              >
                {filterType}
              </button>
            );
          }
        )}
      </div>

      {/* Scrollable Notification List */}
      <div className="max-h-[320px] overflow-y-auto p-2 space-y-1 divide-y divide-zinc-900">
        {filteredNotifications.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-8 text-center px-4">
            <span className="text-2xl mb-1 opacity-40">🔔</span>
            <p className="text-xs text-zinc-400 font-medium">
              No unread alerts
            </p>
          </div>
        ) : (
          filteredNotifications.map((item) => {
            const severityStyle = getSeverityBadge(item.severity);

            return (
              <div
                key={item.id}
                onClick={() => handleItemClick(item)}
                className={`group relative flex flex-col p-3 rounded-lg cursor-pointer transition-colors outline-none focus:ring-2 focus:ring-cyan-500 ${
                  item.read ? "bg-transparent hover:bg-white/5" : "bg-white/[0.03] hover:bg-white/[0.07]"
                }`}
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    handleItemClick(item);
                  }
                }}
              >
                {/* Header Row: Severity Dot, Title & Timestamp */}
                <div className="flex items-start justify-between space-x-2">
                  <div className="flex items-center space-x-2 min-w-0">
                    {/* Severity Dot Indicator */}
                    <span
                      className={`w-2 h-2 rounded-full shrink-0 ${severityStyle.dot}`}
                      aria-hidden="true"
                    />

                    {/* Notification Title */}
                    <h4
                      className={`text-xs font-semibold truncate ${
                        item.read ? "text-zinc-300 font-normal" : "text-zinc-100"
                      }`}
                    >
                      {item.title}
                    </h4>
                  </div>

                  {/* Relative Timestamp */}
                  <span className="text-[10px] text-zinc-500 font-mono shrink-0">
                    {item.timestamp}
                  </span>
                </div>

                {/* Message Body */}
                <p className="text-[11px] text-zinc-400 mt-1 line-clamp-2 leading-relaxed pl-4">
                  {item.message}
                </p>

                {/* Footer Meta Row */}
                <div className="flex items-center justify-between mt-2 pl-4">
                  <span
                    className={`inline-flex items-center px-1.5 py-0.5 rounded text-[9px] font-semibold border ${severityStyle.bg} ${severityStyle.border} ${severityStyle.text}`}
                  >
                    {severityStyle.label}
                  </span>

                  {item.action_url && (
                    <span className="inline-flex items-center space-x-0.5 text-[10px] font-medium text-cyan-400 group-hover:underline">
                      <span>View details</span>
                      <ChevronRightIcon className="w-3 h-3" />
                    </span>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Panel Footer */}
      <div className="px-4 py-2.5 border-t border-zinc-800 bg-zinc-900/40 text-center">
        <Link
          href="/dashboard/telemetry"
          className="text-xs font-medium text-zinc-400 hover:text-cyan-400 transition-colors inline-flex items-center space-x-1 outline-none focus:ring-2 focus:ring-cyan-500 rounded"
        >
          <span>View all telemetry activity</span>
          <ChevronRightIcon className="w-3.5 h-3.5" />
        </Link>
      </div>
    </div>
  );
}
