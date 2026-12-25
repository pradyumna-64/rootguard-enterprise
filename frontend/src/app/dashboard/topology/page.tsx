"use client";

import React, { useEffect, Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { useTopologyStore } from "@/stores/topology-store";
import { TopologyHeader } from "@/components/topology/TopologyHeader";
import { ServiceTopologyGraph } from "@/components/topology/ServiceTopologyGraph";
import { ServiceNodeDrawer } from "@/components/topology/ServiceNodeDrawer";
import { ApiConnectionStatusBadge } from "@/components/common/ApiConnectionStatusBadge";

function TopologyQueryHandler() {
  const searchParams = useSearchParams();
  const serviceParam = searchParams.get("service");
  const { nodes, selectNode } = useTopologyStore();

  useEffect(() => {
    if (serviceParam) {
      const matched = nodes.find(
        (n) => n.id === serviceParam || n.name === serviceParam
      );
      if (matched) {
        selectNode(matched.id);
      }
    }
  }, [serviceParam, nodes, selectNode]);

  return null;
}

export default function TopologyPage() {
  const { isLiveBackend, loadTopologyFromAdapter } = useTopologyStore();

  useEffect(() => {
    loadTopologyFromAdapter();
  }, [loadTopologyFromAdapter]);

  return (
    <main
      aria-label="Service Topology & Dependency Graph"
      className="w-full space-y-6 p-4 md:p-6 text-zinc-100 max-w-[1600px] mx-auto"
    >
      <Suspense fallback={null}>
        <TopologyQueryHandler />
      </Suspense>

      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-xl md:text-2xl font-bold tracking-tight text-zinc-100 font-mono">
              Service Topology &amp; Dependency Graph
            </h1>
            <ApiConnectionStatusBadge isLiveBackend={isLiveBackend} />
          </div>
          <p className="text-xs text-zinc-400 mt-0.5">
            Real-time microservice dependency mapping, P99 latency propagation &amp; SLA budget tracking
          </p>
        </div>
      </div>

      {/* Control Header */}
      <TopologyHeader />

      {/* SVG Dependency Graph & Tier List */}
      <ServiceTopologyGraph />

      {/* Slide-Over Node Detail Drawer */}
      <ServiceNodeDrawer />
    </main>
  );
}

