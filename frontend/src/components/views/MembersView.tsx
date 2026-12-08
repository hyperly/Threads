"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import * as Dialog from "@radix-ui/react-dialog";
import { toast } from "sonner";
import {
  CheckCircle2,
  Edit3,
  KeyRound,
  Lock,
  Plus,
  RefreshCw,
  Shield,
  ShieldCheck,
  Trash2,
  UserCog,
  Users,
  X,
} from "lucide-react";

import { ConfirmDialog } from "@/components/biz/ConfirmDialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  createUser,
  deleteUser,
  fetchAuthStatus,
  fetchUsers,
  TeamUserItem,
  updateUser,
  UserRole,
} from "@/lib/api";
import { errorMessage } from "@/lib/api/errors";
import { useLocale } from "@/lib/i18n/locale";

const ROLE_CARDS: Array<{
  role: "admin" | "operator";
  title: string;
  tone: "default" | "info" | "muted";
  permissions: string[];
}> = [
  {
    role: "admin",
    title: "管理员 (admin)",
    tone: "default",
    permissions: [
      "案例库复核准入、特批放行、编辑、批量导入与淘汰归档",
      "成员账号管理、团队邀请与工作区 API Key 签发",
      "Threads 账号凭据绑定、Meta 应用、LLM 网关 / BYOK、品牌包与套餐审计",
      "包含内容运营的全部创作、帖子复核、排期与互动权限",
    ],
  },
  {
    role: "operator",
    title: "内容运营 (operator)",
    tone: "info",
    permissions: [
      "一般帖子全链路自主复核：创作生成、待审核放行/打回、排期与发布",
      "互动收件箱评论同步、回复草稿与自主复核发送、已发帖删除",
      "案例库只读检索引用、人设维护与数据复盘",
      "不可复核/修改案例库、不可修改系统凭据、账单与成员权限",
    ],
  },
];

function normalizeUiRole(role: UserRole | string): "admin" | "operator" {
  return role === "owner" || role === "admin" ? "admin" : "operator";
}

const memberSchema = z.object({
  username: z
    .string()
    .min(2, "用户名至少 2 位")
    .max(64, "用户名过长")
    .regex(/^[a-zA-Z0-9_.\-]+$/, "仅支持字母、数字、点、横杠与下划线"),
  display_name: z.string().min(1, "请填写成员姓名"),
  role: z.enum(["admin", "operator"]),
  is_active: z.boolean(),
  password: z.string(),
});

type MemberFormValues = z.infer<typeof memberSchema>;

