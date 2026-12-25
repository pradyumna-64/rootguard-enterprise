/**
 * Project Management & Business Flow Studio API Client
 */

import { API_BASE_URL } from "@/config/api";
const API_PREFIX = "";

export interface Project {
  id: string;
  organization_id: string;
  name: string;
  description?: string;
  created_at: string;
  updated_at: string;
}

export interface Environment {
  id: string;
  project_id: string;
  name: string;
  environment_type: string;
  region?: string;
  created_at: string;
  updated_at: string;
}

export interface Service {
  id: string;
  environment_id: string;
  name: string;
  service_type: string;
  criticality: string;
  health_status: string;
  endpoint_url?: string;
  metadata_json?: Record<string, any>;
  created_at: string;
  updated_at: string;
}

export interface ServiceConnection {
  id: string;
  business_flow_id: string;
  source_service_id: string;
  target_service_id: string;
  connection_type: string;
  max_latency_ms: number;
  created_at: string;
}

export interface BusinessFlow {
  id: string;
  environment_id: string;
  name: string;
  description?: string;
  sla_max_latency_ms: number;
  version: number;
  status: string;
  is_active: boolean;
  graph_layout_json?: {
    nodes?: any[];
    edges?: any[];
  };
  created_by?: string;
  updated_by?: string;
  created_at: string;
  updated_at: string;
}

class ProjectApiClient {
  private getHeaders(token?: string | null): HeadersInit {
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
    };
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
    return headers;
  }

  // --- Projects ---
  async listProjects(token: string, orgId: string): Promise<Project[]> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/projects?organization_id=${orgId}`, {
      method: "GET",
      headers: this.getHeaders(token),
    });
    if (!res.ok) throw new Error("Failed to fetch projects");
    return res.json();
  }

  async createProject(token: string, orgId: string, name: string, description?: string): Promise<Project> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/projects`, {
      method: "POST",
      headers: this.getHeaders(token),
      body: JSON.stringify({ organization_id: orgId, name, description }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Failed to create project" }));
      throw new Error(err.detail || "Failed to create project");
    }
    return res.json();
  }

  async updateProject(token: string, projectId: string, name?: string, description?: string): Promise<Project> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/projects/${projectId}`, {
      method: "PUT",
      headers: this.getHeaders(token),
      body: JSON.stringify({ name, description }),
    });
    if (!res.ok) throw new Error("Failed to update project");
    return res.json();
  }

  async deleteProject(token: string, projectId: string): Promise<void> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/projects/${projectId}`, {
      method: "DELETE",
      headers: this.getHeaders(token),
    });
    if (!res.ok) throw new Error("Failed to delete project");
  }

  // --- Environments ---
  async listEnvironments(token: string, projectId: string): Promise<Environment[]> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/environments?project_id=${projectId}`, {
      method: "GET",
      headers: this.getHeaders(token),
    });
    if (!res.ok) throw new Error("Failed to fetch environments");
    return res.json();
  }

  async createEnvironment(token: string, projectId: string, name: string, envType = "DEV", region = "us-east-1"): Promise<Environment> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/environments`, {
      method: "POST",
      headers: this.getHeaders(token),
      body: JSON.stringify({ project_id: projectId, name, environment_type: envType, region }),
    });
    if (!res.ok) throw new Error("Failed to create environment");
    return res.json();
  }

  async updateEnvironment(token: string, envId: string, name?: string, envType?: string, region?: string): Promise<Environment> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/environments/${envId}`, {
      method: "PUT",
      headers: this.getHeaders(token),
      body: JSON.stringify({ name, environment_type: envType, region }),
    });
    if (!res.ok) throw new Error("Failed to update environment");
    return res.json();
  }

  async deleteEnvironment(token: string, envId: string): Promise<void> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/environments/${envId}`, {
      method: "DELETE",
      headers: this.getHeaders(token),
    });
    if (!res.ok) throw new Error("Failed to delete environment");
  }

  // --- Services ---
  async listServices(token: string, envId: string): Promise<Service[]> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/services?environment_id=${envId}`, {
      method: "GET",
      headers: this.getHeaders(token),
    });
    if (!res.ok) throw new Error("Failed to fetch services");
    return res.json();
  }

  async createService(
    token: string,
    envId: string,
    name: string,
    serviceType = "MICROSERVICE",
    criticality = "MEDIUM",
    healthStatus = "UNKNOWN",
    endpointUrl?: string
  ): Promise<Service> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/services`, {
      method: "POST",
      headers: this.getHeaders(token),
      body: JSON.stringify({
        environment_id: envId,
        name,
        service_type: serviceType,
        criticality,
        health_status: healthStatus,
        endpoint_url: endpointUrl,
      }),
    });
    if (!res.ok) throw new Error("Failed to create service");
    return res.json();
  }

  // --- Business Flows ---
  async listBusinessFlows(token: string, envId: string): Promise<BusinessFlow[]> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/business-flows?environment_id=${envId}`, {
      method: "GET",
      headers: this.getHeaders(token),
    });
    if (!res.ok) throw new Error("Failed to fetch business flows");
    return res.json();
  }

  async getBusinessFlow(token: string, flowId: string): Promise<BusinessFlow> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/business-flows/${flowId}`, {
      method: "GET",
      headers: this.getHeaders(token),
    });
    if (!res.ok) throw new Error("Failed to fetch business flow");
    return res.json();
  }

  async createBusinessFlow(
    token: string,
    envId: string,
    name: string,
    description?: string,
    templateType = "BLANK",
    slaMaxLatencyMs = 1000
  ): Promise<BusinessFlow> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/business-flows`, {
      method: "POST",
      headers: this.getHeaders(token),
      body: JSON.stringify({
        environment_id: envId,
        name,
        description,
        template_type: templateType,
        sla_max_latency_ms: slaMaxLatencyMs,
        version: 1,
        status: "DRAFT",
      }),
    });
    if (!res.ok) throw new Error("Failed to create business flow");
    return res.json();
  }

  async updateBusinessFlow(
    token: string,
    flowId: string,
    updates: {
      name?: string;
      description?: string;
      sla_max_latency_ms?: number;
      version?: number;
      status?: string;
      is_active?: boolean;
      graph_layout_json?: Record<string, any>;
    }
  ): Promise<BusinessFlow> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/business-flows/${flowId}`, {
      method: "PUT",
      headers: this.getHeaders(token),
      body: JSON.stringify(updates),
    });
    if (!res.ok) throw new Error("Failed to update business flow");
    return res.json();
  }

  async updateBusinessFlowGraph(
    token: string,
    flowId: string,
    graphJson: Record<string, any>,
    status?: string
  ): Promise<BusinessFlow> {
    const body: Record<string, any> = { graph_layout_json: graphJson };
    if (status) body.status = status;

    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/business-flows/${flowId}`, {
      method: "PUT",
      headers: this.getHeaders(token),
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error("Failed to save flow graph");
    return res.json();
  }

  async deleteBusinessFlow(token: string, flowId: string): Promise<void> {
    const res = await fetch(`${API_BASE_URL}${API_PREFIX}/business-flows/${flowId}`, {
      method: "DELETE",
      headers: this.getHeaders(token),
    });
    if (!res.ok) throw new Error("Failed to delete business flow");
  }
}

export const projectApiClient = new ProjectApiClient();
