"use client";

import React, { useEffect } from "react";
import { useEventStreamStore } from "@/stores/event-stream-store";
import { eventStreamService } from "@/services/event-stream-service";
import { useAuth } from "@/lib/auth-context";

export interface EventStreamStatusBadgeProps {
  className?: string;
}

export function EventStreamStatusBadge({ className = "" }: EventStreamStatusBadgeProps) {
  const { streamState } = useEventStreamStore();
  const { activeOrg } = useAuth();

  useEffect(() => {
    eventStreamService.subscribe(activeOrg?.id);
    return () => {
      eventStreamService.unsubscribe();
    };
  }, []);

  useEffect(() => {
    if (activeOrg?.id) {
      eventStreamService.switchOrganization(activeOrg.id);
    }
  }, [activeOrg?.id]);

  if (streamState === "LIVE_STREAM") {
    return (
      <span
        className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-mono font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/30 ${className}`}
        title="Real-time Server-Sent Events stream connected (Authorization Bearer header)"
      >
        <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
        LIVE STREAM
      </span>
    );
  }

  if (streamState === "RECONNECTING") {
    return (
      <span
        className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-mono font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/30 ${className}`}
        title="Reconnecting SSE event stream (exponential backoff active)"
      >
        <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-ping" />
        RECONNECTING
      </span>
    );
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-mono font-semibold bg-cyan-500/10 text-cyan-400 border border-cyan-500/30 ${className}`}
      title="SSE Stream offline. Periodic 15s REST polling fallback active."
    >
      <span className="w-1.5 h-1.5 rounded-full bg-cyan-400" />
      OFFLINE / POLLING FALLBACK
    </span>
  );
}
