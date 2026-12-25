"use client";

import { useEffect } from "react";
import { webSocketService } from "@/services/websocket-service";
import { useNotificationStore } from "@/stores/notification-store";

/**
 * useRealtimeNotifications - Sprint F3.2 Custom React Hook
 * 
 * Subscribes component consumers to the webSocketService on mount
 * and unsubscribes on unmount. Multiple hook mounts share the underlying
 * reference-counted singleton WebSocket connection.
 */
export function useRealtimeNotifications() {
  const connectionStatus = useNotificationStore(
    (state) => state.connectionStatus
  );

  useEffect(() => {
    webSocketService.subscribe();
    return () => {
      webSocketService.unsubscribe();
    };
  }, []);

  return { connectionStatus };
}
