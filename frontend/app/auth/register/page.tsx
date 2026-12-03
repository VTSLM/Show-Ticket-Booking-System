"use client";

import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import toast from "react-hot-toast";
import {
  auth,
  createUserWithEmailAndPassword,
  signInWithEmailAndPassword,
  signOut,
} from "@/lib/firebase";
import { authApi } from "@/lib/api";
import { friendlyFirebaseMessage, friendlyErrorMessage } from "@/lib/errorMessages";
import { useAuth } from "@/contexts/AuthContext";
import { needsEmailVerification, sendVerificationEmail, verifyEmailPath } from "@/lib/emailVerification";

function PasswordVisibilityIcon({ visible }: { visible: boolean }) {
  return visible ? (
    <svg
      viewBox="0 0 24 24"
      className="h-5 w-5"
      fill="none"
      aria-hidden="true"
    >
      <path
        d="M3 3l18 18M10.6 10.6a2 2 0 0 0 2.8 2.8"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M9.9 5.2A10.7 10.7 0 0 1 12 5c5 0 8.3 3.2 10 7-0.7 1.5-1.6 2.8-2.8 3.8M6.2 6.2C4.3 7.4 2.9 9.1 2 12c1.7 3.8 5 7 10 7 1.3 0 2.5-.2 3.5-.6"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  ) : (
    <svg
      viewBox="0 0 24 24"
      className="h-5 w-5"
      fill="none"
      aria-hidden="true"
    >
      <path
        d="M2 12s3.3-7 10-7 10 7 10 7-3.3 7-10 7-10-7-10-7Z"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
      <circle
        cx="12"
        cy="12"
        r="3"
        stroke="currentColor"
        strokeWidth="1.8"
      />
    </svg>
  );
}

function isUnderMinimumAge(birthdate: string): boolean {
  const [year, month, day] = birthdate.split("-").map(Number);
  if (!year || !month || !day) return false;

  const today = new Date();
  let age = today.getFullYear() - year;
  const hasHadBirthdayThisYear =
    today.getMonth() + 1 > month ||
    (today.getMonth() + 1 === month && today.getDate() >= day);

  if (!hasHadBirthdayThisYear) {
    age -= 1;
  }

  return age < 15;
}

