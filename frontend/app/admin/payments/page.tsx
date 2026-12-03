"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import toast from "react-hot-toast";
import { useAuth } from "@/contexts/AuthContext";
import { friendlyErrorMessage } from "@/lib/errorMessages";
import {
  paymentFinanceApi,
  type AvailabilityReport,
  type ReconCategory,
  type ReconReport,
  type Settlement,
} from "@/lib/paymentFinanceApi";
import { formatDate } from "@/lib/format";

type Tab = "reconciliation" | "settlements" | "availability";

const CATEGORY_STYLE: Record<ReconCategory, { label: string; cls: string }> = {
  matched: { label: "Matched", cls: "bg-emerald-500/10 text-emerald-400 border-emerald-500/30" },
  mismatched: { label: "Mismatched", cls: "bg-red-500/10 text-red-400 border-red-500/30" },
  missing_at_gateway: { label: "Missing at Razorpay", cls: "bg-amber-500/10 text-amber-400 border-amber-500/30" },
  missing_locally: { label: "Missing in TicketFlow", cls: "bg-orange-500/10 text-orange-400 border-orange-500/30" },
  excluded: { label: "Transfer test payment", cls: "bg-gray-500/10 text-gray-400 border-gray-500/30" },
};

const rupees = (paise: number | null | undefined) =>
  paise == null ? "—" : `₹${(paise / 100).toLocaleString("en-IN", { minimumFractionDigits: 2 })}`;
const pct = (v: number | null) => (v == null ? "—" : `${(v * 100).toFixed(3)}%`);

function isoDay(offsetDays: number) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  return d.toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
}

