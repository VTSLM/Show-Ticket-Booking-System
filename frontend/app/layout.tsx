import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";
import { AuthProvider } from "@/contexts/AuthContext";
import { LocationProvider } from "@/contexts/LocationContext";
import LocationPicker from "@/components/LocationPicker";
import AppToaster from "@/components/AppToaster";
import Navbar from "@/components/Navbar";
import ChatWidget from "@/components/ChatWidget";
import ScrollToTop from "@/components/ScrollToTop";
import Footer from "@/components/Footer";

const inter = Inter({ subsets: ["latin"] });

export const metadata: Metadata = {
  title: "TicketFlow — Show Booking",
  description: "Book tickets for movies, concerts and theatre shows",
  icons: {
    icon: [
      { url: "/favicon.svg", type: "image/svg+xml" },
      { url: "/favicon-32x32.png", sizes: "32x32", type: "image/png" },
      { url: "/favicon-16x16.png", sizes: "16x16", type: "image/png" },
      { url: "/favicon.ico", sizes: "any" },
    ],
    apple: [{ url: "/apple-touch-icon.png", sizes: "180x180", type: "image/png" }],
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className={inter.className}>
        <AuthProvider>
          <LocationProvider>
            <ScrollToTop />
            <Navbar />
            <main className="min-h-screen bg-transparent">{children}</main>
            <Footer />
            <LocationPicker />
            <ChatWidget />
            <AppToaster />
          </LocationProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