function fmtDate(iso: string | null) {
  if (!iso) return "从未登录";
  return new Date(iso).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export default function MembersView() {
  const queryClient = useQueryClient();
  const { t } = useLocale();
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<TeamUserItem | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<TeamUserItem | null>(null);

  const { data: auth } = useQuery({
    queryKey: ["auth-status"],
    queryFn: () => fetchAuthStatus(),
    staleTime: 60_000,
  });

  const {
    data: users = [],
    isLoading,
    isFetching,
    refetch,
  } = useQuery({
    queryKey: ["team-users"],
    queryFn: () => fetchUsers(),
    staleTime: 30_000,
  });

  const form = useForm<MemberFormValues>({
    resolver: zodResolver(memberSchema),
    defaultValues: {
      username: "",
      display_name: "",
      role: "operator",
      is_active: true,
      password: "",
    },
  });

  const openCreate = () => {
    setEditing(null);
    form.reset({
      username: "",
      display_name: "",
      role: "operator",
      is_active: true,
      password: "",
    });
    setModalOpen(true);
  };

  const openEdit = (u: TeamUserItem) => {
    setEditing(u);
    form.reset({
      username: u.username,
      display_name: u.display_name,
      role: normalizeUiRole(u.role),
      is_active: u.is_active,
      password: "",
    });
    setModalOpen(true);
  };

  const onSubmit = async (values: MemberFormValues) => {
    try {
      if (editing) {
        if (values.password && values.password.length < 8) {
          form.setError("password", { message: "重置密码长度至少 8 位" });
          return;
        }
        await updateUser(editing.id, {
          display_name: values.display_name.trim(),
          role: values.role,
          is_active: values.is_active,
          new_password: values.password ? values.password : undefined,
        });
        toast.success(`已更新成员「${values.display_name.trim()}」`);
      } else {
        if (!values.password || values.password.length < 8) {
          form.setError("password", { message: "初始密码长度至少 8 位" });
          return;
        }
        await createUser({
          username: values.username.trim(),
          display_name: values.display_name.trim(),
          role: values.role,
          password: values.password,
        });
        toast.success(`已创建成员「${values.display_name.trim()}」`);
      }
      setModalOpen(false);
      await queryClient.invalidateQueries({ queryKey: ["team-users"] });
    } catch (err) {
      toast.error(`保存成员失败：${errorMessage(err)}`);
    }
  };

  const handleConfirmDelete = async () => {
    if (!confirmDelete) return;
    try {
      await deleteUser(confirmDelete.id);
      setConfirmDelete(null);
      await queryClient.invalidateQueries({ queryKey: ["team-users"] });
      toast.success(`已删除成员「${confirmDelete.display_name}」`);
    } catch (err) {
      toast.error(`删除失败：${errorMessage(err)}`);
    }
  };

  return (
    <main className="mx-auto max-w-[1440px] space-y-5 p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-border bg-white p-5 shadow-sm">
        <div>
          <h1 className="flex items-center gap-2 text-xl font-bold text-foreground">
            <UserCog className="h-5 w-5 text-primary" aria-hidden="true" />
            {t("成员与角色权限（RBAC）", "Members & Roles (RBAC)")}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {t(
              "精简双角色权限模型：按管理员 / 内容运营划分职责，保护系统凭据与账单安全，业务链路一贯到底",
              "Simplified 2-role RBAC: Admin for system/credentials/billing, Content Operator for end-to-end creation, review & publishing",
            )}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => void refetch()} disabled={isFetching}>
            <RefreshCw className={`h-4 w-4 ${isFetching ? "animate-spin" : ""}`} aria-hidden="true" />
            {t("刷新", "Refresh")}
          </Button>
          <Button size="sm" onClick={openCreate}>
            <Plus className="h-4 w-4" aria-hidden="true" />
            {t("新建成员", "Add Member")}
          </Button>
        </div>
      </div>

      {/* Auth Mode Status Notice */}
      <div
        className={`flex flex-wrap items-center justify-between gap-3 rounded-lg border px-4 py-3 text-xs ${
          auth?.auth_enabled
            ? "border-emerald-200 bg-emerald-50/70 text-emerald-900"
            : "border-amber-200 bg-amber-50/70 text-amber-900"
        }`}
      >
        <div className="flex items-center gap-2">
          {auth?.auth_enabled ? (
            <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />
          ) : (
            <Lock className="h-4 w-4 shrink-0 text-amber-600" aria-hidden="true" />
          )}
          <span>
            {auth?.auth_enabled
              ? "团队登录与 RBAC 权限校验已生效：所有接口均受 HttpOnly 签名会话与角色策略保护。"
              : "当前处于本地免登开发模式（API_AUTH_ENABLED=false）。你可以提前在此建好管理员与内容运营账号，对外或团队共享部署时在 backend/.env 开启 API_AUTH_ENABLED=true 即刻生效。"}
          </span>
        </div>
      </div>

      {/* RBAC Role Matrix */}
      <section aria-label="角色权限说明" className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {ROLE_CARDS.map((card) => (
          <div key={card.role} className="rounded-lg border border-border bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-1.5 text-sm font-bold text-foreground">
                <Shield className="h-4 w-4 text-primary" aria-hidden="true" />
                {card.title}
              </h2>
              <Badge tone={card.tone}>
                {users.filter((u) => normalizeUiRole(u.role) === card.role && u.is_active).length} 人
              </Badge>
            </div>
            <ul className="mt-3 space-y-1.5 text-xs text-muted-foreground">
              {card.permissions.map((p) => (
                <li key={p} className="flex items-start gap-1.5">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" aria-hidden="true" />
                  <span>{p}</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </section>

      {/* Members Table */}
      <section className="overflow-hidden rounded-lg border border-border bg-white shadow-sm">
        <div className="border-b border-border px-4 py-3 text-sm font-bold text-foreground flex items-center gap-2">
          <Users className="h-4 w-4 text-primary" aria-hidden="true" />
          团队成员列表（{users.length}）
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border bg-muted/70 text-xs text-muted-foreground">
              <tr>
                <th className="px-4 py-3 font-semibold">成员</th>
                <th className="px-4 py-3 font-semibold">角色</th>
                <th className="px-4 py-3 font-semibold">状态</th>
                <th className="px-4 py-3 font-semibold">最近登录</th>
                <th className="px-4 py-3 text-right font-semibold">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/80">
              {isLoading ? (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center text-muted-foreground">
                    正在加载成员列表…
                  </td>
                </tr>
              ) : users.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-10 text-center text-muted-foreground">
                    尚未创建团队成员。点击右上角「新建成员」添加第一位管理员或内容运营。
                  </td>
                </tr>
              ) : (
                users.map((u) => {
                  const normalized = normalizeUiRole(u.role);
                  const roleCard = ROLE_CARDS.find((r) => r.role === normalized);
                  return (
                    <tr key={u.id} className="hover:bg-muted/30">
                      <td className="px-4 py-3">
                        <p className="font-semibold text-foreground">{u.display_name}</p>
                        <p className="font-mono text-xs text-muted-foreground">@{u.username}</p>
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={roleCard?.tone ?? "muted"}>
                          {roleCard?.title ?? u.role}
                        </Badge>
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={u.is_active ? "success" : "danger"}>
                          {u.is_active ? "已启用" : "已停用"}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-muted-foreground">
                        {fmtDate(u.last_login_at)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <Button variant="outline" size="sm" onClick={() => openEdit(u)}>
                            <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                            编辑 / 重置密码
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label={`删除成员 ${u.username}`}
                            onClick={() => setConfirmDelete(u)}
                            className="text-rose-600 hover:bg-rose-50 hover:text-rose-700"
                          >
                            <Trash2 className="h-4 w-4" aria-hidden="true" />
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Create / Edit Member Dialog */}
      <Dialog.Root open={modalOpen} onOpenChange={setModalOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-xs" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[92vw] max-w-md -translate-x-1/2 -translate-y-1/2 rounded-lg border border-border bg-white p-6 shadow-md focus:outline-none">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <Dialog.Title className="text-base font-bold text-foreground">
                {editing ? `编辑成员：${editing.display_name}` : "新建团队成员"}
              </Dialog.Title>
              <Dialog.Close asChild>
                <button type="button" aria-label="关闭弹窗" className="rounded p-1 text-muted-foreground hover:bg-muted">
                  <X className="h-4 w-4" />
                </button>
              </Dialog.Close>
            </div>

            <form onSubmit={form.handleSubmit(onSubmit)} className="mt-4 space-y-3.5 text-sm">
              <div>
                <label htmlFor="m-username" className="mb-1 block text-xs font-semibold text-foreground">
                  登录用户名 *
                </label>
                <input
                  id="m-username"
                  disabled={Boolean(editing)}
                  {...form.register("username")}
                  placeholder="如：alice_review"
                  className="h-9 w-full rounded-md border border-border px-3 font-mono text-xs disabled:bg-muted"
                />
                {form.formState.errors.username && (
                  <p className="mt-1 text-xs text-danger">{form.formState.errors.username.message}</p>
                )}
              </div>

              <div>
                <label htmlFor="m-display" className="mb-1 block text-xs font-semibold text-foreground">
                  成员姓名 *
                </label>
                <input
                  id="m-display"
                  {...form.register("display_name")}
                  placeholder="如：Alice（审核负责人）"
                  className="h-9 w-full rounded-md border border-border px-3 text-sm"
                />
                {form.formState.errors.display_name && (
                  <p className="mt-1 text-xs text-danger">{form.formState.errors.display_name.message}</p>
                )}
              </div>

              <div>
                <label htmlFor="m-role" className="mb-1 block text-xs font-semibold text-foreground">
                  角色权限
                </label>
                <select
                  id="m-role"
                  {...form.register("role")}
                  className="h-9 w-full rounded-md border border-border bg-white px-3 text-xs"
                >
                  <option value="admin">管理员 (admin) — 系统管理 + 全部运营权限</option>
                  <option value="operator">内容运营 (operator) — 创作、审核、排期、发帖与互动</option>
                </select>
              </div>

              <div>
                <label htmlFor="m-pwd" className="mb-1 flex items-center gap-1 text-xs font-semibold text-foreground">
                  <KeyRound className="h-3.5 w-3.5" aria-hidden="true" />
                  {editing ? "重置密码（留空则保持原密码）" : "初始密码（至少 8 位）*"}
                </label>
                <input
                  id="m-pwd"
                  type="password"
                  autoComplete="new-password"
                  {...form.register("password")}
                  placeholder={editing ? "如需重置请输入至少 8 位新密码" : "至少 8 位强密码"}
                  className="h-9 w-full rounded-md border border-border px-3 text-sm"
                />
                {form.formState.errors.password && (
                  <p className="mt-1 text-xs text-danger">{form.formState.errors.password.message}</p>
                )}
              </div>

              {editing && (
                <label className="flex items-center gap-2 text-xs text-foreground">
                  <input type="checkbox" {...form.register("is_active")} />
                  启用该账号（取消勾选后该成员会话将立即失效）
                </label>
              )}

              <div className="flex justify-end gap-2 border-t border-border pt-4">
                <Button type="button" variant="outline" size="sm" onClick={() => setModalOpen(false)}>
                  取消
                </Button>
                <Button type="submit" size="sm" disabled={form.formState.isSubmitting}>
                  {form.formState.isSubmitting ? "保存中…" : editing ? "保存更改" : "创建成员"}
                </Button>
              </div>
            </form>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      <ConfirmDialog
        open={Boolean(confirmDelete)}
        onOpenChange={(open) => {
          if (!open) setConfirmDelete(null);
        }}
        title={`确认删除成员「${confirmDelete?.display_name ?? ""}」？`}
        description="删除后该成员将立即失去登录与接口访问权限，此操作不可恢复。"
        confirmLabel="确认删除"
        tone="danger"
        onConfirm={() => void handleConfirmDelete()}
      />
    </main>
  );
}
