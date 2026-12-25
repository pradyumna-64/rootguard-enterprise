"use client";

import React, { useState } from "react";
import { useAuth } from "@/lib/auth-context";
import { Building2, ChevronDown, Check, Plus } from "lucide-react";
import { apiClient } from "@/lib/api-client";

export function OrganizationSwitcher() {
  const { organizations, activeOrg, setActiveOrg, accessToken, refreshProfile } = useAuth();
  const [isOpen, setIsOpen] = useState(false);
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [newOrgName, setNewOrgName] = useState("");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleCreateOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !newOrgName.trim()) return;

    setCreating(true);
    setError(null);
    try {
      const created = await apiClient.createOrganization(accessToken, newOrgName.trim());
      await refreshProfile();
      setActiveOrg(created);
      setNewOrgName("");
      setShowCreateModal(false);
      setIsOpen(false);
    } catch (err: any) {
      setError(err.message || "Failed to create organization");
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="relative inline-block text-left">
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className="flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-1.5 text-sm font-medium text-foreground hover:bg-accent transition"
      >
        <Building2 className="h-4 w-4 text-primary" />
        <span className="max-w-[140px] truncate">
          {activeOrg ? activeOrg.name : "Select Organization"}
        </span>
        <ChevronDown className="h-4 w-4 text-muted-foreground" />
      </button>

      {isOpen && (
        <div className="absolute left-0 mt-2 w-64 rounded-lg border border-border bg-card p-1 shadow-lg z-50">
          <div className="px-3 py-2 text-xs font-semibold uppercase text-muted-foreground border-b border-border">
            Organizations ({organizations.length})
          </div>

          <div className="max-h-56 overflow-y-auto py-1">
            {organizations.map((org) => (
              <button
                key={org.id}
                onClick={() => {
                  setActiveOrg(org);
                  setIsOpen(false);
                }}
                className="flex w-full items-center justify-between px-3 py-2 text-sm text-foreground hover:bg-accent rounded-md transition"
              >
                <span className="truncate">{org.name}</span>
                {activeOrg?.id === org.id && (
                  <Check className="h-4 w-4 text-primary" />
                )}
              </button>
            ))}
          </div>

          <div className="border-t border-border pt-1">
            <button
              onClick={() => {
                setShowCreateModal(true);
                setIsOpen(false);
              }}
              className="flex w-full items-center gap-2 px-3 py-2 text-sm font-medium text-primary hover:bg-accent rounded-md transition"
            >
              <Plus className="h-4 w-4" />
              Create Organization
            </button>
          </div>
        </div>
      )}

      {showCreateModal && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50 p-4">
          <div className="bg-card border border-border rounded-xl p-6 w-full max-w-md space-y-4">
            <h3 className="text-lg font-bold text-foreground">
              Create New Organization
            </h3>
            {error && (
              <p className="text-sm text-destructive font-medium bg-destructive/10 p-2.5 rounded-md">
                {error}
              </p>
            )}
            <form onSubmit={handleCreateOrg} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-muted-foreground mb-1">
                  Organization Name
                </label>
                <input
                  type="text"
                  required
                  value={newOrgName}
                  onChange={(e) => setNewOrgName(e.target.value)}
                  placeholder="Acme Security Corp"
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowCreateModal(false)}
                  className="px-4 py-2 text-sm font-medium text-muted-foreground hover:text-foreground"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creating}
                  className="px-4 py-2 text-sm font-semibold text-primary-foreground bg-primary rounded-md hover:bg-primary/90 disabled:opacity-50"
                >
                  {creating ? "Creating..." : "Create"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
