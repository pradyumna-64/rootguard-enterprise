"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth-context";
import { apiClient } from "@/lib/api-client";
import { projectApiClient } from "@/lib/project-api";
import { Building2, FolderGit2, ArrowRight, Sparkles, CheckCircle2 } from "lucide-react";

interface OnboardingWizardProps {
  isOpen: boolean;
  onClose?: () => void;
  onComplete?: () => void;
}

export default function OnboardingWizard({ isOpen, onClose, onComplete }: OnboardingWizardProps) {
  const router = useRouter();
  const { accessToken, refreshProfile, setActiveOrg } = useAuth();

  const [step, setStep] = useState<"workspace" | "project">("workspace");

  // Step 1: Workspace fields
  const [workspaceName, setWorkspaceName] = useState("");
  const [createdWorkspace, setCreatedWorkspace] = useState<any | null>(null);

  // Step 2: Project fields
  const [projectName, setProjectName] = useState("");
  const [projectDesc, setProjectDesc] = useState("");

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleCreateWorkspace = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !workspaceName.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const org = await apiClient.createOrganization(accessToken, workspaceName.trim());
      setCreatedWorkspace(org);
      await refreshProfile();
      setActiveOrg(org);
      setStep("project");
    } catch (err: any) {
      setError(err.message || "Failed to create workspace");
    } finally {
      setLoading(false);
    }
  };

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !createdWorkspace || !projectName.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const proj = await projectApiClient.createProject(
        accessToken,
        createdWorkspace.id,
        projectName.trim(),
        projectDesc.trim() || undefined
      );

      // Auto-create ShopFlow template in default DEV environment for instant value
      try {
        const envs = await projectApiClient.listEnvironments(accessToken, proj.id);
        const devEnv = envs.find((e) => e.environment_type === "DEV") || envs[0];
        if (devEnv) {
          await projectApiClient.createBusinessFlow(
            accessToken,
            devEnv.id,
            "ShopFlow E-Commerce",
            "Default ShopFlow topology",
            "SHOPFLOW"
          );
        }
      } catch (fErr) {
        console.warn("Template auto-creation note:", fErr);
      }

      await refreshProfile();
      if (onComplete) onComplete();
      if (onClose) onClose();
      router.push("/dashboard/flow-studio");
    } catch (err: any) {
      setError(err.message || "Failed to create project");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/70 backdrop-blur-sm flex items-center justify-center z-50 p-4">
      <div className="bg-card border border-border rounded-2xl p-6 sm:p-8 w-full max-w-lg shadow-2xl space-y-6">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-border/60 pb-4">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-xl bg-primary/10 border border-primary/20 flex items-center justify-center text-primary">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-lg font-bold text-foreground">Welcome to RootGuard</h2>
              <p className="text-xs text-muted-foreground">Estimated setup time: Less than 2 minutes</p>
            </div>
          </div>
        </div>

        {/* Progress Tracker */}
        <div className="flex items-center justify-center gap-4 text-xs font-semibold">
          <div className={`flex items-center gap-2 ${step === "workspace" ? "text-primary" : "text-emerald-400"}`}>
            {step === "project" ? (
              <CheckCircle2 className="h-4 w-4" />
            ) : (
              <span className="h-5 w-5 rounded-full bg-primary/20 text-primary flex items-center justify-center text-[11px]">
                1
              </span>
            )}
            Workspace
          </div>
          <div className="h-px w-8 bg-border" />
          <div className={`flex items-center gap-2 ${step === "project" ? "text-primary" : "text-muted-foreground"}`}>
            <span className={`h-5 w-5 rounded-full flex items-center justify-center text-[11px] ${step === "project" ? "bg-primary/20 text-primary" : "bg-muted text-muted-foreground"}`}>
              2
            </span>
            Project Setup
          </div>
        </div>

        {error && (
          <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/20 text-rose-400 text-xs font-medium">
            {error}
          </div>
        )}

        {/* Step 1: Create Workspace */}
        {step === "workspace" && (
          <form onSubmit={handleCreateWorkspace} className="space-y-4">
            <div className="space-y-1">
              <label className="block text-xs font-semibold text-foreground flex items-center gap-1.5">
                <Building2 className="h-4 w-4 text-primary" />
                Workspace Name
              </label>
              <input
                type="text"
                required
                value={workspaceName}
                onChange={(e) => setWorkspaceName(e.target.value)}
                placeholder="Acme Corp Production"
                className="w-full rounded-xl border border-input bg-background px-4 py-2.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary transition"
              />
              <p className="text-[11px] text-muted-foreground pt-1">
                Your Workspace forms the top-level isolation boundary for projects and members.
              </p>
            </div>

            <div className="pt-2 flex justify-end">
              <button
                type="submit"
                disabled={loading || !workspaceName.trim()}
                className="flex items-center gap-2 rounded-xl bg-primary px-5 py-2.5 text-sm font-semibold text-primary-foreground shadow-lg hover:bg-primary/90 transition disabled:opacity-50"
              >
                {loading ? "Creating Workspace..." : "Next: Create Project"}
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </form>
        )}

        {/* Step 2: Create Project */}
        {step === "project" && (
          <form onSubmit={handleCreateProject} className="space-y-4">
            <div className="space-y-1">
              <label className="block text-xs font-semibold text-foreground flex items-center gap-1.5">
                <FolderGit2 className="h-4 w-4 text-primary" />
                First Project Name
              </label>
              <input
                type="text"
                required
                value={projectName}
                onChange={(e) => setProjectName(e.target.value)}
                placeholder="E-Commerce Core Platform"
                className="w-full rounded-xl border border-input bg-background px-4 py-2.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary transition"
              />
            </div>

            <div className="space-y-1">
              <label className="block text-xs font-semibold text-foreground">
                Description (Optional)
              </label>
              <input
                type="text"
                value={projectDesc}
                onChange={(e) => setProjectDesc(e.target.value)}
                placeholder="Microservice architecture and order flow monitoring"
                className="w-full rounded-xl border border-input bg-background px-4 py-2.5 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary transition"
              />
            </div>

            <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 text-xs space-y-1">
              <div className="font-semibold flex items-center gap-1.5">
                <CheckCircle2 className="h-4 w-4" /> Automatic Environment Provisioning
              </div>
              <p className="opacity-90">
                Creating this project will automatically initialize your <strong>Development</strong> environment and starter ShopFlow business flow.
              </p>
            </div>

            <div className="pt-2 flex justify-end">
              <button
                type="submit"
                disabled={loading || !projectName.trim()}
                className="flex items-center gap-2 rounded-xl bg-primary px-5 py-2.5 text-sm font-semibold text-primary-foreground shadow-lg hover:bg-primary/90 transition disabled:opacity-50"
              >
                {loading ? "Setting up..." : "Complete Setup & Launch Studio"}
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
