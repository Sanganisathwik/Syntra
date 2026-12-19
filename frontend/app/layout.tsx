import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "SYNTRA — Autonomous AI Data Analyst",
  description:
    "Autonomous AI Data Analyst with mathematical invariants, HITL repairs, and DuckDB speed.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full bg-[#f8f7f3] text-[#171717] font-sans selection:bg-[#4f46e5]/20">
        {children}
      </body>
    </html>
  );
}
