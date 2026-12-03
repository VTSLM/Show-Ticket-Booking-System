import { describe, expect, it } from "vitest";
import {
  calculateGstinChecksum,
  FORMAT_VALIDATION_DISCLAIMER,
  validateGstin,
  validateIfsc,
  validateOrganizerIdentity,
  validatePan,
} from "@/lib/identity-validators";

describe("frontend identity validators", () => {
  it("validates PAN format, length, whitespace, and every business type holder character", () => {
    expect(validatePan(null).errorCode).toBe("REQUIRED_FIELD");
    expect(validatePan("   ").errorCode).toBe("REQUIRED_FIELD");
    expect(validatePan("ABC123").errorCode).toBe("INVALID_LENGTH");
    expect(validatePan("ABCPE1234F1").errorCode).toBe("INVALID_LENGTH");
    expect(validatePan("12345ABCDE").errorCode).toBe("INVALID_FORMAT");

    const ind = validatePan("  abcpe1234f ", "INDIVIDUAL");
    expect(ind.isValid).toBe(true);
    expect(ind.disclaimer).toBe(FORMAT_VALIDATION_DISCLAIMER);

    expect(validatePan("ABCPD5678P", "SOLE_PROPRIETOR").isValid).toBe(true);
    expect(validatePan("AAACC1122C", "SOLE_PROPRIETOR").errorCode).toBe("BUSINESS_TYPE_MISMATCH");
    expect(validatePan("AAACC1122C", "INDIVIDUAL").errorCode).toBe("BUSINESS_TYPE_MISMATCH");
    expect(validatePan("AAACC1122C", "COMPANY").isValid).toBe(true);
    expect(validatePan("AAAFM3344L", "LLP").isValid).toBe(true);
    expect(validatePan("AAATM7788T", "TRUST").isValid).toBe(true);
    expect(validatePan("AAAAM9999M", "TRUST").isValid).toBe(true);
    expect(validatePan("AAACC1122C", "TRUST").errorCode).toBe("BUSINESS_TYPE_MISMATCH");
  });

  it("computes GSTIN Mod-36 checksum and validates structure, embedded PAN, and checksum", () => {
    const prefix14 = "24AAACC1122C1Z";
    const check = calculateGstinChecksum(prefix14);
    const validGstin = `${prefix14}${check}`;

    expect(() => calculateGstinChecksum("")).toThrow("14 characters");
    expect(() => calculateGstinChecksum("123")).toThrow("14 characters");
    expect(() => calculateGstinChecksum("24AAACC1122C1!")).toThrow("Invalid character");

    expect(validateGstin(null).errorCode).toBe("REQUIRED_FIELD");
    expect(validateGstin("   ").errorCode).toBe("REQUIRED_FIELD");
    expect(validateGstin("24AAA").errorCode).toBe("INVALID_LENGTH");
    expect(validateGstin("24AAACC1122C1A1").errorCode).toBe("INVALID_FORMAT");

    expect(validateGstin(`  ${validGstin.toLowerCase()}  `, "  aaacc1122c ").isValid).toBe(true);
    expect(validateGstin(validGstin, "   ").isValid).toBe(true);
    expect(validateGstin(validGstin, "BBBBB1122C").errorCode).toBe("PAN_GSTIN_MISMATCH");

    const badCheckChar = check === "0" ? "1" : "0";
    const badRes = validateGstin(`${prefix14}${badCheckChar}`);
    expect(badRes.errorCode).toBe("INVALID_CHECKSUM");
    expect(badRes.errorMessage).toContain(`Expected '${check}'`);
  });

  it("validates IFSC format, length, whitespace, and 5th character zero rule", () => {
    expect(validateIfsc(null).errorCode).toBe("REQUIRED_FIELD");
    expect(validateIfsc("   ").errorCode).toBe("REQUIRED_FIELD");
    expect(validateIfsc("HDFC01").errorCode).toBe("INVALID_LENGTH");
    expect(validateIfsc("HDFC1001234").errorCode).toBe("INVALID_FIFTH_CHARACTER");
    expect(validateIfsc("12340001234").errorCode).toBe("INVALID_FORMAT");
    expect(validateIfsc(" hdfc0001234 ").isValid).toBe(true);
  });

  it("coordinates multi-field organizer validation across optional/partial fields", () => {
    const prefix14 = "24AAACC1122C1Z";
    const validGstin = `${prefix14}${calculateGstinChecksum(prefix14)}`;
    const res = validateOrganizerIdentity({
      pan: "aaacc1122c",
      businessType: "COMPANY",
      gstin: validGstin,
      ifsc: "HDFC0001234",
    });
    expect(res.pan?.isValid).toBe(true);
    expect(res.gstin?.isValid).toBe(true);
    expect(res.ifsc?.isValid).toBe(true);

    const emptyOptional = validateOrganizerIdentity({
      businessType: "INDIVIDUAL",
      gstin: "   ",
      ifsc: null,
    });
    expect(emptyOptional.pan).toBeUndefined();
    expect(emptyOptional.gstin).toBeUndefined();
    expect(emptyOptional.ifsc).toBeUndefined();

    const shortPan = validateOrganizerIdentity({
      pan: "SHORT",
      businessType: "COMPANY",
      gstin: validGstin,
    });
    expect(shortPan.pan?.isValid).toBe(false);
    expect(shortPan.gstin?.isValid).toBe(true);
  });
});