export default function AdminPaymentsPage() {
  const { isAdmin, loading: authLoading } = useAuth();
  const router = useRouter();
  const [tab, setTab] = useState<Tab>("reconciliation");
  const [from, setFrom] = useState(isoDay(-7));
  const [to, setTo] = useState(isoDay(0));
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<ReconReport | null>(null);
  const [filter, setFilter] = useState<ReconCategory | "all">("all");
  const [settlements, setSettlements] = useState<Settlement[]>([]);
  const [availability, setAvailability] = useState<AvailabilityReport | null>(null);

  useEffect(() => {
    if (!authLoading && !isAdmin) router.push("/");
  }, [authLoading, isAdmin, router]);

  useEffect(() => {
    if (!isAdmin) return;
    if (tab === "settlements") paymentFinanceApi.settlements().then(setSettlements).catch(() => {});
    if (tab === "availability") paymentFinanceApi.availability(30).then(setAvailability).catch(() => {});
  }, [tab, isAdmin]);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } catch (err) {
      toast.error(friendlyErrorMessage(err, "Something went wrong. Try again."));
    } finally {
      setBusy(false);
    }
  };

  const loadReport = () => run(async () => setReport(await paymentFinanceApi.reconciliation(from, to)));

  const importSettlements = (useFixture: boolean) =>
    run(async () => {
      const res = await paymentFinanceApi.importSettlements(from, to, useFixture);
      toast.success(
        `Imported ${res.settlements_new} new and refreshed ${res.settlements_updated} settlements ` +
          `(${res.items_new} new transactions)${res.source === "fixture" ? " from sample data" : ""}.`
      );
      setSettlements(await paymentFinanceApi.settlements());
    });

  const rows = useMemo(
    () => (report?.rows ?? []).filter((r) => filter === "all" || r.category === filter),
    [report, filter]
  );

  if (authLoading || !isAdmin) return null;

  return (
    <div className="max-w-7xl mx-auto px-4 py-8 space-y-6">
      <div>
        <h1 className="text-2xl font-extrabold text-white">Payments & Finance</h1>
        <p className="text-xs text-gray-400 mt-1">
          Match bookings to Razorpay, import settlements and track payment availability.
        </p>
      </div>

      <div className="flex flex-wrap gap-2" role="tablist">
        {(["reconciliation", "settlements", "availability"] as Tab[]).map((t) => (
          <button
            key={t}
            role="tab"
            aria-selected={tab === t}
            onClick={() => setTab(t)}
            className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold capitalize ${
              tab === t ? "bg-blue-600 text-white" : "border border-[#2a2f45] bg-[#181c30] text-gray-300"
            }`}
          >
            {t}
          </button>
        ))}
      </div>

      {tab !== "availability" && (
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs text-gray-400">
            From
            <input type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)}
              className="mt-1 block rounded-lg border border-[#2a2f45] bg-[#121524] px-3 py-2 text-xs text-white" />
          </label>
          <label className="text-xs text-gray-400">
            To
            <input type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)}
              className="mt-1 block rounded-lg border border-[#2a2f45] bg-[#121524] px-3 py-2 text-xs text-white" />
          </label>
          {tab === "reconciliation" ? (
            <button onClick={loadReport} disabled={busy}
              className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-bold text-white hover:bg-blue-500 disabled:opacity-50">
              {busy ? "Matching…" : "Run reconciliation"}
            </button>
          ) : (
            <>
              <button onClick={() => importSettlements(false)} disabled={busy}
                className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-bold text-white hover:bg-blue-500 disabled:opacity-50">
                {busy ? "Importing…" : "Import from Razorpay"}
              </button>
              <button onClick={() => importSettlements(true)} disabled={busy}
                className="rounded-lg border border-[#2a2f45] bg-[#181c30] px-4 py-2 text-xs font-semibold text-gray-300 disabled:opacity-50"
                title="Test accounts have no settlement feed. Loads representative sample data.">
                Import sample data
              </button>
            </>
          )}
        </div>
      )}

      {tab === "reconciliation" && report && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            {(Object.keys(CATEGORY_STYLE) as ReconCategory[]).map((c) => (
              <button key={c} onClick={() => setFilter(filter === c ? "all" : c)}
                className={`rounded-xl border p-3 text-left ${CATEGORY_STYLE[c].cls} ${filter === c ? "ring-2 ring-blue-500" : ""}`}>
                <div className="text-2xl font-extrabold">{report.summary[c]}</div>
                <div className="text-[11px] font-semibold">{CATEGORY_STYLE[c].label}</div>
              </button>
            ))}
          </div>
          <p className="text-xs text-gray-400">
            TicketFlow {rupees(report.totals.local_paise)} · Razorpay {rupees(report.totals.gateway_paise)} · Gateway fees{" "}
            {rupees(report.totals.fees_paise)} · Dates in India time
          </p>
          <div className="overflow-x-auto rounded-2xl border border-[#2a2f45] bg-[#121524]">
            <table className="w-full text-left text-xs text-gray-300">
              <thead className="border-b border-[#2a2f45] bg-[#181c30] text-[11px] uppercase text-gray-400">
                <tr>
                  <th className="px-4 py-3">Result</th>
                  <th className="px-4 py-3">Booking / payment</th>
                  <th className="px-4 py-3">TicketFlow</th>
                  <th className="px-4 py-3">Razorpay</th>
                  <th className="px-4 py-3">Settlement</th>
                  <th className="px-4 py-3">Differences</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1e2338]">
                {rows.length === 0 ? (
                  <tr><td colSpan={6} className="py-10 text-center text-gray-500">No records.</td></tr>
                ) : rows.map((r, i) => (
                  <tr key={`${r.local?.payment_id ?? r.gateway?.payment_id}-${i}`}>
                    <td className="px-4 py-3">
                      <span className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${CATEGORY_STYLE[r.category].cls}`}>
                        {CATEGORY_STYLE[r.category].label}
                      </span>
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px]">
                      {r.local && <div>#{r.local.booking_id.slice(0, 8)}</div>}
                      <div className="text-gray-500">{r.local?.payment_id ?? r.gateway?.payment_id}</div>
                    </td>
                    <td className="px-4 py-3">
                      {r.local ? (
                        <>
                          <div>{rupees(r.local.amount_paise)} {r.local.currency}</div>
                          <div className="text-gray-500">Refunded {rupees(r.local.refunded_paise)} · {r.local.booking_status}</div>
                        </>
                      ) : "—"}
                    </td>
                    <td className="px-4 py-3">
                      {r.gateway ? (
                        <>
                          <div>{rupees(r.gateway.amount_paise)} {r.gateway.currency} · {r.gateway.status}</div>
                          <div className="text-gray-500">Refunded {rupees(r.gateway.refunded_paise)}</div>
                        </>
                      ) : "—"}
                    </td>
                    <td className="px-4 py-3">
                      {r.settlement?.status === "settled" ? (
                        <>
                          <div className="font-mono text-[11px]">{r.settlement.settlement_id}</div>
                          <div className="text-gray-500">Fee {rupees(r.settlement.fee_paise)} (tax {rupees(r.settlement.tax_paise)})</div>
                        </>
                      ) : <span className="text-gray-500">Not settled yet</span>}
                    </td>
                    <td className="px-4 py-3">
                      {r.differences.length === 0 ? (
                        <span className="text-gray-500">{r.note ?? "—"}</span>
                      ) : (
                        <ul className="space-y-0.5">
                          {r.differences.map((d) => (
                            <li key={d.field} className="text-red-300">
                              <b>{d.field}</b>: {String(d.local)} vs {String(d.gateway)}
                              {d.note && <span className="text-gray-500"> · {d.note}</span>}
                            </li>
                          ))}
                        </ul>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {tab === "settlements" && (
        <div className="overflow-x-auto rounded-2xl border border-[#2a2f45] bg-[#121524]">
          <table className="w-full text-left text-xs text-gray-300">
            <thead className="border-b border-[#2a2f45] bg-[#181c30] text-[11px] uppercase text-gray-400">
              <tr>
                <th className="px-4 py-3">Settlement</th>
                <th className="px-4 py-3">Date</th>
                <th className="px-4 py-3 text-right">Gross</th>
                <th className="px-4 py-3 text-right">Fees (tax)</th>
                <th className="px-4 py-3 text-right">Net</th>
                <th className="px-4 py-3">UTR</th>
                <th className="px-4 py-3">Transactions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1e2338]">
              {settlements.length === 0 ? (
                <tr><td colSpan={7} className="py-10 text-center text-gray-500">No settlements imported yet.</td></tr>
              ) : settlements.map((s) => (
                <tr key={s.gateway_settlement_id}>
                  <td className="px-4 py-3 font-mono text-[11px]">
                    {s.gateway_settlement_id}
                    {s.source === "fixture" && <span className="ml-2 rounded bg-gray-500/20 px-1 text-[10px] text-gray-400">sample</span>}
                    <div className="text-gray-500">{s.status}</div>
                  </td>
                  <td className="px-4 py-3">{s.settled_at ? formatDate(s.settled_at) : "—"}</td>
                  <td className="px-4 py-3 text-right">{rupees(s.gross_paise)}</td>
                  <td className="px-4 py-3 text-right text-red-300">−{rupees(s.fees_paise)} ({rupees(s.tax_paise)})</td>
                  <td className="px-4 py-3 text-right font-semibold text-white">{rupees(s.net_paise)}</td>
                  <td className="px-4 py-3 font-mono text-[11px]">{s.utr ?? "—"}</td>
                  <td className="px-4 py-3">{s.item_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === "availability" && availability && (
        <div className="space-y-4">
          <div className={`rounded-xl border p-4 text-sm ${
            availability.verdict === "met" ? "border-emerald-500/30 text-emerald-300"
              : availability.verdict === "not_met" ? "border-red-500/30 text-red-300"
              : "border-amber-500/30 text-amber-300"}`}>
            <b>Target {pct(availability.target)}:</b>{" "}
            {availability.verdict === "met" ? "met" : availability.verdict === "not_met" ? "not met" : "not verified yet"}
            {availability.unverified_reasons.length > 0 && (
              <span className="text-gray-400"> — {availability.unverified_reasons.join("; ")}</span>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              ["End to end", pct(availability.availability)],
              ["TicketFlow only", pct(availability.app_availability)],
              ["Gateway failures", String(availability.totals.gateway_error)],
              ["TicketFlow failures", String(availability.totals.app_error)],
            ].map(([label, value]) => (
              <div key={label} className="rounded-xl border border-[#2a2f45] bg-[#121524] p-3">
                <div className="text-xl font-extrabold text-white">{value}</div>
                <div className="text-[11px] text-gray-400">{label}</div>
              </div>
            ))}
          </div>
          <p className="text-xs text-gray-400">
            {availability.attempts} payment operations over {availability.window.observed_days} observed days (last 30 days).
            {" "}{availability.totals.rejected} rejected requests are client errors and not counted.
          </p>
        </div>
      )}
    </div>
  );
}
