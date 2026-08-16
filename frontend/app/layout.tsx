import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";
import { Providers } from "@/components/providers";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });

export const metadata: Metadata = {
  title: {
    default: "Saral Healthcare",
    template: "%s | Saral Healthcare",
  },
  description:
    "World-class medical care across Kanpur, Lucknow & Gorakhpur with AI-powered patient experience.",
  keywords: ["hospital", "healthcare", "doctors", "appointments", "Kanpur", "Lucknow", "Gorakhpur"],
};

// `data-scroll-behavior="smooth"` opts into Next's scroll override on route
// changes. globals.css sets `html { scroll-behavior: smooth }`, and from Next 16
// the router no longer forces instant scroll-to-top on navigation without it.
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-scroll-behavior="smooth" suppressHydrationWarning>
      <body className={`${inter.variable} font-sans antialiased`}>
        <a href="#main-content" className="skip-link">
          Skip to main content
        </a>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
