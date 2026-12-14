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
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#FFFFFF" },
    { media: "(prefers-color-scheme: dark)", color: "#000000" },
  ],
};

export const metadata: Metadata = {
  title: "RouteFlow Abuja - Smart Urban Ride-Hailing",
  description: "Fast, reliable ride-hailing across Abuja (FCT). Book rides, track drivers, pay with cash or card.",
  keywords: ["ride-hailing", "Abuja", "FCT", "transport", "taxi", "RouteFlow"],
  authors: [{ name: "RouteFlow" }],
  creator: "RouteFlow",
  publisher: "RouteFlow",
  robots: "index, follow",
  openGraph: {
    type: "website",
    locale: "en_NG",
    url: "https://routeflow.app",
    title: "RouteFlow Abuja - Smart Urban Ride-Hailing",
    description: "Fast, reliable ride-hailing across Abuja (FCT).",
    siteName: "RouteFlow",
  },
  twitter: {
    card: "summary_large_image",
    title: "RouteFlow Abuja",
    description: "Fast, reliable ride-hailing across Abuja (FCT).",
  },
  icons: {
    icon: "/favicon.svg",
    apple: "/icon-192.png",
  },
  manifest: "/manifest.json",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${figtree.variable} h-full`} suppressHydrationWarning>
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
      </head>
      <body className="min-h-full bg-surface-light text-text-light dark:bg-surface-dark dark:text-text-dark antialiased">
        {children}
      </body>
    </html>
  );
}