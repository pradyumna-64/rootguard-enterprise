"use client";

import React, { useState, useEffect } from "react";
import { useGovernanceStore } from "@/stores/governance-store";

/**
 * ApprovalRequestModal — Sprint F5.6
 *
 * Slide-over modal dialog for Human-in-the-Loop (HITL) multi-signature sign-off.
 * Prompts reviewer for identity and justification, updating request state and logging audit events.
 */
export function ApprovalRequestModal() {
  const {
    approvalRequests,
    selectedRequestId,
    isApprovalModalOpen,
    closeApprovalModal,
    approveRequest,
    rejectRequest,
  } = useGovernanceStore();

  const [reviewerName, setReviewerName] = useState("alex.rivers@enterprise.io (SRE Lead)");
  const [justification, setJustification] = useState("");
  const [rejectionReason, setRejectionReason] = useState("");
  const [mode, setMode] = useState<"APPROVE" | "REJECT">("APPROVE");

  const activeRequest = approvalRequests.find((r) => r.id === selectedRequestId);

  // Escape key handler
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && isApprovalModalOpen) {
        closeApprovalModal();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isApprovalModalOpen, closeApprovalModal]);

  if (!isApprovalModalOpen || !activeRequest) {
    return null;
  }

  const handleConfirm = (e: React.FormEvent) => {
    e.preventDefault();
    if (mode === "APPROVE") {
      approveRequest(
        activeRequest.id,
        reviewerName || "Authorized Administrator",
        justification || "Action verified compliant with production safety thresholds."
      );
    } else {
      rejectRequest(
        activeRequest.id,
        reviewerName || "Authorized Administrator",
        rejectionReason || "Action rejected following safety review."
      );
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Review Approval Request ${activeRequest.id}`}
      className="fixed inset-0 z-50 overflow-hidden font-mono text-xs"
    >
      {/* Backdrop */}
      <div
        onClick={closeApprovalModal}
        className="absolute inset-0 bg-black/70 backdrop-blur-xs transition-opacity"
      />

      {/* Modal Container */}
      <div className="absolute inset-y-0 right-0 max-w-full flex pl-10">
        <div className="w-screen max-w-lg bg-zinc-900 border-l border-zinc-800 text-zinc-100 shadow-2xl flex flex-col justify-between overflow-y-auto">
          {/* Header */}
          <div className="p-6 border-b border-zinc-800 sticky top-0 bg-zinc-900/90 backdrop-blur-md z-10 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-cyan-400 font-bold text-sm">{activeRequest.id}</span>
              <button
                type="button"
                onClick={closeApprovalModal}
                aria-label="Close modal"
                className="p-1 rounded-lg hover:bg-zinc-800 text-zinc-400 hover:text-zinc-200 transition-colors cursor-pointer"
              >
                <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                </svg>
              </button>
            </div>
            <h2 className="text-base font-bold text-zinc-100">
              Human-in-the-Loop Action Authorization
            </h2>
            <p className="text-[11px] text-zinc-400">
              Demonstration HITL Sign-Off &bull; Required Role:{" "}
              <strong className="text-amber-400">{activeRequest.requiredRole}</strong>
            </p>
          </div>

          {/* Form Body */}
          <form onSubmit={handleConfirm} className="p-6 space-y-5 flex-1">
            {/* Request Summary Card */}
            <div className="p-4 rounded-xl bg-zinc-950 border border-zinc-800 space-y-2">
              <span className="text-[10px] text-zinc-500 uppercase font-bold tracking-wider block">
                Target Action Details
              </span>
              <p className="text-xs font-bold text-zinc-200">{activeRequest.actionTitle}</p>
              <div className="grid grid-cols-2 gap-2 text-[11px] pt-1 text-zinc-400">
                <div>
                  Incident: <span className="text-amber-400 font-semibold">{activeRequest.incidentId}</span>
                </div>
                <div>
                  Target Service: <span className="text-sky-400 font-semibold">{activeRequest.serviceName}</span>
                </div>
                <div>
                  Plan ID: <span className="text-cyan-400 font-semibold">{activeRequest.remediationPlanId}</span>
                </div>
                <div>
                  Risk Level: <span className="text-red-400 font-semibold">{activeRequest.riskLevel}</span>
                </div>
              </div>
            </div>

            {/* Policy Violations if any */}
            {activeRequest.policyViolations.length > 0 && (
              <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-red-300 space-y-1">
                <span className="text-[10px] font-bold uppercase tracking-wider block">
                  Active Policy Violations Detected:
                </span>
                {activeRequest.policyViolations.map((v, idx) => (
                  <p key={idx} className="text-[11px]">
                    &bull; {v}
                  </p>
                ))}
              </div>
            )}

            {/* Decision Toggle */}
            <div className="space-y-1.5">
              <label className="text-[11px] font-bold text-zinc-400 uppercase tracking-wider block">
                Decision Selection
              </label>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => setMode("APPROVE")}
                  className={`py-2 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                    mode === "APPROVE"
                      ? "bg-emerald-500/20 text-emerald-400 border border-emerald-500/50"
                      : "bg-zinc-950 border border-zinc-800 text-zinc-400 hover:text-zinc-200"
                  }`}
                >
                  &check; Authorize / Approve
                </button>
                <button
                  type="button"
                  onClick={() => setMode("REJECT")}
                  className={`py-2 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                    mode === "REJECT"
                      ? "bg-red-500/20 text-red-400 border border-red-500/50"
                      : "bg-zinc-950 border border-zinc-800 text-zinc-400 hover:text-zinc-200"
                  }`}
                >
                  &cross; Reject Action
                </button>
              </div>
            </div>

            {/* Reviewer Identifier Input */}
            <div className="space-y-1.5">
              <label htmlFor="reviewer-input" className="text-[11px] font-bold text-zinc-400 uppercase tracking-wider block">
                Reviewer Digital Identity / Signature
              </label>
              <input
                id="reviewer-input"
                type="text"
                value={reviewerName}
                onChange={(e) => setReviewerName(e.target.value)}
                placeholder="e.g. alex.rivers@enterprise.io (SRE Lead)"
                className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-700 text-zinc-100 text-xs outline-none focus:ring-2 focus:ring-cyan-500"
                required
              />
            </div>

            {/* Justification or Rejection Input */}
            {mode === "APPROVE" ? (
              <div className="space-y-1.5">
                <label htmlFor="justification-input" className="text-[11px] font-bold text-zinc-400 uppercase tracking-wider block">
                  Approval Justification Log
                </label>
                <textarea
                  id="justification-input"
                  rows={3}
                  value={justification}
                  onChange={(e) => setJustification(e.target.value)}
                  placeholder="State the technical rationale for approving this action..."
                  className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-700 text-zinc-100 text-xs outline-none focus:ring-2 focus:ring-cyan-500 font-mono"
                  required
                />
              </div>
            ) : (
              <div className="space-y-1.5">
                <label htmlFor="rejection-input" className="text-[11px] font-bold text-zinc-400 uppercase tracking-wider block">
                  Rejection Reason Log
                </label>
                <textarea
                  id="rejection-input"
                  rows={3}
                  value={rejectionReason}
                  onChange={(e) => setRejectionReason(e.target.value)}
                  placeholder="State the safety or operational reason for rejecting this action..."
                  className="w-full px-3 py-2 rounded-lg bg-zinc-950 border border-zinc-700 text-zinc-100 text-xs outline-none focus:ring-2 focus:ring-red-500 font-mono"
                  required
                />
              </div>
            )}

            <p className="text-[10px] text-zinc-500 italic pt-2">
              * Note: Confirming sign-off updates the request state and appends a simulated HMAC audit log entry. Zero infrastructure mutation occurs.
            </p>

            {/* Modal Footer Buttons */}
            <div className="pt-4 border-t border-zinc-800 flex justify-end gap-2">
              <button
                type="button"
                onClick={closeApprovalModal}
                className="px-4 py-2 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-zinc-300 text-xs font-semibold cursor-pointer"
              >
                Cancel
              </button>

              <button
                type="submit"
                className={`px-4 py-2 rounded-lg text-xs font-bold transition-colors outline-none focus:ring-2 cursor-pointer shadow-lg ${
                  mode === "APPROVE"
                    ? "bg-emerald-500 hover:bg-emerald-400 text-zinc-950 focus:ring-emerald-500 shadow-emerald-500/20"
                    : "bg-red-500 hover:bg-red-400 text-zinc-950 focus:ring-red-500 shadow-red-500/20"
                }`}
              >
                {mode === "APPROVE" ? "Confirm Approval & Log Audit" : "Confirm Rejection & Log Audit"}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}
