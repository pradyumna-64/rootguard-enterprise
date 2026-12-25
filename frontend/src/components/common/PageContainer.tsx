import React from "react";

export interface PageContainerProps {
  children: React.ReactNode;
  className?: string;
}

export function PageContainer({ children, className = "" }: PageContainerProps) {
  return (
    <div
      className={`w-full max-w-[1400px] mx-auto space-y-6 ${className}`.trim()}
    >
      {children}
    </div>
  );
}
