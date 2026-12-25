import { create } from "zustand";

export interface NotificationDTO {
  id: string;
  title: string;
  message: string;
  severity: "info" | "warning" | "critical";
  timestamp: string;
  read: boolean;
  action_url: string | null;
}

export type NotificationFilter = "all" | "unread" | "critical";
export type ConnectionStatus = "connecting" | "connected" | "reconnecting" | "disconnected" | "error";

export interface NotificationState {
  notifications: NotificationDTO[];
  filter: NotificationFilter;
  connectionStatus: ConnectionStatus;
  /** Calculated unread count */
  unreadCount: number;
  setFilter: (filter: NotificationFilter) => void;
  setConnectionStatus: (status: ConnectionStatus) => void;
  markAsRead: (id: string) => void;
  markAllAsRead: () => void;
  addNotification: (notification: NotificationDTO) => void;
  clearAll: () => void;
}

const SEED_NOTIFICATIONS: NotificationDTO[] = [];

/**
 * useNotificationStore - Sprint F3.2 Extended Store
 * 
 * Manages notification state, unread counts, connection status, and severity filter selections.
 * Preserves F3.1 seed notifications and behavior.
 */
export const useNotificationStore = create<NotificationState>((set, get) => ({
  notifications: SEED_NOTIFICATIONS,
  filter: "all",
  connectionStatus: "disconnected",
  unreadCount: SEED_NOTIFICATIONS.filter((n) => !n.read).length,

  setFilter: (filter) => set({ filter }),

  setConnectionStatus: (connectionStatus) => set({ connectionStatus }),

  markAsRead: (id) => {
    const updated = get().notifications.map((n) =>
      n.id === id ? { ...n, read: true } : n
    );
    set({
      notifications: updated,
      unreadCount: updated.filter((n) => !n.read).length,
    });
  },

  markAllAsRead: () => {
    const updated = get().notifications.map((n) => ({ ...n, read: true }));
    set({
      notifications: updated,
      unreadCount: 0,
    });
  },

  addNotification: (notification) => {
    const updated = [notification, ...get().notifications];
    set({
      notifications: updated,
      unreadCount: updated.filter((n) => !n.read).length,
    });
  },

  clearAll: () => set({ notifications: [], unreadCount: 0 }),
}));
