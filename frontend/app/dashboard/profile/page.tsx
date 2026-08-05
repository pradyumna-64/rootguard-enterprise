"use client";

import React, { useState } from "react";
import { useAuth } from "@/lib/auth-context";
import { User, Mail, Shield, Building2, UserPlus } from "lucide-react";
import { apiClient } from "@/lib/api-client";

export default function ProfilePage() {
  const { user, activeOrg, accessToken } = useAuth();
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("org_member");
  const [inviting, setInviting] = useState(false);
  const [msg, setMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !activeOrg || !inviteEmail.trim()) return;

    setInviting(true);
    setMsg(null);
    try {
      await apiClient.inviteMember(accessToken, activeOrg.id, inviteEmail.trim(), inviteRole);
      setMsg({ type: "success", text: `Successfully invited ${inviteEmail} to ${activeOrg.name}!` });
      setInviteEmail("");
    } catch (err: any) {
      setMsg({ type: "error", text: err.message || "Failed to invite user" });
    } finally {
      setInviting(false);
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-foreground">
          User Profile & Access
        </h1>
        <p className="text-sm text-muted-foreground">
          Manage your personal account details, organization memberships, and team invites
        </p>
      </div>

      {/* User Information Card */}
      <div className="rounded-xl border border-border bg-card p-6 space-y-4">
        <h3 className="font-bold text-foreground flex items-center gap-2">
          <User className="h-5 w-5 text-primary" />
          Account Details
        </h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-sm">
          <div>
            <span className="text-xs text-muted-foreground block">Full Name</span>
            <span className="font-semibold text-foreground">{user?.full_name}</span>
          </div>
          <div>
            <span className="text-xs text-muted-foreground block">Email Address</span>
            <span className="font-semibold text-foreground flex items-center gap-1.5">
              <Mail className="h-3.5 w-3.5 text-muted-foreground" />
              {user?.email}
            </span>
          </div>
          <div>
            <span className="text-xs text-muted-foreground block">Account ID</span>
            <span className="font-mono text-xs text-muted-foreground">{user?.id}</span>
          </div>
          <div>
            <span className="text-xs text-muted-foreground block">Member Since</span>
            <span className="text-foreground">
              {user?.created_at ? new Date(user.created_at).toLocaleDateString() : "N/A"}
            </span>
          </div>
        </div>
      </div>

      {/* Organization Memberships Table */}
      <div className="rounded-xl border border-border bg-card p-6 space-y-4">
        <h3 className="font-bold text-foreground flex items-center gap-2">
          <Building2 className="h-5 w-5 text-primary" />
          Organization Memberships
        </h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border text-xs text-muted-foreground uppercase">
              <tr>
                <th className="py-2.5 px-3">Organization</th>
                <th className="py-2.5 px-3">Slug</th>
                <th className="py-2.5 px-3">Role</th>
                <th className="py-2.5 px-3">Joined Date</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {user?.memberships.map((m) => (
                <tr key={m.id} className="hover:bg-accent/50">
                  <td className="py-3 px-3 font-semibold text-foreground">
                    {m.organization.name}
                  </td>
                  <td className="py-3 px-3 text-muted-foreground font-mono text-xs">
                    {m.organization.slug}
                  </td>
                  <td className="py-3 px-3 font-medium text-primary">
                    {m.role.name}
                  </td>
                  <td className="py-3 px-3 text-muted-foreground text-xs">
                    {new Date(m.joined_at).toLocaleDateString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Team Invitation Form */}
      {activeOrg && (
        <div className="rounded-xl border border-border bg-card p-6 space-y-4">
          <h3 className="font-bold text-foreground flex items-center gap-2">
            <UserPlus className="h-5 w-5 text-primary" />
            Invite Member to {activeOrg.name}
          </h3>

          {msg && (
            <div
              className={`p-3 rounded-md text-sm font-medium ${
                msg.type === "success"
                  ? "bg-emerald-500/10 border border-emerald-500/20 text-emerald-400"
                  : "bg-destructive/10 border border-destructive/20 text-destructive"
              }`}
            >
              {msg.text}
            </div>
          )}

          <form onSubmit={handleInvite} className="flex flex-col md:flex-row gap-3">
            <input
              type="email"
              required
              value={inviteEmail}
              onChange={(e) => setInviteEmail(e.target.value)}
              placeholder="colleague@enterprise.com"
              className="flex-1 rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
            />
            <select
              value={inviteRole}
              onChange={(e) => setInviteRole(e.target.value)}
              className="rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground focus:outline-none focus:ring-2 focus:ring-primary"
            >
              <option value="org_member">Member</option>
              <option value="org_admin">Admin</option>
            </select>
            <button
              type="submit"
              disabled={inviting}
              className="px-4 py-2 text-sm font-semibold text-primary-foreground bg-primary rounded-md hover:bg-primary/90 disabled:opacity-50"
            >
              {inviting ? "Sending..." : "Send Invite"}
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
