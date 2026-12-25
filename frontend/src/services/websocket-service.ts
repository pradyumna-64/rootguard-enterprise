import { getWsBaseUrl } from "@/config/api";
import {
  useNotificationStore,
  type NotificationDTO,
} from "@/stores/notification-store";

const MAX_SEEN_IDS = 500;
const MAX_RECONNECT_ATTEMPTS = 5;

/**
 * WebSocketService - Sprint F3.2 Native Singleton Service
 * 
 * Manages native browser WebSocket connections for realtime notification events.
 * 
 * Features:
 * - Singleton pattern with subscriber reference counting (subscriberCount).
 * - Intentional disconnect flag lifecycle (subscribe resets to false, unsubscribe sets to true at count 0).
 * - Max 5 attempts exponential backoff reconnection scheduled exclusively in onclose.
 * - Bounded deduplication engine (max 500 IDs).
 * - 6-stage validation pipeline for incoming JSON messages.
 * - 100% Next.js SSR-safe browser API guards.
 */
class WebSocketService {
  private socket: WebSocket | null = null;
  private subscriberCount = 0;
  private isIntentionalDisconnect = false;
  private reconnectAttempts = 0;
  private reconnectTimer: NodeJS.Timeout | null = null;
  private seenIds = new Set<string>();
  private seenQueue: string[] = [];

  /**
   * Subscribe a component consumer to the realtime WebSocket stream.
   * Increments reference count and connects if this is the first active consumer.
   */
  public subscribe(): void {
    if (typeof window === "undefined") return;

    this.subscriberCount++;

    if (this.subscriberCount === 1) {
      this.isIntentionalDisconnect = false;
      this.reconnectAttempts = 0;
      this.connect();
    }
  }

  /**
   * Unsubscribe a component consumer.
   * Decrements reference count and closes the socket cleanly if count reaches 0.
   */
  public unsubscribe(): void {
    if (typeof window === "undefined") return;

    if (this.subscriberCount > 0) {
      this.subscriberCount--;
    }

    if (this.subscriberCount === 0) {
      this.isIntentionalDisconnect = true;
      this.clearReconnectionTimer();
      this.closeSocket();
      useNotificationStore.getState().setConnectionStatus("disconnected");
    }
  }

  /**
   * Explicitly disconnect the WebSocket service.
   */
  public disconnect(): void {
    this.subscriberCount = 0;
    this.isIntentionalDisconnect = true;
    this.clearReconnectionTimer();
    this.closeSocket();
    useNotificationStore.getState().setConnectionStatus("disconnected");
  }

  /**
   * Clear deduplication history.
   */
  public resetDeduplication(): void {
    this.seenIds.clear();
    this.seenQueue = [];
  }

