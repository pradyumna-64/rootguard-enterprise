import { API_BASE_URL } from "@/config/api";
import { useEventStreamStore } from "@/stores/event-stream-store";
import { useGovernanceStore } from "@/stores/governance-store";
import { useIncidentStore } from "@/stores/incident-store";
import { useAiReasoningStore } from "@/stores/ai-reasoning-store";
import { useRemediationStore } from "@/stores/remediation-store";

export type RootGuardEventType =
  | "INCIDENT_STATUS_CHANGED"
  | "INCIDENT_SEVERITY_UPDATED"
  | "SERVICE_HEALTH_DEGRADED"
  | "TOPOLOGY_NODE_HEALTH_UPDATED"
  | "RCA_ANALYSIS_COMPLETED"
  | "REMEDIATION_ACTION_UPDATED"
  | "GOVERNANCE_DECISION_SUBMITTED"
  | "GOVERNANCE_AUDIT_LOG_APPENDED"
  | "REMEDIATION_EXECUTION_STARTED"
  | "REMEDIATION_EXECUTION_RETRIED"
  | "REMEDIATION_STEP_COMPLETED"
  | "REMEDIATION_HEALTH_VERIFICATION_PASSED"
  | "REMEDIATION_HEALTH_VERIFICATION_FAILED"
  | "POST_MORTEM_GENERATED"
  | "PREVENTIVE_GUARDRAIL_PROPOSED"
  | "PREVENTIVE_GUARDRAIL_DECISION_SUBMITTED"
  | "PREVENTIVE_GUARDRAIL_ACTIVATED"
  | "PREVENTIVE_GUARDRAIL_DEACTIVATED"
  | "PREVENTIVE_GUARDRAIL_MATCHED"
  | "SLO_CREATED"
  | "SLO_STATUS_CHANGED"
  | "ERROR_BUDGET_EVALUATED"
  | "BURN_RATE_THRESHOLD_CROSSED"
  | "RELIABILITY_POLICY_PROPOSED"
  | "RELIABILITY_POLICY_DECISION_SUBMITTED"
  | "RELIABILITY_SCORE_UPDATED"
  | "CROSS_DOMAIN_CORRELATION_DETECTED"
  | "BLAST_RADIUS_EVALUATED";

export interface RootGuardEventEnvelope<T = any> {
  eventId: string;
  eventType: RootGuardEventType;
  timestamp: string;
  entityType: string;
  entityId: string;
  organizationId: string;
  version: string;
  payload: T;
}

const MAX_DEDUP_SIZE = 500;
const MAX_RECONNECT_ATTEMPTS = 5;

function getStoredJwtToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("auth_token") || localStorage.getItem("rg_access_token");
}

class EventStreamService {
  private abortController: AbortController | null = null;
  private isConnecting = false;
  private reconnectAttempts = 0;
  private reconnectTimer: NodeJS.Timeout | null = null;
  private lastEventId: string | null = null;
  private seenIds = new Set<string>();
  private seenQueue: string[] = [];
  private subscriberCount = 0;
  private currentOrgId: string | null = null;

  public subscribe(orgId?: string): void {
    if (typeof window === "undefined") return;

    if (orgId) {
      this.currentOrgId = orgId;
    } else if (!this.currentOrgId) {
      this.currentOrgId = localStorage.getItem("rg_active_org_id");
    }

    this.subscriberCount++;
    if (this.subscriberCount === 1) {
      this.reconnectAttempts = 0;
      this.connect();
    }
  }

  public switchOrganization(newOrgId: string): void {
    if (typeof window === "undefined") return;

    if (!newOrgId) return;

    if (
      this.currentOrgId === newOrgId &&
      this.subscriberCount > 0 &&
      !this.isConnecting &&
      useEventStreamStore.getState().streamState === "LIVE_STREAM"
    ) {
      return;
    }

    this.currentOrgId = newOrgId;
    useRemediationStore.getState().setOrganizationContext(newOrgId);

    // Disconnect existing stream and clear reconnect timers
    this.disconnect(false);

    // Clear deduplication cache and cursor to prevent cross-organization event contamination
    this.lastEventId = null;
    this.seenIds.clear();
    this.seenQueue = [];

    // Reconnect if there are active subscribers
    if (this.subscriberCount > 0) {
      this.reconnectAttempts = 0;
      this.connect();
    }
  }

  public unsubscribe(): void {
    if (typeof window === "undefined") return;

    if (this.subscriberCount > 0) {
      this.subscriberCount--;
    }

    if (this.subscriberCount === 0) {
      this.disconnect(true);
    }
  }

  public disconnect(intentional = false): void {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }

    if (this.abortController) {
      this.abortController.abort();
      this.abortController = null;
    }

    this.isConnecting = false;

