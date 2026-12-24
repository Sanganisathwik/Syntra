import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Verified — Autonomous AI Data Analyst",
  description:
    "Verified Autonomous AI Data Analyst with mathematical receipts, HITL repairs, and 100% golden eval accuracy.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full overflow-x-clip bg-[#f8fafc] text-[#0f172a] font-sans selection:bg-[#0f766e]/20">
        {children}
      </body>
    </html>
  );
}
