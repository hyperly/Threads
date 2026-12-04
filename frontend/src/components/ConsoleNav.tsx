"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const NAV_ITEMS = [
  { href: "/overview", label: "总览", desc: "PG-01 今日待审、告警、排期与浏览量排行" },
  { href: "/brands", label: "品牌配置", desc: "PG-04 品牌包/市场包与版本" },
  { href: "/test-api", label: "API 诊断", desc: "PG-03 Meta 应用凭据与接口一键诊断" },
  { href: "/accounts", label: "账号与人设", desc: "PG-02 / PG-05 账号与写作人设" },
  { href: "/cases", label: "案例库", desc: "PG-06 参考案例与准入" },
  { href: "/studio", label: "内容工作台", desc: "PG-07 选题、组装与多变体生成" },
  { href: "/", label: "审核台", desc: "PG-08 预览、直改、局部重生成" },
  { href: "/publish", label: "排期发布", desc: "PG-09 账号泳道拖拽日历与发布" },
  { href: "/analytics", label: "已发帖/复盘", desc: "PG-10 浏览量排行、评论互动、记忆与涨粉" },
];

export function ConsoleNav() {
  const pathname = usePathname();

  return (
    <nav className="border-b border-slate-200 bg-slate-900 text-white">
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-3 px-6 py-2.5">
        <div className="flex items-center gap-2.5">
          <span className="rounded bg-indigo-500 px-2 py-0.5 font-mono text-xs font-bold">THREADS CORE</span>
          <span className="text-xs text-slate-300">v5.1 一期控制台</span>
        </div>

        <div className="flex flex-wrap items-center gap-1">
          {NAV_ITEMS.map((item) => {
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                title={item.desc}
                className={`rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${active
                    ? "bg-indigo-600 text-white shadow-sm"
                    : "text-slate-300 hover:bg-slate-800 hover:text-white"
                  }`}
              >
                {item.label}
              </Link>
            );
          })}
        </div>
      </div>
    </nav>
  );
}
