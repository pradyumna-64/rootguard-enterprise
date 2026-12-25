import React from "react";

export function TopbarPlaceholder() {
  return (
    <header
      role="banner"
      aria-label="Application Header"
      className="h-16 shrink-0 w-full bg-background-dark border-b border-border-dark px-6 flex items-center justify-between"
    >
      <div className="flex items-center space-x-3 text-text-muted text-xs font-mono border border-dashed border-border-dark rounded-md px-3 py-1.5">
        Topbar Placeholder
      </div>
    </header>
  );
}
