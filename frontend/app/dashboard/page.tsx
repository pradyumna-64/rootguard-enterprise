"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { apiClient } from "@/lib/api-client";
import {
  projectApiClient,
  Project,
  Environment,
  BusinessFlow,
} from "@/lib/project-api";
import OnboardingWizard from "@/components/OnboardingWizard";
import {
  Building2,
  FolderGit2,
  Layers,
  GitBranch,
  Plus,
  UserPlus,
  ArrowRight,
  Sparkles,
  ShieldCheck,
  CheckCircle2,
  Clock,
  ExternalLink,
} from "lucide-react";

export default function DashboardPage() {
  const router = useRouter();
  const { user, activeOrg, organizations, accessToken, refreshProfile, setActiveOrg } = useAuth();

  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProject, setSelectedProject] = useState<Project | null>(null);

  const [environments, setEnvironments] = useState<Environment[]>([]);
  const [selectedEnv, setSelectedEnv] = useState<Environment | null>(null);

  const [flows, setFlows] = useState<BusinessFlow[]>([]);
  const [loading, setLoading] = useState(true);

  // Modals
  const [showOnboarding, setShowOnboarding] = useState(false);
  const [showProjectModal, setShowProjectModal] = useState(false);
  const [showInviteModal, setShowInviteModal] = useState(false);

  // Form states
  const [newProjectName, setNewProjectName] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("org_member");
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);

  useEffect(() => {
    if (!organizations || organizations.length === 0) {
      setShowOnboarding(true);
    }
  }, [organizations]);

  useEffect(() => {
    if (!accessToken || !activeOrg) {
      setLoading(false);
      return;
    }
    loadDashboardData();
  }, [activeOrg, accessToken]);

  const loadDashboardData = async () => {
    if (!accessToken || !activeOrg) return;
    try {
      setLoading(true);
      const projList = await projectApiClient.listProjects(accessToken, activeOrg.id);
      setProjects(projList);

      if (projList.length > 0) {
        const curProj = projList[0];
        setSelectedProject(curProj);

        const envList = await projectApiClient.listEnvironments(accessToken, curProj.id);
        setEnvironments(envList);

        if (envList.length > 0) {
          const curEnv = envList[0];
          setSelectedEnv(curEnv);

          const flowList = await projectApiClient.listBusinessFlows(accessToken, curEnv.id);
          setFlows(flowList);
        } else {
          setEnvironments([]);
          setSelectedEnv(null);
          setFlows([]);
        }
      } else {
        setSelectedProject(null);
        setEnvironments([]);
        setSelectedEnv(null);
        setFlows([]);
      }
    } catch (err) {
      console.error("Dashboard data load error:", err);
    } finally {
      setLoading(false);
    }
  };

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !activeOrg || !newProjectName.trim()) return;
    try {
      await projectApiClient.createProject(accessToken, activeOrg.id, newProjectName.trim());
      setNewProjectName("");
      setShowProjectModal(false);
      setActionSuccess("Project successfully created!");
      setTimeout(() => setActionSuccess(null), 3000);
      loadDashboardData();
    } catch (err: any) {
      alert(err.message || "Failed to create project");
    }
  };

  const handleInviteMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !activeOrg || !inviteEmail.trim()) return;
    try {
      await apiClient.inviteMember(accessToken, activeOrg.id, inviteEmail.trim(), inviteRole);
      setInviteEmail("");
      setShowInviteModal(false);
      setActionSuccess(`Invited ${inviteEmail} to ${activeOrg.name}`);
      setTimeout(() => setActionSuccess(null), 3000);
    } catch (err: any) {
      alert(err.message || "Failed to invite member");
    }
  };

  const currentMembership = user?.memberships.find(
    (m) => m.organization_id === activeOrg?.id
  );

  // If user has no workspaces at all
  if (!activeOrg && !loading && organizations.length === 0) {
    return (
      <div className="space-y-6 max-w-4xl mx-auto py-8">
        <OnboardingWizard
          isOpen={true}
          onComplete={() => {
            setShowOnboarding(false);
            loadDashboardData();
          }}
        />

        <div className="rounded-2xl border border-border bg-card p-8 sm:p-12 text-center space-y-6 shadow-xl">
          <div className="h-16 w-16 rounded-2xl bg-primary/10 border border-primary/20 flex items-center justify-center text-primary mx-auto">
            <Sparkles className="h-8 w-8" />
          </div>

          <div className="space-y-2">
            <h1 className="text-3xl font-bold tracking-tight text-foreground">
              Welcome to RootGuard Enterprise
            </h1>
            <p className="text-muted-foreground max-w-lg mx-auto text-sm sm:text-base">
              You don't have a Workspace yet. Set up your multi-tenant environment to begin modeling business flows and tracking microservices.
            </p>
          </div>

          <div className="p-4 rounded-xl bg-accent/50 border border-border inline-block text-xs text-muted-foreground font-mono">
            Estimated setup time: Less than 2 minutes
          </div>

          <div>
            <button
              onClick={() => setShowOnboarding(true)}
              className="inline-flex items-center gap-2.5 rounded-xl bg-primary px-6 py-3 text-sm font-semibold text-primary-foreground shadow-lg hover:bg-primary/90 transition"
            >
              <Building2 className="h-4 w-4" />
              Create Workspace
              <ArrowRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <OnboardingWizard
        isOpen={showOnboarding}
        onClose={() => setShowOnboarding(false)}
        onComplete={() => {
          setShowOnboarding(false);
          loadDashboardData();
        }}
      />

      {/* Header Banner */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">
            Guided Enterprise Dashboard
          </h1>
          <p className="text-sm text-muted-foreground">
            Overview of Workspace Hierarchy, Active Project, Environments & Business Flows
          </p>
        </div>

        {/* Quick Actions Bar */}
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href="/dashboard/flow-studio"
            className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground shadow hover:bg-primary/90 transition"
          >
            <GitBranch className="h-4 w-4" />
            Open Flow Studio
          </Link>
          <button
            onClick={() => setShowProjectModal(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-2 text-xs font-medium text-foreground hover:bg-accent transition"
          >
            <Plus className="h-4 w-4 text-primary" />
            Create Project
          </button>
          <button
            onClick={() => setShowInviteModal(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-2 text-xs font-medium text-foreground hover:bg-accent transition"
          >
            <UserPlus className="h-4 w-4 text-emerald-400" />
            Invite Member
          </button>
        </div>
      </div>

      {actionSuccess && (
        <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 text-sm font-medium flex items-center gap-2">
          <CheckCircle2 className="h-5 w-5 shrink-0" />
          {actionSuccess}
        </div>
      )}

      {/* Product Hierarchy Section Grid */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {/* 1. Active Workspace */}
        <div className="rounded-xl border border-border bg-card p-6 space-y-3 shadow-sm">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-primary font-semibold text-xs uppercase tracking-wider">
              <Building2 className="h-4 w-4" />
              Workspace
            </div>
            <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-primary/10 text-primary border border-primary/20">
              {currentMembership?.role.name || "Owner"}
            </span>
          </div>

          <div className="text-xl font-bold text-foreground truncate">
            {activeOrg?.name || "No Workspace"}
          </div>

          <div className="text-xs text-muted-foreground flex items-center justify-between pt-1 border-t border-border/40">
            <span>Slug: <code className="text-foreground">{activeOrg?.slug}</code></span>
            <span>Members: <strong className="text-foreground">{user?.memberships.length || 1}</strong></span>
          </div>
        </div>

        {/* 2. Current Project */}
        <div className="rounded-xl border border-border bg-card p-6 space-y-3 shadow-sm">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-sky-400 font-semibold text-xs uppercase tracking-wider">
              <FolderGit2 className="h-4 w-4" />
              Current Project
            </div>
            <span className="text-xs text-muted-foreground font-mono">
              {projects.length} Total
            </span>
          </div>

          <div className="text-xl font-bold text-foreground truncate">
            {selectedProject ? selectedProject.name : "No Project Created"}
          </div>

          <div className="text-xs text-muted-foreground flex items-center justify-between pt-1 border-t border-border/40">
            <span>Environments: <strong className="text-foreground">{environments.length}</strong></span>
            {projects.length === 0 && (
              <button
                onClick={() => setShowProjectModal(true)}
                className="text-xs text-primary font-semibold hover:underline"
              >
                + Create Project
              </button>
            )}
          </div>
        </div>

        {/* 3. Current Environment */}
        <div className="rounded-xl border border-border bg-card p-6 space-y-3 shadow-sm">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-emerald-400 font-semibold text-xs uppercase tracking-wider">
              <Layers className="h-4 w-4" />
              Environment
            </div>
            {selectedEnv && (
              <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                {selectedEnv.environment_type}
              </span>
            )}
          </div>

          <div className="text-xl font-bold text-foreground truncate">
            {selectedEnv ? `${selectedEnv.name}` : "No Environment"}
          </div>

          <div className="text-xs text-muted-foreground flex items-center justify-between pt-1 border-t border-border/40">
            <span>Region: <code className="text-foreground">{selectedEnv?.region || "us-east-1"}</code></span>
            <span>Flows: <strong className="text-foreground">{flows.length}</strong></span>
          </div>
        </div>
      </div>

      {/* Recent Business Flows Table / Overview */}
      <div className="rounded-xl border border-border bg-card p-6 space-y-4 shadow-sm">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <GitBranch className="h-5 w-5 text-primary" />
            <h3 className="font-bold text-foreground text-lg">
              Recent Business Flows
            </h3>
          </div>

          <Link
            href="/dashboard/flow-studio"
            className="text-xs font-semibold text-primary hover:underline flex items-center gap-1"
          >
            Open Business Flow Studio <ExternalLink className="h-3.5 w-3.5" />
          </Link>
        </div>

        {flows.length === 0 ? (
          <div className="text-center p-8 rounded-xl border border-dashed border-border bg-background/50 space-y-3">
            <GitBranch className="h-10 w-10 text-muted-foreground/40 mx-auto" />
            <div className="font-semibold text-foreground text-sm">
              No Business Flows in this Environment
            </div>
            <p className="text-xs text-muted-foreground max-w-md mx-auto">
              Create your first Business Flow or launch the Studio with the ShopFlow template to visualize your microservice dependencies.
            </p>
            <Link
              href="/dashboard/flow-studio"
              className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-xs font-semibold text-primary-foreground shadow hover:bg-primary/90 transition"
            >
              <Plus className="h-4 w-4" />
              Create Business Flow
            </Link>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-accent/30 text-muted-foreground uppercase text-[10px] font-semibold tracking-wider">
                <tr>
                  <th className="p-3">Flow Name</th>
                  <th className="p-3">Version</th>
                  <th className="p-3">Status</th>
                  <th className="p-3">SLA Latency Budget</th>
                  <th className="p-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {flows.map((flow) => (
                  <tr key={flow.id} className="hover:bg-accent/20 transition">
                    <td className="p-3 font-semibold text-foreground flex items-center gap-2">
                      <GitBranch className="h-4 w-4 text-amber-400" />
                      {flow.name}
                    </td>
                    <td className="p-3 font-mono text-primary font-semibold">
                      v{flow.version}
                    </td>
                    <td className="p-3">
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                          flow.status === "ACTIVE"
                            ? "bg-emerald-500/10 text-emerald-400 border border-emerald-500/20"
                            : "bg-amber-500/10 text-amber-400 border border-amber-500/20"
                        }`}
                      >
                        {flow.status}
                      </span>
                    </td>
                    <td className="p-3 font-medium text-emerald-400 font-mono">
                      {flow.sla_max_latency_ms}ms
                    </td>
                    <td className="p-3 text-right">
                      <Link
                        href="/dashboard/flow-studio"
                        className="inline-flex items-center gap-1 px-3 py-1 rounded bg-primary/10 text-primary font-semibold text-[11px] hover:bg-primary/20 transition"
                      >
                        Studio <ArrowRight className="h-3 w-3" />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Modal: Create Project */}
      {showProjectModal && (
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
                  onClick={() => setShowProjectModal(false)}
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

      {/* Modal: Invite Member */}
      {showInviteModal && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-card border border-border rounded-xl p-6 w-full max-w-md space-y-4 shadow-xl">
            <h3 className="text-lg font-bold text-foreground">Invite Member to Workspace</h3>
            <form onSubmit={handleInviteMember} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  User Email
                </label>
                <input
                  type="email"
                  required
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  placeholder="colleague@enterprise.com"
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Role
                </label>
                <select
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value)}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                >
                  <option value="org_member">Organization Member</option>
                  <option value="org_admin">Organization Administrator</option>
                </select>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowInviteModal(false)}
                  className="px-4 py-2 text-sm font-medium text-muted-foreground hover:text-foreground"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-2 text-sm font-semibold text-primary-foreground bg-primary rounded-md hover:bg-primary/90"
                >
                  Send Invite
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
