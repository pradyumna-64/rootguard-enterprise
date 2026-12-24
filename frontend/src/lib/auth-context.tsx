"use client";

import React, { createContext, useContext, useEffect, useState } from "react";
import { apiClient, Organization, UserProfile } from "./api-client";
import { eventStreamService } from "@/services/event-stream-service";
import { useRemediationStore } from "@/stores/remediation-store";

interface AuthContextType {
  user: UserProfile | null;
  organizations: Organization[];
  activeOrg: Organization | null;
  accessToken: string | null;
  loading: boolean;
  login: (email: string, pass: string) => Promise<void>;
  register: (email: string, pass: string, name: string) => Promise<void>;
  logout: () => Promise<void>;
  setActiveOrg: (org: Organization) => void;
  refreshProfile: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [activeOrg, setActiveOrgState] = useState<Organization | null>(null);
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  useEffect(() => {
    let cancelled = false;
    const token = localStorage.getItem("rg_access_token");
    if (token) {
      setAccessToken(token);
      useRemediationStore.getState().setAuthBootstrapping(true);
      void loadUserData(token, {
        isInitialRestore: true,
        isCancelled: () => cancelled,
      });
    } else {
      useRemediationStore.getState().setAuthBootstrapping(false);
      setLoading(false);
    }
    return () => {
      cancelled = true;
      useRemediationStore.getState().setAuthBootstrapping(false);
    };
  }, []);

  const loadUserData = async (
    _token: string,
    options?: { isInitialRestore?: boolean; isCancelled?: () => boolean }
  ) => {
    const isCancelled = options?.isCancelled;
    try {
      setLoading(true);
      const profile = await apiClient.getProfile(_token);
      if (isCancelled?.()) return;
      setUser(profile);

      const orgs = await apiClient.listOrganizations(_token);
      if (isCancelled?.()) return;
      setOrganizations(orgs);

      // Restore stored active org or default to first
      const storedOrgId = localStorage.getItem("rg_active_org_id");
      const matched = orgs.find((o) => o.id === storedOrgId);
      if (matched) {
        setActiveOrgState(matched);
        eventStreamService.switchOrganization(matched.id);
      } else if (orgs.length > 0) {
        setActiveOrgState(orgs[0]);
        localStorage.setItem("rg_active_org_id", orgs[0].id);
        eventStreamService.switchOrganization(orgs[0].id);
      } else {
        eventStreamService.disconnect(true);
      }
    } catch (err) {
      if (isCancelled?.()) return;
      console.error("Failed to load user session:", err);
      localStorage.removeItem("rg_access_token");
      localStorage.removeItem("rg_refresh_token");
      eventStreamService.disconnect(true);
      useRemediationStore.getState().setOrganizationContext(null);
      setAccessToken(null);
      setUser(null);
    } finally {
      if (!isCancelled?.()) {
        if (options?.isInitialRestore) {
          useRemediationStore.getState().setAuthBootstrapping(false);
        }
        setLoading(false);
      }
    }
  };

  const login = async (email: string, pass: string) => {
    const tokens = await apiClient.login(email, pass);
    localStorage.setItem("rg_access_token", tokens.access_token);
    localStorage.setItem("rg_refresh_token", tokens.refresh_token);
    setAccessToken(tokens.access_token);
    await loadUserData(tokens.access_token);
  };

  const register = async (email: string, pass: string, name: string) => {
    await apiClient.register(email, pass, name);
    await login(email, pass);
  };

  const logout = async () => {
    if (accessToken) {
      const refresh = localStorage.getItem("rg_refresh_token") || undefined;
      await apiClient.logout(accessToken, refresh);
    }
    useRemediationStore.getState().setAuthBootstrapping(false);
    useRemediationStore.getState().setOrganizationContext(null);
    eventStreamService.disconnect(true);
    localStorage.removeItem("rg_access_token");
    localStorage.removeItem("rg_refresh_token");
    localStorage.removeItem("rg_active_org_id");
    setAccessToken(null);
    setUser(null);
    setOrganizations([]);
    setActiveOrgState(null);
  };

  const setActiveOrg = (org: Organization) => {
    setActiveOrgState(org);
    localStorage.setItem("rg_active_org_id", org.id);
    eventStreamService.switchOrganization(org.id);
  };

  const refreshProfile = async () => {
    if (accessToken) {
      await loadUserData(accessToken);
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        organizations,
        activeOrg,
        accessToken,
        loading,
        login,
        register,
        logout,
        setActiveOrg,
        refreshProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
