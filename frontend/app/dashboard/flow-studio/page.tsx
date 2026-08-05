"use client";

import React, { useEffect, useState } from "react";
import { useAuth } from "@/lib/auth-context";
import {
  projectApiClient,
  Project,
  Environment,
  BusinessFlow,
} from "@/lib/project-api";
import { OrganizationSwitcher } from "@/components/OrganizationSwitcher";
import {
  Building2,
  FolderGit2,
  Layers,
  GitBranch,
  Save,
  Plus,
  Server,
  Database,
  Globe,
  Cpu,
  RefreshCw,
  Sliders,
  Check,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  ShieldAlert,
  Trash2,
  Edit3,
  ShoppingBag,
  Landmark,
  HeartPulse,
  Cloud,
  FileCode,
} from "lucide-react";

interface NodeData {
  id: string;
  name: string;
  service_type: string;
  criticality: string;
  health_status: string;
  endpoint_url: string;
  sla_latency_ms: number;
  position: { x: number; y: number };
}

interface EdgeData {
  id: string;
  source: string;
  target: string;
  label?: string;
  connection_type: string;
  max_latency_ms: number;
}

interface ValidationIssue {
  type: "error" | "warning";
  category: "disconnected" | "duplicate" | "cycle" | "endpoint";
  message: string;
}