function RegisterForm() {
  const params = useSearchParams();
  const router = useRouter();
  const prefillToken = params.get("token");
  const inviteCode = params.get("invite");
  const { refreshProfile } = useAuth();

  const [form, setForm] = useState({
    name: params.get("name") || "",
    email: params.get("email") || "",
    phone: "",
    birthdate: "",
    password: "",
    confirmPassword: "",
    role: inviteCode ? "admin" : "customer",
  });
  const [loading, setLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [confirmPasteBlocked, setConfirmPasteBlocked] = useState(false);

  // #136: the confirm field must be typed, so a mistyped password is caught.
  // Autofill by browsers and password managers is not a paste and still works.
  const blockConfirmClipboard = (
    event: React.ClipboardEvent<HTMLInputElement> | React.DragEvent<HTMLInputElement>
  ) => {
    event.preventDefault();
    setConfirmPasteBlocked(true);
  };
  const passwordsMatch = form.password === form.confirmPassword;
  const unmetPasswordRequirements = [
    {
      message: "at least 8 characters",
      isMet: form.password.length >= 8,
    },
    {
      message: "an uppercase letter",
      isMet: /[A-Z]/.test(form.password),
    },
    {
      message: "a lowercase letter",
      isMet: /[a-z]/.test(form.password),
    },
    {
      message: "a digit (0–9)",
      isMet: /\d/.test(form.password),
    },
    {
      message: "a symbol",
      isMet: /[^A-Za-z0-9\s]/.test(form.password),
    },
    {
      message: "no spaces",
      isMet: !/\s/.test(form.password),
    },
  ].filter((requirement) => !requirement.isMet);

  const localToday = new Date();
  localToday.setMinutes(
    localToday.getMinutes() - localToday.getTimezoneOffset()
  );
  const maxBirthdate = localToday.toISOString().slice(0, 10);

  const handle =
    (key: keyof typeof form) =>
    (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
      setForm((current) => ({ ...current, [key]: event.target.value }));
    };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();

    if (isUnderMinimumAge(form.birthdate)) {
      if (prefillToken && auth.currentUser) {
        try {
          await signOut(auth);
        } catch (error) {
          toast.error(
            friendlyFirebaseMessage(
              error,
              "Could not sign out. Please try again."
            )
          );
          return;
        }
      }

      toast.error("You must be at least 15 years old to register or log in.");
      return;
    }

    if (!prefillToken) {
      const failedRequirements = unmetPasswordRequirements.map(
        (requirement) => requirement.message
      );

      if (failedRequirements.length > 0) {
        toast.error(
          `Weak password. It needs ${failedRequirements.join(", ")}.`,
          { duration: 5000 }
        );
        return;
      }

      if (form.password !== form.confirmPassword) {
        toast.error("Passwords do not match");
        return;
      }
    }

    setLoading(true);

    try {
      let idToken = "";
      let firebaseUser = auth.currentUser;

      if (prefillToken && auth.currentUser) {
        // Coming from Google sign-in: the account already exists and is signed in
        idToken = await auth.currentUser.getIdToken();
      } else {
        try {
          const credential = await createUserWithEmailAndPassword(
            auth,
            form.email,
            form.password
          );
          firebaseUser = credential.user;
          idToken = await credential.user.getIdToken();
        } catch {
          // Account may already exist in Firebase — sign in to get a fresh token.
          const credential = await signInWithEmailAndPassword(
            auth,
            form.email,
            form.password
          );
          firebaseUser = credential.user;
          idToken = await credential.user.getIdToken();
        }
      }

      // Never send either password field to the application backend.
      const { password, confirmPassword, ...registrationData } = form;
      const response = (await authApi.register({
        ...registrationData,
        id_token: idToken,
        ...(inviteCode ? { invite_code: inviteCode } : {}),
      })) as { message?: string };

      // Email/password sign-ups verify their email before using the app (#208)
      if (firebaseUser && needsEmailVerification(firebaseUser)) {
        const next = form.role === "customer" || form.role === "admin" ? "/browse" : "/auth/login";
        let sent = false;
        try {
          await sendVerificationEmail(firebaseUser, next);
          sent = true;
        } catch {
          // the verify page lets them resend
        }
        toast.success("Account created. Check your email to verify it.");
        router.push(verifyEmailPath(next, sent));
        return;
      }

      toast.success(response.message || "Registered!");
      await refreshProfile();
      router.push(form.role === "customer" || form.role === "admin" ? "/browse" : "/auth/login");
    } catch (error: any) {
      const msg = error?.code
        ? friendlyFirebaseMessage(error, "Registration failed. Please try again.")
        : friendlyErrorMessage(error, "Registration failed. Please try again.");
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  };

  const inputClass =
    "w-full rounded-xl border border-white/15 bg-[#091522]/90 px-4 py-3 text-base text-white outline-none transition placeholder:text-white/35 focus:border-blue-400 focus:ring-2 focus:ring-blue-400/20";

  const labelClass = "mb-2 block text-sm font-medium text-white/85";

  return (
    <main className="relative min-h-screen overflow-y-auto bg-[#050b14] px-4 py-6 text-white sm:px-6">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_top,_rgba(21,36,56,0.75),_rgba(3,8,16,0.96)_46%,_rgba(2,6,12,1)_100%)]" />
      <div className="pointer-events-none absolute inset-0 bg-[linear-gradient(180deg,rgba(255,255,255,0.05),transparent_40%)]" />

      <div className="relative z-10 mx-auto flex min-h-[calc(100vh-3rem)] max-w-3xl items-center justify-center">
        <section className="w-full rounded-[28px] border border-white/10 bg-[#040b16]/85 p-5 shadow-[0_30px_80px_rgba(0,0,0,0.6)] backdrop-blur-md sm:p-8 lg:p-9">
          <header className="mb-6">
            <h1 className="text-center text-3xl font-black tracking-tight sm:text-4xl">
              TicketFlow
            </h1>
            <h2 className="mt-6 text-3xl font-black tracking-tight">
              {inviteCode ? "Admin setup" : "Create account"}
            </h2>
            <p className="mt-2 text-sm text-white/60">
              {inviteCode ? "Complete your admin account details." : "Enter your details to get started."}
            </p>
          </header>

          {prefillToken && (
            <p className="mb-5 rounded-xl border border-blue-400/20 bg-blue-400/10 px-4 py-3 text-sm text-blue-100">
              Your name and email were filled in from Google. Complete the
              remaining details to finish registration.
            </p>
          )}

          {inviteCode && (
            <div className="mb-5 flex items-start gap-3 rounded-xl border border-amber-400/30 bg-amber-400/10 px-4 py-3">
              <svg viewBox="0 0 20 20" fill="currentColor" className="mt-0.5 h-5 w-5 shrink-0 text-amber-400">
                <path fillRule="evenodd" d="M10 1a4.5 4.5 0 00-4.5 4.5V9H5a2 2 0 00-2 2v6a2 2 0 002 2h10a2 2 0 002-2v-6a2 2 0 00-2-2h-.5V5.5A4.5 4.5 0 0010 1zm3 8V5.5a3 3 0 10-6 0V9h6z" clipRule="evenodd" />
              </svg>
              <div>
                <p className="text-sm font-semibold text-amber-300">Admin invite</p>
                <p className="mt-0.5 text-sm text-amber-100/80">
                  You have been invited to create an admin account. This link is single-use — do not share it.
                </p>
              </div>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="name" className={labelClass}>
                  Full name
                </label>
                <input
                  id="name"
                  className={inputClass}
                  type="text"
                  autoComplete="name"
                  placeholder="Your full name"
                  value={form.name}
                  onChange={handle("name")}
                  required
                />
              </div>

              <div>
                <label htmlFor="email" className={labelClass}>
                  Email address
                </label>
                <input
                  id="email"
                  className={inputClass}
                  type="email"
                  autoComplete="email"
                  placeholder="you@example.com"
                  value={form.email}
                  onChange={handle("email")}
                  required
                />
              </div>

              <div>
                <label htmlFor="phone" className={labelClass}>
                  Phone <span className="text-white/45">(optional)</span>
                </label>
                <input
                  id="phone"
                  className={inputClass}
                  type="tel"
                  autoComplete="tel"
                  placeholder="Your phone number"
                  value={form.phone}
                  onChange={handle("phone")}
                />
              </div>

              <div>
                <label htmlFor="birthdate" className={labelClass}>
                  Date of birth
                </label>
                <input
                  id="birthdate"
                  className={`${inputClass} [color-scheme:dark]`}
                  type="date"
                  value={form.birthdate}
                  onChange={handle("birthdate")}
                  max={maxBirthdate}
                  required
                />
              </div>

              {!prefillToken && (
                <>
                  <div>
                    <label htmlFor="password" className={labelClass}>
                      Password
                    </label>
                    <div className="relative">
                      <input
                        id="password"
                        className={`${inputClass} pr-12`}
                        type={showPassword ? "text" : "password"}
                        autoComplete="new-password"
                        placeholder="Min password length: 8 characters"
                        value={form.password}
                        onChange={handle("password")}
                        required
                        minLength={8}
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword((visible) => !visible)}
                        className="absolute inset-y-0 right-0 flex items-center px-4 text-white/65 transition hover:text-white"
                        aria-label={
                          showPassword ? "Hide password" : "Show password"
                        }
                        aria-pressed={showPassword}
                      >
                        <PasswordVisibilityIcon visible={showPassword} />
                      </button>
                    </div>
                  </div>

                  <div>
                    <label htmlFor="confirmPassword" className={labelClass}>
                      Confirm password
                    </label>
                    <div className="relative">
                      <input
                        id="confirmPassword"
                        className={`${inputClass} pr-12`}
                        type={showConfirmPassword ? "text" : "password"}
                        autoComplete="new-password"
                        placeholder="Enter password again"
                        value={form.confirmPassword}
                        onChange={(event) => {
                          setConfirmPasteBlocked(false);
                          handle("confirmPassword")(event);
                        }}
                        onPaste={blockConfirmClipboard}
                        onCopy={blockConfirmClipboard}
                        onCut={blockConfirmClipboard}
                        onDrop={blockConfirmClipboard}
                        aria-describedby="confirmPasswordHelp"
                        required
                        minLength={8}
                      />
                      <button
                        type="button"
                        onClick={() =>
                          setShowConfirmPassword((visible) => !visible)
                        }
                        className="absolute inset-y-0 right-0 flex items-center px-4 text-white/65 transition hover:text-white"
                        aria-label={
                          showConfirmPassword
                            ? "Hide confirm password"
                            : "Show confirm password"
                        }
                        aria-pressed={showConfirmPassword}
                      >
                        <PasswordVisibilityIcon
                          visible={showConfirmPassword}
                        />
                      </button>
                    </div>
                    <p
                      id="confirmPasswordHelp"
                      aria-live="polite"
                      className={`mt-2 text-xs ${
                        confirmPasteBlocked || (form.confirmPassword && !passwordsMatch)
                          ? "text-red-400"
                          : "text-emerald-400"
                      }`}
                    >
                      {confirmPasteBlocked
                        ? "Please type your password again"
                        : form.confirmPassword
                          ? passwordsMatch
                            ? "Passwords match"
                            : "Passwords don't match"
                          : ""}
                    </p>
                  </div>

                  {unmetPasswordRequirements.length > 0 && (
                    <ul
                      aria-live="polite"
                      className="mt-2 flex flex-nowrap gap-x-4 overflow-x-auto text-xs text-red-400 sm:col-span-2"
                    >
                      {unmetPasswordRequirements.map((requirement) => (
                        <li
                          key={requirement.message}
                          className="flex shrink-0 items-center gap-1 whitespace-nowrap"
                        >
                          <span aria-hidden="true">•</span>
                          <span>{requirement.message}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </>
              )}
            </div>

            <div>
              <label htmlFor="role" className={labelClass}>
                Account type
              </label>
              <select
                id="role"
                disabled={!!inviteCode}
                className={`${inputClass} [color-scheme:dark]`}
                value={form.role}
                onChange={handle("role")}
              >
                <option value="customer">Customer</option>
                <option value="manager">Manager (needs admin approval)</option>
                {inviteCode && <option value="admin">Admin</option>}
              </select>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="flex w-full items-center justify-center rounded-xl bg-[#3b82f6] px-4 py-4 text-lg font-semibold text-white shadow-[0_16px_34px_rgba(59,130,246,0.3)] transition hover:bg-[#2f73ff] disabled:cursor-not-allowed disabled:opacity-70"
            >
              {loading ? "Creating your account..." : inviteCode ? "Create admin account" : "Create account"}
            </button>
          </form>

          <p className="mt-6 text-center text-sm text-white/70">
            Already have an account?{" "}
            <Link
              href="/auth/login"
              className="font-semibold text-blue-400 underline-offset-4 hover:text-blue-300 hover:underline"
            >
              Log in
            </Link>
          </p>
        </section>
      </div>
    </main>
  );
}

export default function RegisterPage() {
  return (
    <Suspense
      fallback={
        <main className="flex min-h-screen items-center justify-center bg-[#050b14] text-white">
          <p className="text-white/70">Loading registration form...</p>
        </main>
      }
    >
      <RegisterForm />
    </Suspense>
  );
}