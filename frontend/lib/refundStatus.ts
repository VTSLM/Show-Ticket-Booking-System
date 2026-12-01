// One refund status mapping for the customer and admin views (mirrors backend/services/refund_status.py).

export type RefundStatus = "pending" | "refunded" | "failed" | "not_applicable";

const RAW_TO_STATUS: Record<string, RefundStatus> = {
  PENDING: "pending",
  INITIATED: "pending",
  PROCESSING: "pending",
  RETRY_SCHEDULED: "pending",
  CREATED: "pending",
  PROCESSED: "refunded",
  REFUNDED: "refunded",
  SUCCESSFUL: "refunded",
  COMPLETED: "refunded",
  FAILED: "failed",
  REFUND_FAILED: "failed",
  NOT_APPLICABLE: "not_applicable",
  NON_REFUNDABLE: "not_applicable",
};

export const REFUND_STATUS_LABELS: Record<RefundStatus, string> = {
  pending: "Refund pending",
  refunded: "Refunded",
  failed: "Refund failed",
  not_applicable: "No refund",
};

export function normalizeRefundStatus(raw: string | null | undefined): RefundStatus {
  if (!raw) return "not_applicable";
  return RAW_TO_STATUS[raw.trim().toUpperCase()] ?? "pending";
}
