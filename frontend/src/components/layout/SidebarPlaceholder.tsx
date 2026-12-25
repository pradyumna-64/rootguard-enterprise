import React from "react";

export function SidebarPlaceholder() {
  return (
    <aside
      aria-label="Sidebar Navigation"
      className="hidden md:flex flex-col shrink-0 h-screen w-[80px] xl:w-[280px] bg-background-dark border-r border-border-dark p-4 transition-all"
    >
      <div className="flex items-center justify-center xl:justify-start h-12 border border-dashed border-border-dark rounded-md px-3 text-text-muted text-xs font-mono">
        <span className="hidden xl:inline">Sidebar Placeholder</span>
        <span className="xl:hidden">Sidebar</span>
      </div>
    </aside>
  );
}
