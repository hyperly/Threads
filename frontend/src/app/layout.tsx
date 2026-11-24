import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Threads Content Core — 三栏式人工审核台",
  description: "PRD-v3 P0 Three-Column Review Deck & Official Publisher Console",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
