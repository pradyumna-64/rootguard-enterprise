"use client";

import React from "react";
import { NotificationTrigger } from "./NotificationTrigger";
import { ThemeToggle } from "./ThemeToggle";
import { UserMenuDropdown } from "./UserMenuDropdown";
import { DemoModeToggle } from "./DemoModeToggle";

export function TopbarActions() {
  return (
    <div className="flex items-center space-x-2 shrink-0">
      <DemoModeToggle />
      <NotificationTrigger />
      <ThemeToggle />
      <UserMenuDropdown />
    </div>
  );
}
