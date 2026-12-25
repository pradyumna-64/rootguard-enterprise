export default function HomePage() {
  return (
    <div className="flex flex-col items-center justify-center h-full min-h-[400px] border border-dashed border-border-dark rounded-lg p-8 text-center bg-background-dark/30">
      <h1 className="text-2xl font-bold tracking-tight text-text-primary">
        RootGuard Enterprise
      </h1>
      <p className="mt-2 text-sm text-text-muted">
        Main Content Area Placeholder – Route Slot Active
      </p>
    </div>
  );
}
