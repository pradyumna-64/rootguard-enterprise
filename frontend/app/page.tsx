import React from "react";

export default function Home() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center p-8 text-center">
      <div className="max-w-3xl space-y-6">
        <div className="inline-flex items-center gap-2 rounded-full border border-primary/30 bg-primary/10 px-4 py-1.5 text-sm font-medium text-primary">
          <span className="relative flex h-2 w-2">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-primary opacity-75"></span>
            <span className="relative inline-flex h-2 w-2 rounded-full bg-primary"></span>
          </span>
          Workspace Scaffolding Initialized
        </div>

        <h1 className="text-4xl font-extrabold tracking-tight sm:text-6xl text-white">
          RootGuard Enterprise
        </h1>

        <p className="text-lg text-muted-foreground">
          Enterprise Security & Governance SaaS Monorepo. Engineering foundation initialized with Next.js 15, FastAPI, SQLAlchemy 2, and Docker infrastructure.
        </p>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-6 text-left">
          <div className="rounded-lg border border-border bg-card p-5 space-y-2">
            <h3 className="font-semibold text-primary">Frontend Engine</h3>
            <p className="text-xs text-muted-foreground">
              Next.js 15, React 19, TypeScript, Tailwind CSS, and Shadcn UI layout.
            </p>
          </div>
          <div className="rounded-lg border border-border bg-card p-5 space-y-2">
            <h3 className="font-semibold text-primary">Backend API Shell</h3>
            <p className="text-xs text-muted-foreground">
              Python 3.12, FastAPI, SQLAlchemy 2, Alembic, and Pydantic v2 setup.
            </p>
          </div>
          <div className="rounded-lg border border-border bg-card p-5 space-y-2">
            <h3 className="font-semibold text-primary">Infrastructure</h3>
            <p className="text-xs text-muted-foreground">
              Multi-stage Docker containers, PostgreSQL 16, Nginx, and Docker Compose.
            </p>
          </div>
        </div>
      </div>
    </main>
  );
}
