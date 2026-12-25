import { create } from "zustand";
import type {
  PolicyGuardrail,
  ApprovalRequest,
  AuditEvent,
  AuditEventType,
} from "@/types/governance";

export interface GovernanceState {
  guardrails: PolicyGuardrail[];
  approvalRequests: ApprovalRequest[];
  auditEvents: AuditEvent[];
  selectedRequestId: string | null;
  isApprovalModalOpen: boolean;
  filterEventType: AuditEventType | "ALL";
  emergencyBrakeActive: boolean;
  isLiveBackend: boolean;

  selectRequest: (id: string | null) => void;
  openApprovalModal: (id: string) => void;
  closeApprovalModal: () => void;
  approveRequest: (id: string, reviewer: string, justification: string) => void;
  rejectRequest: (id: string, reviewer: string, reason: string) => void;
  toggleGuardrail: (id: string) => void;
  toggleEmergencyBrake: () => void;
  setFilterEventType: (type: AuditEventType | "ALL") => void;
  loadGovernanceFromAdapter: () => Promise<void>;
}

export const useGovernanceStore = create<GovernanceState>((set, get) => ({
  guardrails: [],
  approvalRequests: [],
  auditEvents: [],
  selectedRequestId: null,
  isApprovalModalOpen: false,
  filterEventType: "ALL",
  emergencyBrakeActive: false,
  isLiveBackend: false,

  selectRequest: (id) => set({ selectedRequestId: id }),

  openApprovalModal: (id) =>
    set({
      selectedRequestId: id,
      isApprovalModalOpen: true,
    }),

  closeApprovalModal: () =>
    set({
      isApprovalModalOpen: false,
    }),

  approveRequest: (id, reviewer, justification) => {
    const now = new Date().toISOString();
    const state = get();
    const req = state.approvalRequests.find((r) => r.id === id);

    if (!req) return;

    // Trigger API adapter submission
    import("@/services/adapters/governance-adapter").then(({ GovernanceAdapter }) => {
      GovernanceAdapter.submitDecision(id, "APPROVE", reviewer, justification);
    });

    const updatedRequests = state.approvalRequests.map((r) =>
      r.id === id
        ? {
            ...r,
            status: "APPROVED" as const,
            reviewedBy: reviewer,
            reviewedAt: now,
            reviewDecision: "APPROVED" as const,
            approvalJustification: justification,
            updatedAt: now,
          }
        : r
    );

    const newAuditEvent: AuditEvent = {
      id: `AUD-LOG-${Math.floor(10000 + Math.random() * 90000)}`,
      timestamp: now,
      eventType: "APPROVAL_GRANTED",
      actor: reviewer || "Authorized Administrator",
      incidentId: req.incidentId,
      remediationPlanId: req.remediationPlanId,
      action: `Approved HITL action: ${req.actionTitle}`,
      outcome: "SUCCESS",
      simulatedIntegrityHash: `Simulated HMAC sha256:${Math.random()
        .toString(16)
        .substring(2, 12)}${Math.random().toString(16).substring(2, 12)}`,
      summary: `Approved request ${req.id} for service ${req.serviceName}. Justification: ${justification}`,
      createdAt: now,
      updatedAt: now,
    };

    set({
      approvalRequests: updatedRequests,
      auditEvents: [newAuditEvent, ...state.auditEvents],
      isApprovalModalOpen: false,
    });
  },

  rejectRequest: (id, reviewer, reason) => {
    const now = new Date().toISOString();
    const state = get();
    const req = state.approvalRequests.find((r) => r.id === id);

    if (!req) return;

    // Trigger API adapter submission
    import("@/services/adapters/governance-adapter").then(({ GovernanceAdapter }) => {
      GovernanceAdapter.submitDecision(id, "REJECT", reviewer, reason);
    });

    const updatedRequests = state.approvalRequests.map((r) =>
      r.id === id
        ? {
            ...r,
            status: "REJECTED" as const,
            reviewedBy: reviewer,
            reviewedAt: now,
            reviewDecision: "REJECTED" as const,
            rejectionReason: reason,
            updatedAt: now,
          }
        : r
    );

    const newAuditEvent: AuditEvent = {
      id: `AUD-LOG-${Math.floor(10000 + Math.random() * 90000)}`,
      timestamp: now,
      eventType: "APPROVAL_REJECTED",
      actor: reviewer || "Authorized Administrator",
      incidentId: req.incidentId,
      remediationPlanId: req.remediationPlanId,
      action: `Rejected HITL action: ${req.actionTitle}`,
      outcome: "REJECTED",
      simulatedIntegrityHash: `Simulated HMAC sha256:${Math.random()
        .toString(16)
        .substring(2, 12)}${Math.random().toString(16).substring(2, 12)}`,
      summary: `Rejected request ${req.id} for service ${req.serviceName}. Reason: ${reason}`,
      createdAt: now,
      updatedAt: now,
    };

    set({
      approvalRequests: updatedRequests,
      auditEvents: [newAuditEvent, ...state.auditEvents],
      isApprovalModalOpen: false,
    });
  },

  toggleGuardrail: (id) => {
    const now = new Date().toISOString();
    const state = get();
    const guardrail = state.guardrails.find((g) => g.id === id);

    if (!guardrail) return;

    const nextState = !guardrail.isActive;
    const updatedGuardrails = state.guardrails.map((g) =>
      g.id === id ? { ...g, isActive: nextState, updatedAt: now } : g
    );

    const newAuditEvent: AuditEvent = {
      id: `AUD-LOG-${Math.floor(10000 + Math.random() * 90000)}`,
      timestamp: now,
      eventType: "POLICY_EVALUATED",
      actor: "SRE Platform Administrator",
      incidentId: "INC-SYSTEM",
      remediationPlanId: "PLAN-SYSTEM",
      policyId: guardrail.id,
      action: `Toggled policy guardrail ${guardrail.name} to ${nextState ? "ACTIVE" : "INACTIVE"}`,
      outcome: "SIMULATED",
      simulatedIntegrityHash: `Simulated HMAC sha256:${Math.random()
        .toString(16)
        .substring(2, 12)}${Math.random().toString(16).substring(2, 12)}`,
      summary: `Policy ${guardrail.id} (${guardrail.name}) state set to ${nextState ? "ACTIVE" : "INACTIVE"}.`,
      createdAt: now,
      updatedAt: now,
    };

    set({
      guardrails: updatedGuardrails,
      auditEvents: [newAuditEvent, ...state.auditEvents],
    });
  },

  toggleEmergencyBrake: () => {
    const now = new Date().toISOString();
    const state = get();
    const nextBrakeState = !state.emergencyBrakeActive;

    const newAuditEvent: AuditEvent = {
      id: `AUD-LOG-${Math.floor(10000 + Math.random() * 90000)}`,
      timestamp: now,
      eventType: "EMERGENCY_BRAKE_ACTIVATED",
      actor: "Incident Commander (Demonstration Switch)",
      incidentId: "INC-GLOBAL-SAFETY",
      remediationPlanId: "PLAN-GLOBAL-SAFETY",
      action: nextBrakeState
        ? "Activated Global Emergency Guardrail Brake"
        : "Deactivated Global Emergency Guardrail Brake",
      outcome: "SIMULATED",
      simulatedIntegrityHash: `Simulated HMAC sha256:${Math.random()
        .toString(16)
        .substring(2, 12)}${Math.random().toString(16).substring(2, 12)}`,
      summary: nextBrakeState
        ? "Demonstration global emergency brake engaged — all autonomous actions halted."
        : "Demonstration global emergency brake disengaged — autonomous guardrails resumed.",
      createdAt: now,
      updatedAt: now,
    };

    set({
      emergencyBrakeActive: nextBrakeState,
      auditEvents: [newAuditEvent, ...state.auditEvents],
    });
  },

  setFilterEventType: (type) => set({ filterEventType: type }),

  loadGovernanceFromAdapter: async () => {
    try {
      const { GovernanceAdapter } = await import("@/services/adapters/governance-adapter");
      const result = await GovernanceAdapter.fetchGovernanceState();
      set({
        guardrails: result.policyGuardrails || [],
        approvalRequests: result.approvalRequests || [],
        auditEvents: result.auditEvents || [],
        isLiveBackend: result.isLiveBackend,
      });
    } catch {
      set({ isLiveBackend: false });
    }
  },
}));


