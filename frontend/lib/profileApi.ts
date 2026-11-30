// Edit profile info — API helpers (backend: routers/profile.py)
import { api } from "./api";
import { auth } from "./firebase";
import { friendlyApiMessage, friendlyFirebaseMessage, friendlyNetworkMessage } from "./errorMessages";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface MyProfile {
  id: string;
  name: string;
  email: string;
  phone: string | null;
  birthdate: string | null;   // YYYY-MM-DD
  bio: string | null;
  avatar_url: string | null;
  status: string;
  created_at: string;
  roles: string[];
}

export interface ProfileUpdate {
  name?: string;
  phone?: string;
  birthdate?: string;
  bio?: string;
}

export type TwoFAPurpose =
  | "critic_2fa_enable"
  | "critic_2fa_disable"
  | "critic_2fa_challenge";

export interface TwoFAStatus {
  is_2fa_enabled: boolean;
  twofa_verified_at: string | null;
  session_verified: boolean;
  is_critic: boolean;
}

export const profileApi = {
  get: () => api.get<MyProfile>("/api/profile"),
  update: (body: ProfileUpdate) => api.patch<MyProfile>("/api/profile", body),
  removePhoto: () => api.delete<MyProfile>("/api/profile/photo"),
  twofaStatus: () => api.get<TwoFAStatus>("/api/profile/2fa/status"),
  requestTwofaOtp: (purpose: TwoFAPurpose) =>
    api.post<{ sent: boolean; email: string; expires_in_minutes: number }>(
      "/api/profile/2fa/request-otp",
      { purpose }
    ),
  verifyTwofaOtp: (code: string, purpose: TwoFAPurpose) =>
    api.post<{
      verified: boolean;
      is_2fa_enabled: boolean;
      twofa_verified_at: string | null;
      session_verified: boolean;
    }>("/api/profile/2fa/verify", { code, purpose }),

  // Multipart upload (the shared api helper always sends JSON)
  uploadPhoto: async (file: File): Promise<MyProfile> => {
    let token: string | undefined;
    try {
      token = await auth.currentUser?.getIdToken();
    } catch (error) {
      throw new Error(friendlyFirebaseMessage(error));
    }
    if (!token) throw new Error("Not authenticated");
    const form = new FormData();
    form.append("file", file);
    let res: Response;
    try {
      res = await fetch(`${API_URL}/api/profile/photo`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
        body: form,
      });
    } catch (error) {
      throw new Error(friendlyNetworkMessage(error));
    }
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(friendlyApiMessage(res.status, err.detail));
    }
    try {
      return await res.json();
    } catch {
      throw new Error("We received an unexpected response. Please try again.");
    }
  },
};

export const PHOTO_TYPES = ["image/jpeg", "image/png", "image/webp"];
export const PHOTO_MAX_BYTES = 2 * 1024 * 1024;

export const BIO_MAX = 300;