  /**
   * Establish WebSocket connection.
   */
  private connect(): void {
    if (typeof window === "undefined" || typeof WebSocket === "undefined") {
      return;
    }

    // Backend notifications WebSocket is not enabled in this deployment; rely on supported HTTP polling
    const isWsEnabled = process.env.NEXT_PUBLIC_ENABLE_WS === "true";
    if (!isWsEnabled) {
      useNotificationStore.getState().setConnectionStatus("disconnected");
      return;
    }

    // Do not reconnect if already open or connecting
    if (
      this.socket &&
      (this.socket.readyState === WebSocket.OPEN ||
        this.socket.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    this.clearReconnectionTimer();

    try {
      const url = `${getWsBaseUrl()}/notifications`;
      useNotificationStore.getState().setConnectionStatus("connecting");

      this.socket = new WebSocket(url);

      this.socket.onopen = this.handleOpen.bind(this);
      this.socket.onmessage = this.handleMessage.bind(this);
      this.socket.onerror = this.handleError.bind(this);
      this.socket.onclose = this.handleClose.bind(this);
    } catch (err) {
      console.error("[WebSocketService] Failed to instantiate WebSocket:", err);
      useNotificationStore.getState().setConnectionStatus("error");
      this.scheduleReconnect();
    }
  }

  /**
   * Socket onopen handler.
   */
  private handleOpen(): void {
    this.reconnectAttempts = 0;
    useNotificationStore.getState().setConnectionStatus("connected");
  }

  /**
   * Socket onerror handler.
   * Updates status to error, but MUST NOT schedule a reconnection timer directly.
   */
  private handleError(_event: Event): void {
    console.error("[WebSocketService] Socket error encountered");
    useNotificationStore.getState().setConnectionStatus("error");
  }

  /**
   * Socket onclose handler.
   * Single designated location for evaluating unexpected closure and backoff reconnect.
   */
  private handleClose(_event: CloseEvent): void {
    this.socket = null;

    if (this.isIntentionalDisconnect) {
      useNotificationStore.getState().setConnectionStatus("disconnected");
      return;
    }

    // Unexpected closure -> schedule backoff reconnect
    this.scheduleReconnect();
  }

  /**
   * Schedules backoff reconnection up to MAX_RECONNECT_ATTEMPTS (5).
   */
  private scheduleReconnect(): void {
    if (this.isIntentionalDisconnect || this.subscriberCount === 0) {
      useNotificationStore.getState().setConnectionStatus("disconnected");
      return;
    }

    if (this.reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
      console.warn(
        `[WebSocketService] Max reconnection attempts (${MAX_RECONNECT_ATTEMPTS}) reached. Halting reconnect.`
      );
      useNotificationStore.getState().setConnectionStatus("error");
      return;
    }

    this.reconnectAttempts++;
    useNotificationStore.getState().setConnectionStatus("reconnecting");

    // Exponential backoff: 1s, 2s, 4s, 8s, 16s (max 30s) + random jitter
    const baseDelay = Math.min(
      1000 * Math.pow(2, this.reconnectAttempts - 1),
      30000
    );
    const jitter = Math.random() * 500;
    const delay = baseDelay + jitter;

    this.clearReconnectionTimer();

    this.reconnectTimer = setTimeout(() => {
      if (!this.isIntentionalDisconnect && this.subscriberCount > 0) {
        this.connect();
      }
    }, delay);
  }

  /**
   * 6-Stage Validation Pipeline for incoming WebSocket messages.
   */
  private handleMessage(event: MessageEvent): void {
    try {
      // Stage 1: JSON Syntax Validation
      const rawData = typeof event.data === "string" ? event.data : "";
      if (!rawData) return;
      const payload = JSON.parse(rawData);

      // Stage 2: Envelope Validation
      if (
        !payload ||
        typeof payload !== "object" ||
        payload.event !== "notification" ||
        !payload.data ||
        typeof payload.data !== "object"
      ) {
        return;
      }

      const data = payload.data;

      // Stage 3: NotificationDTO Schema Validation
      if (
        !data.id ||
        typeof data.id !== "string" ||
        !data.title ||
        typeof data.title !== "string" ||
        !["info", "warning", "critical"].includes(data.severity)
      ) {
        return;
      }

      // Stage 4: Deduplication Check
      if (this.seenIds.has(data.id)) {
        return;
      }

      // Stage 5: Bounded Memory Maintenance (Max 500)
      if (this.seenIds.size >= MAX_SEEN_IDS) {
        const oldestId = this.seenQueue.shift();
        if (oldestId) {
          this.seenIds.delete(oldestId);
        }
      }
      this.seenIds.add(data.id);
      this.seenQueue.push(data.id);

      // Stage 6: Map to NotificationDTO & Push to Store
      const notification: NotificationDTO = {
        id: data.id,
        title: data.title,
        message: typeof data.message === "string" ? data.message : "",
        severity: data.severity as NotificationDTO["severity"],
        timestamp:
          typeof data.timestamp === "string" && data.timestamp.trim() !== ""
            ? data.timestamp
            : "Just now",
        read: false,
        action_url:
          typeof data.action_url === "string" ? data.action_url : null,
      };

      useNotificationStore.getState().addNotification(notification);
    } catch (err) {
      // Malformed JSON dropped silently without crashing app
      console.warn("[WebSocketService] Failed to parse WebSocket message:", err);
    }
  }

  /**
   * Helper to clear pending reconnection timers.
   */
  private clearReconnectionTimer(): void {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  /**
   * Helper to close active socket cleanly.
   */
  private closeSocket(): void {
    if (this.socket) {
      try {
        this.socket.onopen = null;
        this.socket.onmessage = null;
        this.socket.onerror = null;
        this.socket.onclose = null;
        this.socket.close(1000, "Client disconnect");
      } catch (err) {
        console.warn("[WebSocketService] Error during socket closure:", err);
      } finally {
        this.socket = null;
      }
    }
  }
}

export const webSocketService = new WebSocketService();
