import { describe, expect, it } from "vitest";
import { FAQS, searchFaqs } from "@/lib/faqs";

describe("FAQ catalog and search helpers", () => {
  it("exports structured FAQs across categories", () => {
    expect(FAQS.length).toBeGreaterThanOrEqual(10);
    expect(new Set(FAQS.map((f) => f.category))).toEqual(
      new Set(["payment", "booking", "refund", "account"])
    );
  });

  it("returns empty array when no 3+ char words exist or nothing matches", () => {
    expect(searchFaqs("")).toEqual([]);
    expect(searchFaqs("hi to me")).toEqual([]);
    expect(searchFaqs("zzznomatchxyz")).toEqual([]);
  });

  it("ranks keyword matches higher than body-text matches and respects limit", () => {
    const res = searchFaqs("razorpay pending money");
    expect(res.length).toBeGreaterThan(0);
    expect(res[0].id).toBe("payment-deducted-no-ticket");

    const limited = searchFaqs("refund booking", 2);
    expect(limited).toHaveLength(2);
  });
});
