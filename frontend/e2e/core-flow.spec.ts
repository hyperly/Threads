import { expect, test, type Page } from "@playwright/test";

function attachErrorCollector(page: Page) {
  const pageErrors: string[] = [];
  page.on("pageerror", (err) => pageErrors.push(err.message));
  return pageErrors;
}

test.describe("Threads Content Core E2E Regression Suite", () => {
  test("Today Overview, Workspace Switcher, Notification Center, Dark Mode, Locale & Quick Jump", async ({
    page,
  }) => {
    const pageErrors = attachErrorCollector(page);
    await page.goto("/");

    // Overview headline & key sections render
    await expect(page.getByRole("heading", { name: "今日概览" })).toBeVisible();
    await expect(page.getByRole("region", { name: "账号健康墙" })).toBeVisible();
    await expect(page.getByRole("region", { name: "本周 PR 占比仪表盘" })).toBeVisible();

    // Workspace switcher dropdown works
    const wsBtn = page.getByRole("button", { name: /切换品牌工作区|Switch brand workspace/ });
    await expect(wsBtn).toBeVisible();
    await wsBtn.click();
    await expect(page.getByText(/管理品牌与市场配置|Manage brands & markets/)).toBeVisible();
    await page.keyboard.press("Escape");

    // Notification center dropdown works
    const bellBtn = page.getByRole("button", { name: /打开通知中心|Open notifications/ });
    await expect(bellBtn).toBeVisible();
    await bellBtn.click();
    await expect(page.getByText(/通知与待办中心|Notifications/)).toBeVisible();
    await expect(page.getByText(/待审核候选稿件|Pending reviews/)).toBeVisible();
    await page.keyboard.press("Escape");

    // Dark mode toggle adds/removes .dark class on <html>
    const themeBtn = page.getByRole("button", { name: /切换明暗主题|Toggle dark mode/ });
    await themeBtn.click();
    await expect(page.locator("html")).toHaveClass(/dark/);
    await themeBtn.click();
    await expect(page.locator("html")).not.toHaveClass(/dark/);

    // Locale toggle switches navigation language zh <-> en and back
    const langBtn = page.getByRole("button", { name: /切换语言|Toggle language/ });
    await langBtn.click();
    await expect(page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Review Desk" })).toBeVisible();
    await langBtn.click();
    await expect(page.getByRole("navigation", { name: "主导航" }).getByRole("link", { name: "待审核" })).toBeVisible();

    // Quick jump palette (Ctrl+K) navigates cleanly
    await page.keyboard.press("Control+k");
    const searchInput = page.getByPlaceholder(/输入页面名称或关键词/);
    await expect(searchInput).toBeVisible();
    await searchInput.fill("审计日志");
    await page.getByRole("button", { name: /\/settings\/audit/ }).click();
    await expect(page).toHaveURL(/\/settings\/audit/);
    await expect(page.getByRole("heading", { name: "全站审计日志" })).toBeVisible();

    expect(pageErrors).toEqual([]);
  });

  test("Core Workflow Routes Render Cleanly (/review, /schedule, /inbox, /studio, /drafts)", async ({
    page,
  }) => {
    const pageErrors = attachErrorCollector(page);

    const routes: Array<{ path: string; heading: RegExp }> = [
      { path: "/review", heading: /待审核|审核/ },
      { path: "/schedule", heading: /排期日历|分账号/ },
      { path: "/inbox", heading: /互动收件箱/ },
      { path: "/studio", heading: /内容创作|创作/ },
      { path: "/drafts", heading: /稿件库/ },
    ];

    for (const r of routes) {
      await page.goto(r.path);
      await expect(page.locator("main")).toBeVisible();
      await expect(page.getByRole("heading", { name: r.heading }).first()).toBeVisible();
    }

    expect(pageErrors).toEqual([]);
  });

  test("Analytics, Library & Admin Settings Routes + Audit Logs Filter", async ({ page }) => {
    const pageErrors = attachErrorCollector(page);

    const routes: Array<{ path: string; heading: RegExp }> = [
      { path: "/insights/posts", heading: /数据与复盘/ },
      { path: "/insights/growth", heading: /数据与复盘/ },
      { path: "/insights/elements", heading: /数据与复盘/ },
      { path: "/library/cases", heading: /案例库/ },
      { path: "/library/insertions", heading: /植入语料/ },
      { path: "/personas", heading: /写作人设库/ },
      { path: "/brand", heading: /品牌与市场/ },
      { path: "/settings/accounts", heading: /Threads 账号管理/ },
      { path: "/settings/members", heading: /成员与角色权限/ },
      { path: "/settings/integrations", heading: /集成与接口诊断/ },
      { path: "/settings/billing", heading: /套餐与用量管理/ },
      { path: "/settings/audit", heading: /全站审计日志/ },
    ];

    for (const r of routes) {
      await page.goto(r.path);
      await expect(page.getByRole("heading", { name: r.heading }).first()).toBeVisible();
    }

    // Verify Audit Log tabs and search interaction on /settings/audit
    await page.getByRole("tab", { name: /案例变更/ }).click();
    await page.getByRole("tab", { name: /品牌版本/ }).click();
    await page.getByRole("tab", { name: /全部/ }).click();
    await page.getByRole("textbox", { name: "搜索审计日志" }).fill("v1");

    // Verify Threads OAuth Connect Wizard + Manual Token Paste both work on /settings/accounts
    await page.goto("/settings/accounts");
    await page.getByRole("button", { name: "一键 OAuth 绑定" }).click();
    await expect(page.getByRole("heading", { name: "Threads OAuth 一键授权绑定向导" })).toBeVisible();
    await page.getByRole("button", { name: /下一步：确认权限/ }).click();
    await expect(page.getByText(/即将向 Meta Threads 申请的 5 项权限/)).toBeVisible();
    await page.getByRole("button", { name: "改用手动粘贴 Token" }).click();
    await expect(page.getByRole("heading", { name: "添加 Threads 账号" })).toBeVisible();
    await page.keyboard.press("Escape");

    expect(pageErrors).toEqual([]);
  });

  test("Mobile Viewport Shows Bottom Quick Navigation Bar", async ({ page }) => {
    const pageErrors = attachErrorCollector(page);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/");

    const mobileNav = page.getByRole("navigation", { name: "移动端快捷导航" });
    await expect(mobileNav).toBeVisible();
    await mobileNav.getByRole("link", { name: "待审核" }).click();
    await expect(page).toHaveURL(/\/review/);

    expect(pageErrors).toEqual([]);
  });
});
