import type { Metadata } from "next";
import { ConsoleNav } from "@/components/ConsoleNav";
import "./globals.css";

export const metadata: Metadata = {
  title: "Threads Content Core — 内容内核控制台",
  description: "PRD-v3 P0 Modular Monolith Console: 案例准入 · 选题组装 · 三栏审核 · 元素复盘",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body className="min-h-screen antialiased">
        <ConsoleNav />
        {children}
      </body>
    </html>
  );
}
