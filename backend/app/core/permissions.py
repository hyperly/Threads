"""Fine-grained resource:action RBAC permission catalog for 2 pragmatic roles:
- admin (管理员; plus internal org founder 'owner' with org:delete protection)
- operator (内容运营: unified content creation + review + scheduling/publishing + engagement)
"""

from __future__ import annotations

ALL_PERMISSIONS: frozenset[str] = frozenset(
    {
        # Organization, billing, security & audit (Admin only)
        "org:update",
        "org:delete",
        "billing:manage",
        "audit:read",
        "api_key:manage",
        "security:manage",
        # Team membership (Admin only)
        "member:invite",
        "member:update_role",
        "member:remove",
        # Threads accounts (connect/update/disconnect are Admin only)
        "threads_account:read",
        "threads_account:connect",
        "threads_account:update",
        "threads_account:disconnect",
        # Brand, market & persona
        "brand:read",
        "brand:write",
        "brand:rollback",
        "market:write",
        "persona:read",
        "persona:write",
        "persona:delete",
        # Case library
        "case:read",
        "case:write",
        "case:import",
        "case:admit",
        "case:override",
        "case:archive",
        # Generation & candidates
        "generation:create",
        "candidate:read",
        "candidate:edit",
        "candidate:submit",
        # Review
        "review:approve",
        "review:reject",
        "review:override_account_mismatch",
        # Publishing
        "publish:schedule",
        "publish:execute_now",
        "publish:cancel",
        "publish:delete_post",
        # Engagement & memory
        "engage:read",
        "engage:draft_reply",
        "engage:send_reply",
        "memory:read",
        "memory:write",
        # Analytics & integrations
        "analytics:read",
        "analytics:export",
        "integration:manage",
    }
)

# Unified Content Operator permissions:
# - Full autonomy on content generation, post review/approval, scheduling/publishing, and comment replies
# - Case library is READ-ONLY for operators (case admission/override/edit/import/archive are Admin-only)
OPERATOR_PERMISSIONS: frozenset[str] = frozenset(
    {
        "threads_account:read",
        "brand:read",
        "persona:read",
        "persona:write",
        "case:read",
        "generation:create",
        "candidate:read",
        "candidate:edit",
        "candidate:submit",
        "review:approve",
        "review:reject",
        "review:override_account_mismatch",
        "publish:schedule",
        "publish:execute_now",
        "publish:cancel",
        "publish:delete_post",
        "engage:read",
        "engage:draft_reply",
        "engage:send_reply",
        "memory:read",
        "memory:write",
        "analytics:read",
    }
)

# Backward-compatible aliases
EDITOR_PERMISSIONS: frozenset[str] = OPERATOR_PERMISSIONS
REVIEWER_PERMISSIONS: frozenset[str] = OPERATOR_PERMISSIONS

ADMIN_PERMISSIONS: frozenset[str] = ALL_PERMISSIONS - frozenset({"org:delete"})
OWNER_PERMISSIONS: frozenset[str] = ALL_PERMISSIONS

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "owner": OWNER_PERMISSIONS,
    "admin": ADMIN_PERMISSIONS,
    "operator": OPERATOR_PERMISSIONS,
    # Legacy aliases mapped to unified operator role
    "reviewer": OPERATOR_PERMISSIONS,
    "editor": OPERATOR_PERMISSIONS,
}


def normalize_role(role: str | None) -> str:
    r = (role or "operator").strip().lower()
    if r in {"operator", "reviewer", "editor"}:
        return "operator"
    if r in {"admin", "owner"}:
        return r
    return "operator"


def permissions_for_role(role: str | None, scopes: list[str] | tuple[str, ...] | None = None) -> frozenset[str]:
    """Return effective permissions for a role, optionally intersected with explicit API key scopes."""
    base = ROLE_PERMISSIONS.get((role or "").strip().lower(), OPERATOR_PERMISSIONS)
    if scopes:
        return base & frozenset(scopes)
    return base
