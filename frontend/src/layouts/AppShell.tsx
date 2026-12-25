import React from "react";
import { Sidebar } from "@/components/layout/Sidebar";
import { Topbar } from "@/components/layout/Topbar";
import { MobileDrawer } from "@/components/layout/MobileDrawer";
import { CommandPaletteModal } from "@/components/layout/CommandPaletteModal";
import { PageContainer } from "@/components/common/PageContainer";

export interface AppShellProps {
  children: React.ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  return (
    <div className="flex h-screen w-screen overflow-hidden bg-background-dark text-text-primary">
      {/* Reserved for future global loading overlay */}

      {/* Sidebar Landmark Slot */}
      <Sidebar />

      {/* Main Content & Header Column */}
      <div className="flex flex-col flex-1 h-full min-w-0 overflow-hidden">
        {/* Header Landmark Slot */}
        <Topbar />

        {/* Main Content Landmark Slot */}
        <main
          role="main"
          aria-label="Main Content Area"
          className="flex-1 overflow-y-auto p-6 bg-surface-dark/50"
        >
          <PageContainer>{children}</PageContainer>
        </main>
      </div>

      {/* Mobile Navigation Drawer (Sprint F2.4) */}
      <MobileDrawer />

      {/* Global Command Palette Modal (Sprint F3.3) */}
      <CommandPaletteModal />

      {/* Reserved Portal Root for Dialogs, Drawers, Toasts, Command Palette, Modals */}
      <div id="portal-root" />
    </div>
  );
}
