import { create } from "zustand";
import { ApiError, NetworkError } from "@/lib/api-client";
import { RemediationAdapter } from "@/services/adapters/remediation-adapter";
import { useDemoStore } from "@/stores/demo-store";
import {
  applyExecutionRecordToPlan,
  mapBackendRemediationToFrontend,
  type BackendExecutionRecordDTO,
} from "@/services/mappers/remediation-mapper";
import type { RemediationPlan, RemediationActionStatus } from "@/types/remediation";

export interface StreamEventInput {
  eventId: string;
  eventType: string;
  timestamp: string;
  entityType: string;
  entityId: string;
  organizationId?: string;
  payload?: Record<string, any>;
}

export interface RemediationStoreDeps {
  fetchPlan?: typeof RemediationAdapter.fetchRemediationPlan;
  retryExecution?: typeof RemediationAdapter.retryExecution;
  isDemoMode?: () => boolean;
}

export interface RemediationState {
  plans: RemediationPlan[];
  activePlanId: string | null;
  selectedActionId: string | null;
  activePhaseFilter: "all" | "immediate" | "short_term" | "long_term";
  isLiveBackend: boolean;
  isLoading: boolean;
  isRetrying: boolean;
  retryError: string | null;
  retryNotice: string | null;
  activeIncidentId: string | null;
  activeServiceName: string | null;
  activeOrgId: string | null;
  fetchSeq: number;
  minAcceptableFetchSeq: number;
  lastEventTimestampMs: number;
  seenStreamEventIds: string[];
  isAuthBootstrapping: boolean;
  pendingBootstrapLoad: {
    reqSeq: number;
    incidentId: string;
    serviceName: string;
    background: boolean;
    deps?: RemediationStoreDeps;
  } | null;

  selectPlan: (id: string | null) => void;
  selectAction: (id: string | null) => void;
  setPhaseFilter: (filter: "all" | "immediate" | "short_term" | "long_term") => void;
  setAuthBootstrapping: (bootstrapping: boolean) => void;
  setOrganizationContext: (orgId: string | null) => void;
  clearRetryFeedback: () => void;
  updateActionStatus: (
    planId: string,
    actionId: string,
    status: RemediationActionStatus
  ) => void;
  triggerPlanRollback: (planId: string) => void;
  loadPlanFromAdapter: (
    incidentId?: string,
    serviceName?: string,
    options?: { background?: boolean; deps?: RemediationStoreDeps }
  ) => Promise<void>;
  refreshActivePlan: (options?: { background?: boolean; deps?: RemediationStoreDeps }) => Promise<void>;
  retryExecution: (
    executionId: string,
    reason?: string,
    deps?: RemediationStoreDeps
  ) => Promise<boolean>;
  handleStreamEvent: (
    envelope: StreamEventInput,
    deps?: RemediationStoreDeps
  ) => Promise<void>;
}

const MAX_SEEN_STREAM_EVENTS = 250;
const RELEVANT_REMEDIATION_EVENTS = new Set([
  "REMEDIATION_EXECUTION_RETRIED",
  "REMEDIATION_EXECUTION_STARTED",
  "REMEDIATION_STEP_COMPLETED",
  "REMEDIATION_HEALTH_VERIFICATION_PASSED",
  "REMEDIATION_HEALTH_VERIFICATION_FAILED",
  "INCIDENT_STATUS_CHANGED",
]);

