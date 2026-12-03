"use client";
import Link from "next/link";
import { useAuth } from "@/contexts/AuthContext";
import { useLocation } from "@/contexts/LocationContext";
import RecommendationRows from "@/components/RecommendationRows";

export default function Home() {
  const { user } = useAuth();
  const { location, openPicker } = useLocation();

  return (
    <div className="min-h-[calc(100vh-64px)] flex flex-col">
      {/* Location Banner */}
      <div className="border-b border-slate-800 bg-slate-900/60 px-6 py-2.5 text-center text-xs text-slate-300">
        {location ? (
          <span>
            📍 Showing entertainment around <strong className="text-white">{location.label}</strong> (within 100 km).{" "}
            <button
              type="button"
              onClick={openPicker}
              className="text-blue-400 underline hover:text-blue-300 ml-1 font-medium"
            >
              Change location
            </button>
          </span>
        ) : (
          <span>
            📍 Set your location to discover movies and shows nearby.{" "}
            <button
              type="button"
              onClick={openPicker}
              className="text-blue-400 underline hover:text-blue-300 ml-1 font-medium"
            >
              Set location
            </button>
          </span>
        )}
      </div>

      {/* Hero */}
      <section className="bg-[var(--background)] text-white px-6 py-10 text-center flex flex-col items-center justify-center sm:flex-1 sm:py-20">
        <h1 className="text-3xl font-bold mb-3 sm:mb-4 sm:text-5xl">
          Book Your <span className="text-[#287cff]">Perfect</span> Show
        </h1>
        <p className="text-[var(--muted)] text-base mb-6 max-w-xl sm:text-lg sm:mb-8">
          Movies, concerts, theatre — all in one place. Choose your seats, pay instantly, get your e-ticket.
        </p>
        <div className="flex w-full flex-col gap-3 sm:w-auto sm:flex-row sm:flex-wrap sm:justify-center sm:gap-4">
          <Link href="/browse" className="btn-primary text-lg py-3 px-8">
            {location ? `Browse Shows Near ${location.label}` : "Browse Shows"}
          </Link>
          <Link
            href={user ? "/bookings" : "/auth/register"}
            className="btn-secondary text-lg py-3 px-8"
          >
            {user ? "My Bookings" : "Get Started"}
          </Link>
        </div>
      </section>

      <RecommendationRows />

      {/* Features */}
      <section className="py-16 px-6 bg-[var(--surface)]">
        <div className="max-w-4xl mx-auto grid grid-cols-1 md:grid-cols-3 gap-8 text-center">
          {[
            { icon: "🎬", title: "All Show Types", desc: "Movies, concerts, theatre and more" },
            { icon: "💺", title: "Real-time Seats", desc: "Live seat availability with WebSocket updates" },
            { icon: "🎫", title: "Instant E-Ticket", desc: "QR code + PDF ticket emailed instantly" },
          ].map(f => (
            <div key={f.title} className="card">
              <div className="text-4xl mb-3">{f.icon}</div>
              <h3 className="font-semibold text-lg mb-1">{f.title}</h3>
              <p className="text-[var(--muted)] text-sm">{f.desc}</p>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
