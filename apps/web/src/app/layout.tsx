import type { Metadata, Viewport } from "next";
import { Figtree } from "next/font/google";
import "./globals.css";

const figtree = Figtree({
  subsets: ["latin"],
  variable: "--font-figtree",
  display: "swap",
  weight: ["400", "600", "700"],
});

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  maximumScale: 5,
  themeColor: "#006B74",
};

export const metadata: Metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_APP_URL || "http://localhost:3000"),
  title: "RouteFlow — Dispatch delivery in Abuja",
  description:
    "Send a parcel across Abuja in a few taps. Instant and scheduled dispatch for shops and customers, with live tracking, receiver code, and photo proof.",
  keywords: ["dispatch", "delivery", "Abuja", "FCT", "courier", "RouteFlow"],
  authors: [{ name: "RouteFlow" }],
  creator: "RouteFlow",
  publisher: "RouteFlow",
  robots: "index, follow",
  openGraph: {
    type: "website",
    locale: "en_NG",
    title: "RouteFlow — Dispatch delivery in Abuja",
    description: "Book a rider, see the price first, and follow your parcel until it arrives.",
    siteName: "RouteFlow",
    images: [{ url: "/images/abuja-hero.webp", alt: "RouteFlow rider handing a parcel to a customer in Abuja with Aso Rock behind" }],
  },
  twitter: {
    card: "summary_large_image",
    title: "RouteFlow — Dispatch delivery in Abuja",
    description: "Instant and scheduled parcel delivery across Abuja (FCT).",
    images: ["/images/abuja-hero.webp"],
  },
  icons: {
    icon: [
      { url: "/favicon.svg", type: "image/svg+xml" },
      { url: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
    apple: "/apple-touch-icon.png",
  },
  manifest: "/manifest.json",
  appleWebApp: {
    capable: true,
    title: "RouteFlow",
    statusBarStyle: "default",
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${figtree.variable} h-full`} suppressHydrationWarning>
      <body className="min-h-full bg-white font-sans text-ink antialiased">{children}</body>
    </html>
  );
}