export default function BusinessFlowStudioPage() {
  const { activeOrg, organizations, setActiveOrg, accessToken } = useAuth();

  // Scope selectors
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProject, setSelectedProject] = useState<Project | null>(null);

  const [environments, setEnvironments] = useState<Environment[]>([]);
  const [selectedEnv, setSelectedEnv] = useState<Environment | null>(null);

  const [flows, setFlows] = useState<BusinessFlow[]>([]);
  const [selectedFlow, setSelectedFlow] = useState<BusinessFlow | null>(null);

  // Graph state (Nodes & Edges)
  const [nodes, setNodes] = useState<NodeData[]>([]);
  const [edges, setEdges] = useState<EdgeData[]>([]);
  const [selectedNode, setSelectedNode] = useState<NodeData | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<EdgeData | null>(null);

  // Connection dragging state
  const [connectingSourceId, setConnectingSourceId] = useState<string | null>(null);

  // UI Modals & Loading states
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedSuccess, setSavedSuccess] = useState(false);
  const [showNewProjectModal, setShowNewProjectModal] = useState(false);
  const [newProjectName, setNewProjectName] = useState("");

  const [showNewFlowModal, setShowNewFlowModal] = useState(false);
  const [newFlowName, setNewFlowName] = useState("");
  const [selectedTemplate, setSelectedTemplate] = useState<string>("SHOPFLOW");

  const [showRenameFlowModal, setShowRenameFlowModal] = useState(false);
  const [renameFlowText, setRenameFlowText] = useState("");

  // Validation Modal State
  const [showValidationModal, setShowValidationModal] = useState(false);
  const [validationIssues, setValidationIssues] = useState<ValidationIssue[]>([]);
  const [isValidated, setIsValidated] = useState(false);

  // 1. Fetch Projects when Active Organization changes
  useEffect(() => {
    if (!accessToken || !activeOrg) return;
    loadProjects();
  }, [activeOrg, accessToken]);

  const loadProjects = async () => {
    if (!accessToken || !activeOrg) return;
    try {
      setLoading(true);
      const list = await projectApiClient.listProjects(accessToken, activeOrg.id);
      setProjects(list);
      if (list.length > 0) {
        setSelectedProject(list[0]);
      } else {
        setSelectedProject(null);
        setEnvironments([]);
        setSelectedEnv(null);
        setFlows([]);
        setSelectedFlow(null);
        setNodes([]);
        setEdges([]);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  // 2. Fetch Environments when Selected Project changes
  useEffect(() => {
    if (!accessToken || !selectedProject) return;
    loadEnvironments(selectedProject.id);
  }, [selectedProject, accessToken]);

  const loadEnvironments = async (projectId: string) => {
    if (!accessToken) return;
    try {
      const list = await projectApiClient.listEnvironments(accessToken, projectId);
      setEnvironments(list);
      if (list.length > 0) {
        setSelectedEnv(list[0]);
      } else {
        setSelectedEnv(null);
        setFlows([]);
        setSelectedFlow(null);
      }
    } catch (err) {
      console.error(err);
    }
  };

  // 3. Fetch Business Flows when Selected Environment changes
  useEffect(() => {
    if (!accessToken || !selectedEnv) return;
    loadFlows(selectedEnv.id);
  }, [selectedEnv, accessToken]);

  const loadFlows = async (envId: string) => {
    if (!accessToken) return;
    try {
      const list = await projectApiClient.listBusinessFlows(accessToken, envId);
      setFlows(list);
      if (list.length > 0) {
        loadFlowGraph(list[0]);
      } else {
        setSelectedFlow(null);
        setNodes([]);
        setEdges([]);
      }
    } catch (err) {
      console.error(err);
    }
  };

  const loadFlowGraph = (flow: BusinessFlow) => {
    setSelectedFlow(flow);
    setSelectedNode(null);
    setSelectedEdge(null);
    setIsValidated(false);
    if (flow.graph_layout_json) {
      setNodes(flow.graph_layout_json.nodes || []);
      setEdges(flow.graph_layout_json.edges || []);
    } else {
      setNodes([]);
      setEdges([]);
    }
  };

  // Create Project Action
  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !activeOrg || !newProjectName.trim()) return;
    try {
      const created = await projectApiClient.createProject(
        accessToken,
        activeOrg.id,
        newProjectName.trim()
      );
      setNewProjectName("");
      setShowNewProjectModal(false);
      await loadProjects();
      setSelectedProject(created);
    } catch (err: any) {
      alert(err.message || "Failed to create project");
    }
  };

  // Create Flow Action with Template Support
  const handleCreateFlow = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !selectedEnv || !newFlowName.trim()) return;
    try {
      const created = await projectApiClient.createBusinessFlow(
        accessToken,
        selectedEnv.id,
        newFlowName.trim(),
        undefined,
        selectedTemplate
      );
      setNewFlowName("");
      setShowNewFlowModal(false);
      await loadFlows(selectedEnv.id);
      loadFlowGraph(created);
    } catch (err: any) {
      alert(err.message || "Failed to create flow");
    }
  };

  // Rename Flow Action
  const handleRenameFlow = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !selectedFlow || !renameFlowText.trim()) return;
    try {
      const updated = await projectApiClient.updateBusinessFlow(
        accessToken,
        selectedFlow.id,
        { name: renameFlowText.trim() }
      );
      setShowRenameFlowModal(false);
      setRenameFlowText("");
      await loadFlows(selectedEnv!.id);
      setSelectedFlow(updated);
    } catch (err: any) {
      alert(err.message || "Failed to rename flow");
    }
  };

  // Delete Flow Action
  const handleDeleteFlow = async () => {
    if (!accessToken || !selectedFlow || !selectedEnv) return;
    if (!confirm(`Are you sure you want to delete '${selectedFlow.name}'?`)) return;
    try {
      await projectApiClient.deleteBusinessFlow(accessToken, selectedFlow.id);
      await loadFlows(selectedEnv.id);
    } catch (err: any) {
      alert(err.message || "Failed to delete flow");
    }
  };

  // Add Service Node to Canvas
  const addServiceNode = (type: string, name: string) => {
    const newId = `node-${Date.now()}`;
    const xPos = 120 + (nodes.length % 3) * 220;
    const yPos = 120 + Math.floor(nodes.length / 3) * 160;

    const newNode: NodeData = {
      id: newId,
      name: `${name} ${nodes.length + 1}`,
      service_type: type,
      criticality: type === "API_GATEWAY" || type === "DATABASE" ? "HIGH" : "MEDIUM",
      health_status: "HEALTHY",
      endpoint_url: `http://${name.toLowerCase().replace(/\s+/g, "-")}:8080`,
      sla_latency_ms: type === "DATABASE" ? 150 : 300,
      position: { x: xPos, y: yPos },
    };

    setNodes((prev) => [...prev, newNode]);
    setSelectedNode(newNode);
    setSelectedEdge(null);
  };

  // Connect Nodes Handler
  const handleNodeClick = (node: NodeData) => {
    if (connectingSourceId) {
      if (connectingSourceId !== node.id) {
        const edgeId = `edge-${connectingSourceId}-${node.id}`;
        const newEdge: EdgeData = {
          id: edgeId,
          source: connectingSourceId,
          target: node.id,
          label: "HTTP 300ms SLA",
          connection_type: "HTTP",
          max_latency_ms: 300,
        };
        if (!edges.some((e) => e.source === connectingSourceId && e.target === node.id)) {
          setEdges((prev) => [...prev, newEdge]);
        }
      }
      setConnectingSourceId(null);
    } else {
      setSelectedNode(node);
      setSelectedEdge(null);
    }
  };

  // Flow Validation Logic
  const runFlowValidation = () => {
    const issues: ValidationIssue[] = [];

    // 1. Check Disconnected Services
    nodes.forEach((node) => {
      const hasConnection = edges.some(
        (e) => e.source === node.id || e.target === node.id
      );
      if (!hasConnection && nodes.length > 1) {
        issues.push({
          type: "warning",
          category: "disconnected",
          message: `Service '${node.name}' has no incoming or outgoing connections.`,
        });
      }
    });

    // 2. Check Duplicate Service Names
    const nameCounts: Record<string, number> = {};
    nodes.forEach((node) => {
      const trimmed = node.name.trim().toLowerCase();
      nameCounts[trimmed] = (nameCounts[trimmed] || 0) + 1;
    });
    Object.entries(nameCounts).forEach(([name, count]) => {
      if (count > 1) {
        issues.push({
          type: "error",
          category: "duplicate",
          message: `Duplicate service name detected: '${name}' appears ${count} times.`,
        });
      }
    });

    // 3. Check Missing Endpoints
    nodes.forEach((node) => {
      if (!node.endpoint_url || !node.endpoint_url.trim()) {
        issues.push({
          type: "warning",
          category: "endpoint",
          message: `Service '${node.name}' is missing an endpoint URL configuration.`,
        });
      }
    });

    // 4. Check Cyclic Dependencies (DFS Cycle Detection)
    const adj: Record<string, string[]> = {};
    nodes.forEach((n) => (adj[n.id] = []));
    edges.forEach((e) => {
      if (adj[e.source]) adj[e.source].push(e.target);
    });

    const visited: Record<string, boolean> = {};
    const recStack: Record<string, boolean> = {};
    let cycleDetected = false;

    const dfs = (nodeId: string): boolean => {
      visited[nodeId] = true;
      recStack[nodeId] = true;

      for (const neighbor of adj[nodeId] || []) {
        if (!visited[neighbor]) {
          if (dfs(neighbor)) return true;
        } else if (recStack[neighbor]) {
          return true;
        }
      }

      recStack[nodeId] = false;
      return false;
    };

    nodes.forEach((node) => {
      if (!visited[node.id]) {
        if (dfs(node.id)) {
          cycleDetected = true;
        }
      }
    });

    if (cycleDetected) {
      issues.push({
        type: "error",
        category: "cycle",
        message: "Cyclic dependency detected in service connections! Business flows must form an Acyclic Directed Graph (DAG).",
      });
    }

    setValidationIssues(issues);
    setIsValidated(true);
    setShowValidationModal(true);
  };

  // Save Flow Topology to Backend
  const saveFlowTopology = async () => {
    if (!accessToken || !selectedFlow) return;
    setSaving(true);
    setSavedSuccess(false);
    try {
      const graphData = { nodes, edges };
      const updated = await projectApiClient.updateBusinessFlowGraph(
        accessToken,
        selectedFlow.id,
        graphData,
        validationIssues.filter((i) => i.type === "error").length === 0 ? "ACTIVE" : "DRAFT"
      );
      setSelectedFlow(updated);
      setSavedSuccess(true);
      setTimeout(() => setSavedSuccess(false), 3000);
    } catch (err: any) {
      alert(err.message || "Failed to save business flow graph");
    } finally {
      setSaving(false);
    }
  };

  // Update selected node details
  const updateSelectedNode = (field: keyof NodeData, value: any) => {
    if (!selectedNode) return;
    const updated = { ...selectedNode, [field]: value };
    setSelectedNode(updated);
    setNodes((prev) => prev.map((n) => (n.id === updated.id ? updated : n)));
  };

  // Update selected edge details
  const updateSelectedEdge = (field: keyof EdgeData, value: any) => {
    if (!selectedEdge) return;
    const updated = { ...selectedEdge, [field]: value };
    setSelectedEdge(updated);
    setEdges((prev) => prev.map((e) => (e.id === updated.id ? updated : e)));
  };

  // Delete Selected Node
  const deleteSelectedNode = () => {
    if (!selectedNode) return;
    setNodes((prev) => prev.filter((n) => n.id !== selectedNode.id));
    setEdges((prev) => prev.filter((e) => e.source !== selectedNode.id && e.target !== selectedNode.id));
    setSelectedNode(null);
  };

  // Delete Selected Edge
  const deleteSelectedEdge = () => {
    if (!selectedEdge) return;
    setEdges((prev) => prev.filter((e) => e.id !== selectedEdge.id));
    setSelectedEdge(null);
  };

  const getServiceIcon = (type: string) => {
    switch (type) {
      case "API_GATEWAY":
        return <Globe className="h-5 w-5 text-indigo-400" />;
      case "DATABASE":
        return <Database className="h-5 w-5 text-emerald-400" />;
      case "THIRD_PARTY":
        return <Cpu className="h-5 w-5 text-amber-400" />;
      default:
        return <Server className="h-5 w-5 text-sky-400" />;
    }
  };

  const getCriticalityBadge = (crit: string) => {
    switch (crit) {
      case "MISSION_CRITICAL":
        return <span className="px-1.5 py-0.5 rounded text-[9px] font-semibold bg-rose-500/10 text-rose-400 border border-rose-500/20">Mission Critical</span>;
      case "HIGH":
        return <span className="px-1.5 py-0.5 rounded text-[9px] font-semibold bg-amber-500/10 text-amber-400 border border-amber-500/20">High</span>;
      case "LOW":
        return <span className="px-1.5 py-0.5 rounded text-[9px] font-semibold bg-slate-500/10 text-slate-400 border border-slate-500/20">Low</span>;
      default:
        return <span className="px-1.5 py-0.5 rounded text-[9px] font-semibold bg-sky-500/10 text-sky-400 border border-sky-500/20">Medium</span>;
    }
  };

  return (
    <div className="flex flex-col h-[calc(100vh-6rem)] space-y-4">
      {/* 1. Top Navigation Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-border bg-card p-4 shadow-sm">
        <div className="flex flex-wrap items-center gap-3 text-xs">
          {/* Workspace Selector */}
          <div className="flex items-center gap-1.5">
            <Building2 className="h-4 w-4 text-primary shrink-0" />
            <OrganizationSwitcher />
          </div>

          <div className="h-4 w-px bg-border hidden sm:block" />

          {/* Project Selector */}
          <div className="flex items-center gap-1.5">
            <FolderGit2 className="h-4 w-4 text-sky-400 shrink-0" />
            <select
              value={selectedProject?.id || ""}
              onChange={(e) => {
                const found = projects.find((p) => p.id === e.target.value);
                if (found) setSelectedProject(found);
              }}
              className="rounded-md border border-input bg-background px-2.5 py-1 text-xs font-medium text-foreground focus:outline-none focus:ring-1 focus:ring-primary max-w-[150px]"
            >
              {projects.length === 0 ? (
                <option value="">No Projects</option>
              ) : (
                projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))
              )}
            </select>
            <button
              onClick={() => setShowNewProjectModal(true)}
              className="p-1 text-muted-foreground hover:text-foreground rounded hover:bg-accent"
              title="New Project"
            >
              <Plus className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="h-4 w-px bg-border hidden sm:block" />

          {/* Environment Selector */}
          <div className="flex items-center gap-1.5">
            <Layers className="h-4 w-4 text-emerald-400 shrink-0" />
            <select
              value={selectedEnv?.id || ""}
              onChange={(e) => {
                const found = environments.find((env) => env.id === e.target.value);
                if (found) setSelectedEnv(found);
              }}
              className="rounded-md border border-input bg-background px-2.5 py-1 text-xs font-medium text-foreground focus:outline-none focus:ring-1 focus:ring-primary max-w-[150px]"
            >
              {environments.length === 0 ? (
                <option value="">No Environment</option>
              ) : (
                environments.map((env) => (
                  <option key={env.id} value={env.id}>
                    {env.name} ({env.environment_type})
                  </option>
                ))
              )}
            </select>
          </div>

          <div className="h-4 w-px bg-border hidden sm:block" />

          {/* Business Flow Selector & Actions */}
          <div className="flex items-center gap-1.5">
            <GitBranch className="h-4 w-4 text-amber-400 shrink-0" />
            <select
              value={selectedFlow?.id || ""}
              onChange={(e) => {
                const found = flows.find((f) => f.id === e.target.value);
                if (found) loadFlowGraph(found);
              }}
              className="rounded-md border border-input bg-background px-2.5 py-1 text-xs font-medium text-foreground focus:outline-none focus:ring-1 focus:ring-primary max-w-[160px]"
            >
              {flows.length === 0 ? (
                <option value="">No Business Flows</option>
              ) : (
                flows.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.name}
                  </option>
                ))
              )}
            </select>

            {selectedFlow && (
              <div className="flex items-center gap-1">
                <button
                  onClick={() => {
                    setRenameFlowText(selectedFlow.name);
                    setShowRenameFlowModal(true);
                  }}
                  className="p-1 text-muted-foreground hover:text-foreground rounded hover:bg-accent"
                  title="Rename Flow"
                >
                  <Edit3 className="h-3.5 w-3.5" />
                </button>
                <button
                  onClick={handleDeleteFlow}
                  className="p-1 text-muted-foreground hover:text-rose-400 rounded hover:bg-rose-500/10"
                  title="Delete Flow"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            <button
              onClick={() => setShowNewFlowModal(true)}
              className="p-1 text-muted-foreground hover:text-foreground rounded hover:bg-accent"
              title="New Business Flow"
            >
              <Plus className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {/* Action Buttons */}
        <div className="flex items-center gap-2">
          {selectedFlow && (
            <>
              <button
                onClick={runFlowValidation}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold border border-primary/30 bg-primary/10 text-primary rounded-md hover:bg-primary/20 transition"
              >
                <ShieldAlert className="h-3.5 w-3.5" />
                Validate Flow
              </button>

              <button
                onClick={() => loadFlows(selectedEnv!.id)}
                className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-muted-foreground hover:text-foreground border border-border rounded-md hover:bg-accent"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Reload
              </button>
            </>
          )}

          <button
            onClick={saveFlowTopology}
            disabled={saving || !selectedFlow}
            className="flex items-center gap-2 rounded-md bg-primary px-4 py-1.5 text-xs font-semibold text-primary-foreground shadow hover:bg-primary/90 disabled:opacity-50"
          >
            {savedSuccess ? (
              <>
                <Check className="h-4 w-4" /> Saved!
              </>
            ) : (
              <>
                <Save className="h-4 w-4" /> {saving ? "Saving..." : "Save Flow"}
              </>
            )}
          </button>
        </div>
      </div>

      {/* Main Studio Area */}
      <div className="flex flex-1 gap-4 overflow-hidden">
        {/* 2. Left Palette */}
        <div className="w-56 rounded-xl border border-border bg-card p-4 space-y-4 flex flex-col shadow-sm">
          <div className="text-xs font-semibold uppercase text-muted-foreground">
            Service Palette
          </div>
          <div className="space-y-2">
            <button
              onClick={() => addServiceNode("API_GATEWAY", "API Gateway")}
              className="flex w-full items-center gap-2.5 rounded-lg border border-border bg-background p-3 text-xs font-medium text-foreground hover:bg-accent hover:border-indigo-500 transition"
            >
              <Globe className="h-4 w-4 text-indigo-400" />
              + API Gateway
            </button>
            <button
              onClick={() => addServiceNode("MICROSERVICE", "Microservice")}
              className="flex w-full items-center gap-2.5 rounded-lg border border-border bg-background p-3 text-xs font-medium text-foreground hover:bg-accent hover:border-sky-500 transition"
            >
              <Server className="h-4 w-4 text-sky-400" />
              + Microservice
            </button>
            <button
              onClick={() => addServiceNode("DATABASE", "Database")}
              className="flex w-full items-center gap-2.5 rounded-lg border border-border bg-background p-3 text-xs font-medium text-foreground hover:bg-accent hover:border-emerald-500 transition"
            >
              <Database className="h-4 w-4 text-emerald-400" />
              + Database
            </button>
            <button
              onClick={() => addServiceNode("THIRD_PARTY", "Third-Party API")}
              className="flex w-full items-center gap-2.5 rounded-lg border border-border bg-background p-3 text-xs font-medium text-foreground hover:bg-accent hover:border-amber-500 transition"
            >
              <Cpu className="h-4 w-4 text-amber-400" />
              + Third-Party Service
            </button>
          </div>

          {connectingSourceId && (
            <div className="mt-auto p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-400 text-xs space-y-2">
              <div className="font-semibold">Connecting Mode</div>
              <p>Click on target node to complete connection.</p>
              <button
                onClick={() => setConnectingSourceId(null)}
                className="w-full text-center py-1 bg-amber-500/20 rounded hover:bg-amber-500/30"
              >
                Cancel
              </button>
            </div>
          )}
        </div>

        {/* 3. React Flow Visual Canvas */}
        <div className="flex-1 rounded-xl border border-border bg-card/60 p-6 relative overflow-auto border-dashed flex items-center justify-center min-h-[400px]">
          {nodes.length === 0 ? (
            <div className="text-center space-y-4 max-w-md p-6 rounded-2xl bg-card border border-border shadow-lg">
              <GitBranch className="h-12 w-12 text-primary/60 mx-auto" />
              <div className="space-y-1">
                <div className="font-bold text-foreground text-base">
                  Empty Business Flow Canvas
                </div>
                <p className="text-xs text-muted-foreground">
                  Create a new Business Flow using starter templates or add service nodes manually from the palette.
                </p>
              </div>

              <button
                onClick={() => setShowNewFlowModal(true)}
                className="inline-flex items-center gap-2 rounded-xl bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground shadow hover:bg-primary/90 transition"
              >
                <Plus className="h-4 w-4" />
                Select Starter Template
              </button>
            </div>
          ) : (
            <div className="w-full h-full relative min-h-[500px] border border-border/40 bg-background/50 rounded-lg p-6 overflow-auto">
              {/* Render Connections (Edges) */}
              <svg className="absolute inset-0 w-full h-full pointer-events-none z-0">
                {edges.map((edge) => {
                  const srcNode = nodes.find((n) => n.id === edge.source);
                  const tgtNode = nodes.find((n) => n.id === edge.target);
                  if (!srcNode || !tgtNode) return null;

                  const x1 = srcNode.position.x + 95;
                  const y1 = srcNode.position.y + 45;
                  const x2 = tgtNode.position.x + 95;
                  const y2 = tgtNode.position.y + 45;

                  const isSelected = selectedEdge?.id === edge.id;

                  return (
                    <g
                      key={edge.id}
                      className="pointer-events-auto cursor-pointer"
                      onClick={() => {
                        setSelectedEdge(edge);
                        setSelectedNode(null);
                      }}
                    >
                      <line
                        x1={x1}
                        y1={y1}
                        x2={x2}
                        y2={y2}
                        stroke={isSelected ? "#6366f1" : "#475569"}
                        strokeWidth={isSelected ? "3" : "2"}
                        strokeDasharray={edge.connection_type === "ASYNC" ? "4 4" : undefined}
                      />
                      <text
                        x={(x1 + x2) / 2}
                        y={(y1 + y2) / 2 - 8}
                        fill="#94a3b8"
                        fontSize="10"
                        textAnchor="middle"
                      >
                        {edge.label || `${edge.max_latency_ms}ms`}
                      </text>
                    </g>
                  );
                })}
              </svg>

              {/* Render Service Nodes */}
              {nodes.map((node) => {
                const isSelected = selectedNode?.id === node.id;
                const isConnectingSource = connectingSourceId === node.id;

                return (
                  <div
                    key={node.id}
                    onClick={() => handleNodeClick(node)}
                    style={{
                      left: `${node.position.x}px`,
                      top: `${node.position.y}px`,
                    }}
                    className={`absolute w-48 rounded-xl border p-3.5 bg-card shadow-md cursor-pointer transition z-10 space-y-2.5 ${
                      isSelected
                        ? "border-primary ring-2 ring-primary/20"
                        : isConnectingSource
                        ? "border-amber-400 ring-2 ring-amber-400/20"
                        : "border-border hover:border-primary/50"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        {getServiceIcon(node.service_type)}
                        <span className="font-semibold text-xs text-foreground truncate max-w-[90px]">
                          {node.name}
                        </span>
                      </div>
                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          setConnectingSourceId(node.id);
                        }}
                        className="text-[10px] px-1.5 py-0.5 rounded bg-primary/10 text-primary hover:bg-primary/20 font-medium"
                        title="Connect to target service node"
                      >
                        Connect
                      </button>
                    </div>

                    <div className="flex items-center justify-between">
                      {getCriticalityBadge(node.criticality)}
                      <span className="text-[10px] font-medium text-emerald-400">
                        ● {node.health_status}
                      </span>
                    </div>

                    <div className="text-[10px] text-muted-foreground truncate font-mono">
                      {node.endpoint_url || "No endpoint configured"}
                    </div>

                    <div className="flex items-center justify-between text-[10px] pt-1.5 border-t border-border/40 text-muted-foreground">
                      <span>SLA Limit:</span>
                      <span className="font-medium text-emerald-400">{node.sla_latency_ms}ms</span>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* 4. Right Properties Inspector Panel */}
        <div className="w-72 rounded-xl border border-border bg-card p-4 space-y-4 flex flex-col shadow-sm">
          <div className="flex items-center gap-2 border-b border-border pb-2">
            <Sliders className="h-4 w-4 text-primary" />
            <span className="font-bold text-sm text-foreground">
              Properties Inspector
            </span>
          </div>

          {selectedNode ? (
            <div className="space-y-4 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-primary">Service Node</span>
                <button
                  onClick={deleteSelectedNode}
                  className="text-xs text-destructive hover:underline"
                >
                  Delete
                </button>
              </div>

              <div>
                <label className="block text-muted-foreground mb-1">Service Name</label>
                <input
                  type="text"
                  value={selectedNode.name}
                  onChange={(e) => updateSelectedNode("name", e.target.value)}
                  className="w-full rounded border border-input bg-background px-2.5 py-1 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                />
              </div>

              <div>
                <label className="block text-muted-foreground mb-1">Service Type</label>
                <select
                  value={selectedNode.service_type}
                  onChange={(e) => updateSelectedNode("service_type", e.target.value)}
                  className="w-full rounded border border-input bg-background px-2 py-1 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                >
                  <option value="API_GATEWAY">API Gateway</option>
                  <option value="MICROSERVICE">Microservice</option>
                  <option value="DATABASE">Database</option>
                  <option value="THIRD_PARTY">Third-Party Service</option>
                </select>
              </div>

              <div>
                <label className="block text-muted-foreground mb-1">Criticality</label>
                <select
                  value={selectedNode.criticality}
                  onChange={(e) => updateSelectedNode("criticality", e.target.value)}
                  className="w-full rounded border border-input bg-background px-2 py-1 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                >
                  <option value="LOW">Low</option>
                  <option value="MEDIUM">Medium</option>
                  <option value="HIGH">High</option>
                  <option value="MISSION_CRITICAL">Mission Critical</option>
                </select>
              </div>

              <div>
                <label className="block text-muted-foreground mb-1">Health Status</label>
                <select
                  value={selectedNode.health_status}
                  onChange={(e) => updateSelectedNode("health_status", e.target.value)}
                  className="w-full rounded border border-input bg-background px-2 py-1 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                >
                  <option value="UNKNOWN">Unknown</option>
                  <option value="HEALTHY">Healthy</option>
                  <option value="WARNING">Warning</option>
                  <option value="CRITICAL">Critical</option>
                </select>
              </div>

              <div>
                <label className="block text-muted-foreground mb-1">Endpoint URL</label>
                <input
                  type="text"
                  value={selectedNode.endpoint_url}
                  onChange={(e) => updateSelectedNode("endpoint_url", e.target.value)}
                  className="w-full rounded border border-input bg-background px-2 py-1 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary font-mono"
                />
              </div>

              <div>
                <label className="block text-muted-foreground mb-1">
                  SLA Max Latency (ms)
                </label>
                <input
                  type="number"
                  value={selectedNode.sla_latency_ms}
                  onChange={(e) => updateSelectedNode("sla_latency_ms", parseInt(e.target.value) || 100)}
                  className="w-full rounded border border-input bg-background px-2 py-1 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                />
              </div>
            </div>
          ) : selectedEdge ? (
            <div className="space-y-4 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-primary">Service Connection</span>
                <button
                  onClick={deleteSelectedEdge}
                  className="text-xs text-destructive hover:underline"
                >
                  Delete
                </button>
              </div>

              <div>
                <label className="block text-muted-foreground mb-1">Connection Label</label>
                <input
                  type="text"
                  value={selectedEdge.label || ""}
                  onChange={(e) => updateSelectedEdge("label", e.target.value)}
                  className="w-full rounded border border-input bg-background px-2.5 py-1 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                />
              </div>

              <div>
                <label className="block text-muted-foreground mb-1">Protocol Type</label>
                <select
                  value={selectedEdge.connection_type}
                  onChange={(e) => updateSelectedEdge("connection_type", e.target.value)}
                  className="w-full rounded border border-input bg-background px-2 py-1 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                >
                  <option value="HTTP">HTTP Synchronous</option>
                  <option value="ASYNC">Async Queue / Event</option>
                  <option value="GRPC">gRPC Stream</option>
                </select>
              </div>

              <div>
                <label className="block text-muted-foreground mb-1">SLA Latency Budget (ms)</label>
                <input
                  type="number"
                  value={selectedEdge.max_latency_ms}
                  onChange={(e) => updateSelectedEdge("max_latency_ms", parseInt(e.target.value) || 100)}
                  className="w-full rounded border border-input bg-background px-2 py-1 text-xs text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                />
              </div>
            </div>
          ) : (
            <div className="text-xs text-muted-foreground space-y-2">
              <p>Select any node or edge on the canvas to inspect and edit properties.</p>
              {selectedFlow && (
                <div className="pt-4 border-t border-border space-y-2">
                  <div className="font-semibold text-foreground">Flow Metadata</div>
                  <div>Name: <span className="text-foreground font-medium">{selectedFlow.name}</span></div>
                  <div>Version: <span className="text-primary font-medium">v{selectedFlow.version}</span></div>
                  <div>Status: <span className="text-amber-400 font-medium">{selectedFlow.status}</span></div>
                  <div>Nodes: <span className="text-foreground font-medium">{nodes.length}</span></div>
                  <div>Connections: <span className="text-foreground font-medium">{edges.length}</span></div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Validation Results Modal */}
      {showValidationModal && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-card border border-border rounded-xl p-6 w-full max-w-lg space-y-4 shadow-xl">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div className="flex items-center gap-2">
                <ShieldAlert className="h-5 w-5 text-primary" />
                <h3 className="text-lg font-bold text-foreground">
                  Business Flow Validation Analysis
                </h3>
              </div>
              <button
                onClick={() => setShowValidationModal(false)}
                className="text-muted-foreground hover:text-foreground text-sm"
              >
                ✕
              </button>
            </div>

            {validationIssues.length === 0 ? (
              <div className="p-4 rounded-lg bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 flex items-center gap-3">
                <CheckCircle2 className="h-6 w-6 shrink-0" />
                <div>
                  <div className="font-bold text-sm">All Graph Checks Passed!</div>
                  <div className="text-xs opacity-90">
                    No disconnected nodes, duplicate names, cyclic dependencies, or missing endpoints found.
                  </div>
                </div>
              </div>
            ) : (
              <div className="space-y-3 max-h-60 overflow-y-auto pr-1">
                {validationIssues.map((issue, idx) => (
                  <div
                    key={idx}
                    className={`p-3 rounded-lg border flex items-start gap-2.5 text-xs ${
                      issue.type === "error"
                        ? "bg-rose-500/10 border-rose-500/20 text-rose-400"
                        : "bg-amber-500/10 border-amber-500/20 text-amber-400"
                    }`}
                  >
                    {issue.type === "error" ? (
                      <XCircle className="h-4 w-4 shrink-0 mt-0.5 text-rose-400" />
                    ) : (
                      <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5 text-amber-400" />
                    )}
                    <div>
                      <div className="font-semibold uppercase tracking-wider text-[10px]">
                        {issue.category} {issue.type}
                      </div>
                      <div>{issue.message}</div>
                    </div>
                  </div>
                ))}
              </div>
            )}

            <div className="flex justify-end pt-2 border-t border-border">
              <button
                onClick={() => setShowValidationModal(false)}
                className="px-4 py-2 text-sm font-semibold text-primary-foreground bg-primary rounded-md hover:bg-primary/90"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}

      {/* New Project Modal */}
      {showNewProjectModal && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-card border border-border rounded-xl p-6 w-full max-w-md space-y-4 shadow-xl">
            <h3 className="text-lg font-bold text-foreground">Create New Project</h3>
            <form onSubmit={handleCreateProject} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Project Name
                </label>
                <input
                  type="text"
                  required
                  value={newProjectName}
                  onChange={(e) => setNewProjectName(e.target.value)}
                  placeholder="Order Processing Platform"
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowNewProjectModal(false)}
                  className="px-4 py-2 text-sm font-medium text-muted-foreground hover:text-foreground"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-sm font-semibold text-primary-foreground bg-primary rounded-md hover:bg-primary/90"
                >
                  Create Project
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* New Business Flow & Starter Templates Modal */}
      {showNewFlowModal && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-card border border-border rounded-2xl p-6 sm:p-8 w-full max-w-xl space-y-6 shadow-2xl">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div>
                <h3 className="text-lg font-bold text-foreground">Create Business Flow</h3>
                <p className="text-xs text-muted-foreground">Select a starter template topology or start blank</p>
              </div>
              <button
                onClick={() => setShowNewFlowModal(false)}
                className="text-muted-foreground hover:text-foreground text-sm"
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleCreateFlow} className="space-y-6">
              <div>
                <label className="block text-xs font-semibold text-foreground mb-1">
                  Business Flow Name
                </label>
                <input
                  type="text"
                  required
                  value={newFlowName}
                  onChange={(e) => setNewFlowName(e.target.value)}
                  placeholder="E-Commerce Order Flow"
                  className="w-full rounded-xl border border-input bg-background px-4 py-2.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                />
              </div>

              {/* Starter Template Selection Grid */}
              <div className="space-y-2">
                <label className="block text-xs font-semibold text-foreground">
                  Starter Templates
                </label>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  {/* Blank Flow */}
                  <div
                    onClick={() => setSelectedTemplate("BLANK")}
                    className={`p-3.5 rounded-xl border cursor-pointer transition flex items-start gap-3 ${
                      selectedTemplate === "BLANK"
                        ? "border-primary bg-primary/10 ring-2 ring-primary/20"
                        : "border-border bg-background hover:border-primary/50"
                    }`}
                  >
                    <FileCode className="h-5 w-5 text-sky-400 shrink-0 mt-0.5" />
                    <div>
                      <div className="font-bold text-xs text-foreground">Blank Flow</div>
                      <div className="text-[10px] text-muted-foreground">Empty canvas for custom topology</div>
                    </div>
                  </div>

                  {/* ShopFlow */}
                  <div
                    onClick={() => setSelectedTemplate("SHOPFLOW")}
                    className={`p-3.5 rounded-xl border cursor-pointer transition flex items-start gap-3 ${
                      selectedTemplate === "SHOPFLOW"
                        ? "border-primary bg-primary/10 ring-2 ring-primary/20"
                        : "border-border bg-background hover:border-primary/50"
                    }`}
                  >
                    <ShoppingBag className="h-5 w-5 text-emerald-400 shrink-0 mt-0.5" />
                    <div>
                      <div className="font-bold text-xs text-foreground flex items-center gap-1.5">
                        ShopFlow <span className="text-[9px] px-1 py-0.2 rounded bg-emerald-500/20 text-emerald-400 border border-emerald-500/30">Recommended</span>
                      </div>
                      <div className="text-[10px] text-muted-foreground">Customer → Gateway → Checkout → Payment/Inventory</div>
                    </div>
                  </div>

                  {/* Banking */}
                  <div className="p-3.5 rounded-xl border border-border/40 bg-background/30 opacity-60 flex items-start gap-3 cursor-not-allowed">
                    <Landmark className="h-5 w-5 text-amber-400 shrink-0 mt-0.5" />
                    <div>
                      <div className="font-bold text-xs text-foreground flex items-center gap-1.5">
                        Banking <span className="text-[9px] px-1 py-0.2 rounded bg-muted text-muted-foreground">Coming Soon</span>
                      </div>
                      <div className="text-[10px] text-muted-foreground">Core Banking & Transfers</div>
                    </div>
                  </div>

                  {/* Healthcare */}
                  <div className="p-3.5 rounded-xl border border-border/40 bg-background/30 opacity-60 flex items-start gap-3 cursor-not-allowed">
                    <HeartPulse className="h-5 w-5 text-rose-400 shrink-0 mt-0.5" />
                    <div>
                      <div className="font-bold text-xs text-foreground flex items-center gap-1.5">
                        Healthcare <span className="text-[9px] px-1 py-0.2 rounded bg-muted text-muted-foreground">Coming Soon</span>
                      </div>
                      <div className="text-[10px] text-muted-foreground">HL7/FHIR Patient Processing</div>
                    </div>
                  </div>
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2 border-t border-border">
                <button
                  type="button"
                  onClick={() => setShowNewFlowModal(false)}
                  className="px-4 py-2 text-sm font-medium text-muted-foreground hover:text-foreground"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-5 py-2 text-sm font-semibold text-primary-foreground bg-primary rounded-xl hover:bg-primary/90 shadow-lg"
                >
                  Generate Flow
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Rename Flow Modal */}
      {showRenameFlowModal && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-card border border-border rounded-xl p-6 w-full max-w-md space-y-4 shadow-xl">
            <h3 className="text-lg font-bold text-foreground">Rename Business Flow</h3>
            <form onSubmit={handleRenameFlow} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Flow Name
                </label>
                <input
                  type="text"
                  required
                  value={renameFlowText}
                  onChange={(e) => setRenameFlowText(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowRenameFlowModal(false)}
                  className="px-4 py-2 text-sm font-medium text-muted-foreground hover:text-foreground"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-sm font-semibold text-primary-foreground bg-primary rounded-md hover:bg-primary/90"
                >
                  Save Name
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