    if (intentional) {
      useEventStreamStore.getState().setStreamState("OFFLINE");
    }
  }

  private async connect(): Promise<void> {
    if (this.isConnecting) return;
    this.isConnecting = true;

    const token = getStoredJwtToken();
    if (!token) {
      useEventStreamStore.getState().setStreamState("OFFLINE");
      this.isConnecting = false;
      return;
    }

    if (!this.currentOrgId) {
      this.currentOrgId = localStorage.getItem("rg_active_org_id");
    }

    if (!this.currentOrgId) {
      console.warn("[EventStreamService] No active organization selected. Deferring stream connection.");
      useEventStreamStore.getState().setStreamState("OFFLINE");
      this.isConnecting = false;
      return;
    }

    this.abortController = new AbortController();
    const headers: Record<string, string> = {
      Authorization: `Bearer ${token}`,
      Accept: "text/event-stream",
    };

    if (this.lastEventId) {
      headers["Last-Event-ID"] = this.lastEventId;
    }

    try {
      const streamUrl = `${API_BASE_URL}/events/stream?organization_id=${encodeURIComponent(this.currentOrgId)}`;
      const response = await fetch(streamUrl, {
        headers,
        signal: this.abortController.signal,
      });

      if (!response.ok || !response.body) {
        if (response.status === 401 || response.status === 403) {
          console.warn(`[EventStreamService] Authentication or organization authorization failed (HTTP ${response.status}). Switching to polling.`);
          useEventStreamStore.getState().setStreamState("OFFLINE");
          return;
        }
        throw new Error(`SSE HTTP Error ${response.status}`);
      }

      // Successful connection
      this.reconnectAttempts = 0;
      this.isConnecting = false;
      useEventStreamStore.getState().setStreamState("LIVE_STREAM");

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n\n");
        buffer = lines.pop() || "";

        for (const block of lines) {
          this.parseAndDispatchBlock(block);
        }
      }
    } catch (err: any) {
      this.isConnecting = false;
      if (err?.name === "AbortError") return;

      this.handleDisconnectAndReconnect();
    }
  }

  private handleDisconnectAndReconnect(): void {
    if (this.subscriberCount === 0) return;

    if (this.reconnectAttempts < MAX_RECONNECT_ATTEMPTS) {
      this.reconnectAttempts++;
      useEventStreamStore.getState().setStreamState("RECONNECTING");

      const delayMs = Math.min(1000 * Math.pow(2, this.reconnectAttempts - 1), 16000);
      this.reconnectTimer = setTimeout(() => {
        this.connect();
      }, delayMs);
    } else {
      console.warn("[EventStreamService] Max reconnect attempts reached. Switching to REST polling fallback.");
      useEventStreamStore.getState().setStreamState("OFFLINE");
    }
  }

  private parseAndDispatchBlock(block: string): void {
    if (block.startsWith(":keepalive")) return;

    let id: string | null = null;
    let eventType: RootGuardEventType | null = null;
    let dataStr: string | null = null;

    const lines = block.split("\n");
    for (const line of lines) {
      if (line.startsWith("id: ")) id = line.substring(4).trim();
      else if (line.startsWith("event: ")) eventType = line.substring(7).trim() as RootGuardEventType;
      else if (line.startsWith("data: ")) dataStr = line.substring(6).trim();
    }

    if (id) this.lastEventId = id;

    if (id && this.seenIds.has(id)) return; // Bounded dedup check

    if (id) {
      this.seenIds.add(id);
      this.seenQueue.push(id);
      if (this.seenQueue.length > MAX_DEDUP_SIZE) {
        const oldest = this.seenQueue.shift();
        if (oldest) this.seenIds.delete(oldest);
      }
    }

    if (eventType && dataStr) {
      try {
        const parsed = JSON.parse(dataStr) as RootGuardEventEnvelope;
        this.dispatchEventToStores(parsed);
      } catch {
        // Ignore malformed payloads silently
      }
    }
  }

  private dispatchEventToStores(envelope: RootGuardEventEnvelope): void {
    switch (envelope.eventType) {
      case "INCIDENT_STATUS_CHANGED":
        useIncidentStore.getState().loadIncidentsFromAdapter();
        useRemediationStore.getState().handleStreamEvent(envelope);
        break;

      case "INCIDENT_SEVERITY_UPDATED":
        useIncidentStore.getState().loadIncidentsFromAdapter();
        break;

      case "REMEDIATION_EXECUTION_RETRIED":
      case "REMEDIATION_EXECUTION_STARTED":
      case "REMEDIATION_STEP_COMPLETED":
      case "REMEDIATION_HEALTH_VERIFICATION_PASSED":
      case "REMEDIATION_HEALTH_VERIFICATION_FAILED":
        useRemediationStore.getState().handleStreamEvent(envelope);
        break;

      case "GOVERNANCE_DECISION_SUBMITTED":
      case "GOVERNANCE_AUDIT_LOG_APPENDED":
        useGovernanceStore.getState().loadGovernanceFromAdapter();
        break;

      case "RCA_ANALYSIS_COMPLETED":
        useAiReasoningStore.getState().loadRcaFromAdapter(envelope.entityId);
        break;

      default:
        break;
    }
  }
}

export const eventStreamService = new EventStreamService();
