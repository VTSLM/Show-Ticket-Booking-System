import { api } from "./api";

export type ReconCategory = "matched" | "mismatched" | "missing_at_gateway" | "missing_locally" | "excluded";

export interface ReconDifference {
  field: string;
  local: string | number | null;
  gateway: string | number | null;
  note: string;
}

export interface ReconRow {
  category: ReconCategory;
  local: {
    booking_id: string;
    booking_status: string;
    payment_id: string;
    order_id: string | null;
    amount_paise: number;
    currency: string;
    refunded_paise: number;
    paid_at: string | null;
  } | null;
  gateway: {
    payment_id: string;
    order_id: string | null;
    status: string;
    amount_paise: number;
    currency: string;
    refunded_paise: number;
    method: string | null;
    created_at: string | null;
  } | null;
  settlement: {
    status: "settled" | "unsettled";
    settlement_id: string | null;
    amount_paise: number | null;
    fee_paise: number | null;
    tax_paise: number | null;
    refunds_settled_paise: number;
  } | null;
  differences: ReconDifference[];
  note?: string;
}

export interface ReconReport {
  summary: Record<ReconCategory, number>;
  totals: { local_paise: number; gateway_paise: number; fees_paise: number };
  rows: ReconRow[];
  period: { from: string; to: string; timezone: string };
  generated_at: string;
}

export interface Settlement {
  gateway_settlement_id: string;
  status: string;
  gross_paise: number;
  fees_paise: number;
  tax_paise: number;
  net_paise: number;
  currency: string;
  utr: string | null;
  settled_at: string | null;
  source: "api" | "fixture";
  item_count: number;
}

export interface SettlementImportResult {
  settlements_new: number;
  settlements_updated: number;
  items_new: number;
  items_updated: number;
  items_skipped: number;
  fetched_settlements: number;
  fetched_items: number;
  source: "api" | "fixture";
}

interface OutcomeCounts {
  success: number;
  pending: number;
  rejected: number;
  gateway_error: number;
  app_error: number;
}

export interface AvailabilityReport {
  target: number;
  window: { from: string; to: string; first_event: string | null; last_event: string | null; observed_days: number };
  attempts: number;
  totals: OutcomeCounts;
  availability: number | null;
  app_availability: number | null;
  verdict: "met" | "not_met" | "unverified";
  unverified_reasons: string[];
  by_operation: Record<string, OutcomeCounts & { availability: number | null; app_availability: number | null }>;
  notes: string[];
}

export const paymentFinanceApi = {
  reconciliation: (from: string, to: string) =>
    api.get<ReconReport>(`/api/admin/payments/reconciliation?from=${from}&to=${to}`),
  settlements: () => api.get<Settlement[]>("/api/admin/payments/settlements"),
  importSettlements: (from_date: string, to_date: string, use_fixture = false) =>
    api.post<SettlementImportResult>("/api/admin/payments/settlements/import", { from_date, to_date, use_fixture }),
  availability: (days = 30) => api.get<AvailabilityReport>(`/api/admin/payments/availability?days=${days}`),
};
