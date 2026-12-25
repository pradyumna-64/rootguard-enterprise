"use client";

import { createContext } from "react";

export interface NotificationContextType {
  unreadCount?: number;
}

export const NotificationContext = createContext<NotificationContextType>({});