function extractErrorMessage(err: unknown): string {
  if (err instanceof ApiError || err instanceof NetworkError) {
    return err.message;
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return "Failed to retry remediation execution.";
}

export const useRemediationStore = create<RemediationState>((set, get) => ({
  plans: [],
  activePlanId: null,
  selectedActionId: null,
  activePhaseFilter: "all",
  isLiveBackend: false,
  isLoading: false,
  isRetrying: false,
  retryError: null,
  retryNotice: null,
  activeIncidentId: null,
  activeServiceName: null,
  activeOrgId: null,
  fetchSeq: 0,
  minAcceptableFetchSeq: 0,
  lastEventTimestampMs: 0,
  seenStreamEventIds: [],
  isAuthBootstrapping: false,
  pendingBootstrapLoad: null,

  selectPlan: (id: string | null) => {
    set({
      activePlanId: id,
      selectedActionId: null,
      activePhaseFilter: "all",
    });
  },

  selectAction: (id: string | null) => {
    set({ selectedActionId: id });
  },

  setPhaseFilter: (filter) => {
    set({ activePhaseFilter: filter });
  },

  setAuthBootstrapping: (bootstrapping: boolean) => {
    const state = get();
    if (
      state.isAuthBootstrapping === bootstrapping &&
      (bootstrapping || state.pendingBootstrapLoad === null)
    ) {
      return;
    }
    set({
      isAuthBootstrapping: bootstrapping,
      pendingBootstrapLoad: bootstrapping ? state.pendingBootstrapLoad : null,
    });
  },

  setOrganizationContext: (orgId: string | null) => {
    const current = get().activeOrgId;
    if (current === orgId) return;
    const isInitialAuthBootstrap = current === null && orgId !== null;
    const pendingLoad =
      isInitialAuthBootstrap && get().isAuthBootstrapping ? get().pendingBootstrapLoad : null;
    const nextSeq = get().fetchSeq + 1;
    set({
      activeOrgId: orgId,
      plans: [],
      activePlanId: null,
      selectedActionId: null,
      activeIncidentId: pendingLoad ? pendingLoad.incidentId : null,
      activeServiceName: pendingLoad ? pendingLoad.serviceName || null : null,
      isLoading: Boolean(pendingLoad),
      isRetrying: false,
      retryError: null,
      retryNotice: null,
      fetchSeq: nextSeq,
      minAcceptableFetchSeq: nextSeq + 1,
      lastEventTimestampMs: 0,
      seenStreamEventIds: [],
      pendingBootstrapLoad: null,
    });

    if (pendingLoad) {
      void get().loadPlanFromAdapter(pendingLoad.incidentId, pendingLoad.serviceName, {
        background: pendingLoad.background,
        deps: pendingLoad.deps,
      });
    }
  },

  clearRetryFeedback: () => {
    set({ retryError: null, retryNotice: null });
  },

  updateActionStatus: (planId, actionId, status) => {
    set((state) => ({
      plans: state.plans.map((plan) => {
        if (plan.id !== planId) return plan;
        const updatedActions = plan.actions.map((act) =>
          act.id === actionId ? { ...act, status } : act
        );
        const hasExecuting = updatedActions.some(
          (a) => a.status === "EXECUTION_SIMULATED" || a.status === "APPROVED"
        );
        const allCompleted = updatedActions.every((a) => a.status === "COMPLETED");
        const planStatus = allCompleted
          ? "COMPLETED"
          : hasExecuting
          ? "EXECUTION_SIMULATED"
          : plan.status;

        return { ...plan, actions: updatedActions, status: planStatus };
      }),
    }));
  },

  triggerPlanRollback: (planId) => {
    set((state) => ({
      plans: state.plans.map((plan) => {
        if (plan.id !== planId) return plan;
        const updatedCriteria = plan.validationCriteria.map((val) => ({
          ...val,
          currentStatus: "FAILED" as const,
        }));
        return {
          ...plan,
          status: "ROLLBACK_REQUIRED" as const,
          validationCriteria: updatedCriteria,
        };
      }),
    }));
  },

  loadPlanFromAdapter: async (
    incidentId: string = "",
    serviceName: string = "",
    options?: { background?: boolean; deps?: RemediationStoreDeps }
  ) => {
    const isDemoMode = options?.deps?.isDemoMode
      ? options.deps.isDemoMode()
      : useDemoStore.getState().isDemoMode;

    if (!incidentId && !isDemoMode) {
      set({
        plans: [],
        activePlanId: null,
        selectedActionId: null,
        activeIncidentId: null,
        activeServiceName: null,
        pendingBootstrapLoad: null,
        isLoading: false,
      });
      return;
    }

    const targetInc = incidentId || (isDemoMode ? "INC-9041" : "");
    if (!targetInc) {
      set({
        plans: [],
        activePlanId: null,
        selectedActionId: null,
        activeIncidentId: null,
        activeServiceName: null,
        pendingBootstrapLoad: null,
        isLoading: false,
      });
      return;
    }

    const reqSeq = get().fetchSeq + 1;
    const background = Boolean(options?.background);
    const startOrgId = get().activeOrgId;
    const prevIncidentId = get().activeIncidentId;
    const isSameIncident = prevIncidentId === targetInc;
    const resolvedInitialService =
      serviceName || (isSameIncident ? get().activeServiceName : null) || null;
    const canTrackBootstrap =
      startOrgId === null && !isDemoMode && get().isAuthBootstrapping === true;

    set({
      fetchSeq: reqSeq,
      activeIncidentId: targetInc,
      activeServiceName: resolvedInitialService,
      pendingBootstrapLoad: canTrackBootstrap
        ? {
            reqSeq,
            incidentId: targetInc,
            serviceName,
            background,
            deps: options?.deps,
          }
        : null,
      ...(background ? {} : { isLoading: true }),
    });

    const fetcher = options?.deps?.fetchPlan || RemediationAdapter.fetchRemediationPlan;

    try {
      const result = await fetcher(targetInc, serviceName);
      const latestState = get();

      // Reject stale out-of-order HTTP responses (newer retry mutation, newer request, org change, or incident change)
      if (
        reqSeq < latestState.minAcceptableFetchSeq ||
        reqSeq < latestState.fetchSeq ||
        latestState.activeOrgId !== startOrgId ||
        (latestState.activeIncidentId && latestState.activeIncidentId !== targetInc)
      ) {
        return;
      }

      if (result.data) {
        set({
          plans: [result.data],
          activePlanId: result.data.id,
          selectedActionId: result.data.actions[0]?.id || null,
          activeServiceName: result.data.serviceName || resolvedInitialService || null,
          isLiveBackend: result.isLiveBackend,
          isLoading: false,
        });
      } else if (isDemoMode) {
        const fallbackPlan = mapBackendRemediationToFrontend(
          {},
          targetInc || "INC-9041",
          serviceName || "payment-gateway"
        );
        set({
          plans: [fallbackPlan],
          activePlanId: fallbackPlan.id,
          selectedActionId: fallbackPlan.actions[0]?.id || null,
          activeServiceName: fallbackPlan.serviceName || resolvedInitialService || null,
          isLiveBackend: result.isLiveBackend,
          isLoading: false,
        });
      } else {
        set({
          plans: [],
          activePlanId: null,
          selectedActionId: null,
          activeServiceName: serviceName || null,
          isLiveBackend: result.isLiveBackend,
          isLoading: false,
        });
      }
    } catch {
      const latestState = get();
      const shouldClearPending = latestState.pendingBootstrapLoad?.reqSeq === reqSeq;
      if (
        reqSeq < latestState.minAcceptableFetchSeq ||
        reqSeq < latestState.fetchSeq ||
        latestState.activeOrgId !== startOrgId
      ) {
        if (shouldClearPending) {
          set({ pendingBootstrapLoad: null });
        }
        return;
      }
      if (isDemoMode) {
        try {
          const fallbackPlan = mapBackendRemediationToFrontend(
            {},
            targetInc || "INC-9041",
            serviceName || "payment-gateway"
          );
          set({
            plans: [fallbackPlan],
            activePlanId: fallbackPlan.id,
            selectedActionId: fallbackPlan.actions[0]?.id || null,
            activeServiceName: fallbackPlan.serviceName || serviceName || null,
            ...(shouldClearPending ? { pendingBootstrapLoad: null } : {}),
            isLiveBackend: false,
            isLoading: false,
          });
        } catch {
          set({
            plans: [],
            activePlanId: null,
            selectedActionId: null,
            activeServiceName: serviceName || null,
            ...(shouldClearPending ? { pendingBootstrapLoad: null } : {}),
            isLiveBackend: false,
            isLoading: false,
          });
        }
      } else {
        set({
          plans: [],
          activePlanId: null,
          selectedActionId: null,
          activeServiceName: serviceName || null,
          ...(shouldClearPending ? { pendingBootstrapLoad: null } : {}),
          isLiveBackend: false,
          isLoading: false,
        });
      }
    }
  },

  refreshActivePlan: async (options?: { background?: boolean; deps?: RemediationStoreDeps }) => {
    const state = get();
    const activePlan = state.plans.find((p) => p.id === state.activePlanId) ?? state.plans[0];
    const targetInc = state.activeIncidentId || activePlan?.incidentId;
    if (!targetInc) return;
    const targetSvc = state.activeServiceName || activePlan?.serviceName || "";
    await get().loadPlanFromAdapter(targetInc, targetSvc, {
      background: options?.background ?? true,
      deps: options?.deps,
    });
  },

  retryExecution: async (
    executionId: string,
    reason?: string,
    deps?: RemediationStoreDeps
  ): Promise<boolean> => {
    if (!executionId || get().isRetrying) {
      return false;
    }

    const startOrgId = get().activeOrgId;
    set({
      isRetrying: true,
      retryError: null,
      retryNotice: null,
    });

    const retryCaller = deps?.retryExecution || RemediationAdapter.retryExecution;

    try {
      const record: BackendExecutionRecordDTO = await retryCaller(executionId, reason);

      if (get().activeOrgId !== startOrgId) {
        return false;
      }

      const nextMinSeq = get().fetchSeq + 1;
      const serverTsMs = Date.parse(record.updated_at || record.last_heartbeat || "");
      const updatedPlans = get().plans.map((p) =>
        p.executionRecordId === executionId || p.incidentId === record.incident_id
          ? applyExecutionRecordToPlan(p, record)
          : p
      );

      set({
        plans: updatedPlans,
        isRetrying: false,
        retryError: null,
        retryNotice: `Retry #${record.retry_count}/${record.max_retries} accepted (${record.status}).`,
        minAcceptableFetchSeq: nextMinSeq,
        fetchSeq: nextMinSeq,
        lastEventTimestampMs: Number.isFinite(serverTsMs)
          ? Math.max(get().lastEventTimestampMs, serverTsMs)
          : get().lastEventTimestampMs,
      });

      await get().loadPlanFromAdapter(
        record.incident_id,
        get().activeServiceName || "",
        { background: true, deps }
      );
      return true;
    } catch (err: unknown) {
      if (get().activeOrgId !== startOrgId) {
        return false;
      }
      set({
        isRetrying: false,
        retryError: extractErrorMessage(err),
        retryNotice: null,
      });
      return false;
    }
  },

  handleStreamEvent: async (envelope: StreamEventInput, deps?: RemediationStoreDeps) => {
    if (!RELEVANT_REMEDIATION_EVENTS.has(envelope.eventType)) {
      return;
    }

    const state = get();
    if (envelope.eventId && state.seenStreamEventIds.includes(envelope.eventId)) {
      return;
    }

    const envelopeOrgId =
      typeof envelope.organizationId === "string" ? envelope.organizationId.trim() : "";
    if (state.activeOrgId && (!envelopeOrgId || envelopeOrgId !== state.activeOrgId)) {
      return;
    }

    const activePlan = state.plans.find((p) => p.id === state.activePlanId) ?? state.plans[0];
    const targetInc = state.activeIncidentId || activePlan?.incidentId;
    if (!targetInc && !activePlan) {
      return;
    }

    const payloadInc = envelope.payload?.incident_id;
    const payloadExec = envelope.payload?.execution_id;
    const matchesIncident = Boolean(
      (payloadInc && payloadInc === targetInc) ||
        (envelope.entityType === "INCIDENT" && envelope.entityId === targetInc)
    );
    const matchesPlan = Boolean(
      activePlan &&
        ((envelope.entityType === "REMEDIATION_PLAN" && envelope.entityId === activePlan.id) ||
          (payloadExec && payloadExec === activePlan.executionRecordId))
    );

    if (!matchesIncident && !matchesPlan) {
      return;
    }

    const eventTsMs = Date.parse(envelope.timestamp);
    if (Number.isFinite(eventTsMs) && eventTsMs < state.lastEventTimestampMs) {
      return;
    }

    const nextSeen = envelope.eventId
      ? [...state.seenStreamEventIds, envelope.eventId].slice(-MAX_SEEN_STREAM_EVENTS)
      : state.seenStreamEventIds;

    set({
      seenStreamEventIds: nextSeen,
      lastEventTimestampMs: Number.isFinite(eventTsMs)
        ? Math.max(state.lastEventTimestampMs, eventTsMs)
        : state.lastEventTimestampMs,
    });

    await get().loadPlanFromAdapter(
      targetInc || activePlan!.incidentId,
      state.activeServiceName || activePlan?.serviceName || "",
      { background: true, deps }
    );
  },
}));
