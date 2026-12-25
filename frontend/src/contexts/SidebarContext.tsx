"use client";

import { createContext } from "react";

export interface SidebarContextType {
  isOpen?: boolean;
}

export const SidebarContext = createContext<SidebarContextType>({});
