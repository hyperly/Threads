from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
import app.models  # noqa: F401
from app.schemas.case import ReferenceCaseCandidateInput
from app.services.admission import run_cl1_checks
from app.services.analytics import collect_due_insights
from app.services.llm_provider import get_llm_provider
from app.services.seed_loader import (
    DEFAULT_BRAND_JSON_PATH,
    DEFAULT_PERSONA_JSON_PATH,
    DEFAULT_SEED_CASES_PATH,
    load_brand_from_json,
    load_persona_from_json,
    load_seed_cases,
)
from app.services.threads_publisher import fetch_threads_recent_posts, verify_threads_profile

app = typer.Typer(help="Threads Content Core CLI (P0-1 Case Library & Admission)")
console = Console()


@app.command("init-db")
def init_db() -> None:
    """Create all database tables (dev shortcut; use Alembic in production)."""

    Base.metadata.create_all(bind=engine)
    console.print("[green]Database tables created successfully.[/green]")


@app.command("check-cases")
def check_cases(
    file: Path = typer.Option(DEFAULT_SEED_CASES_PATH, "--file", "-f", help="Path to cases JSON file"),
    market: str = typer.Option("US", "--market", "-m", help="Target campaign market"),
    live_url: bool = typer.Option(False, "--live-url", help="Perform live HTTP HEAD check on URLs"),
) -> None:
    """Run CL-1 ten deterministic checks on all cases in a JSON file."""

    raw = json.loads(file.read_text(encoding="utf-8"))
    cases_list = raw.get("cases", raw) if isinstance(raw, dict) else raw

    table = Table(title=f"CL-1 Admission Check ({file.name})")
    table.add_column("Case ID", style="cyan")
    table.add_column("Title")
    table.add_column("Elements", justify="right")
    table.add_column("CL-1 Status")
    table.add_column("Failed / Warnings")

    passed_count = 0
    total_elements = 0

    for item in cases_list:
        candidate = ReferenceCaseCandidateInput.model_validate(item)
        res = run_cl1_checks(candidate, campaign_market=market, check_url_live=live_url)
        total_elements += len(candidate.elements)
        if res.passed:
            passed_count += 1
            status_str = "[green]PASS[/green]"
            note = "; ".join(res.warnings) if res.warnings else "-"
        else:
            status_str = "[red]FAIL[/red]"
            note = ", ".join(res.failed_codes)
        table.add_row(candidate.case_id, candidate.title_zh, str(len(candidate.elements)), status_str, note)

    console.print(table)
    console.print(f"Summary: {passed_count}/{len(cases_list)} cases passed, {total_elements} elements total.")
    if passed_count != len(cases_list):
        raise typer.Exit(code=1)


@app.command("seed-db")
def seed_db(
    cases_file: Path = typer.Option(DEFAULT_SEED_CASES_PATH, "--cases", help="Path to seed cases.json"),
    brand_file: Path = typer.Option(DEFAULT_BRAND_JSON_PATH, "--brand", help="Path to brand JSON"),
    persona_file: Path = typer.Option(DEFAULT_PERSONA_JSON_PATH, "--persona", help="Path to persona JSON"),
) -> None:
    """Initialize tables and load Brand, Persona, and seed-v1 cases into DB."""

    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        brand = load_brand_from_json(db, brand_file)
        persona = load_persona_from_json(db, persona_file)
        stats = load_seed_cases(db, cases_file)

    console.print(
        f"[green]Seeded Brand '{brand.brand_id}', Persona '{persona.persona_key}', "
        f"Cases: admitted={stats['admitted']}, skipped={stats['skipped']}, failed={stats['failed']}.[/green]"
    )
    if stats["failed"] > 0:
        raise typer.Exit(code=1)


@app.command("sync-insights")
def sync_insights(
    dry_run: bool = typer.Option(True, "--dry-run/--live", help="Use mock metrics or live Threads Insights API"),
) -> None:
    """Collect due D1/D3/D7 Threads Insights snapshots for all published posts (PUB-3)."""

    with SessionLocal() as db:
        result = collect_due_insights(db, dry_run=dry_run)
    console.print(f"[green]Collected {result.collected_count} due D1/D3/D7 insights snapshots.[/green]")


@app.command("verify-connections")
def verify_connections() -> None:
    """Verify live DeepSeek LLM API and Threads OAuth Token (/v1.0/me) connectivity."""

    # 1. Verify Threads OAuth Token
    token = settings.threads_access_token.strip()
    if not token:
        console.print("[red]THREADS_ACCESS_TOKEN 未配置[/red]")
    else:
        try:
            profile = verify_threads_profile(token)
            posts = fetch_threads_recent_posts(token, limit=3)
            console.print(
                f"[green]Threads API OK[/green]: @{profile.get('username')} "
                f"(id={profile.get('id')}, name={profile.get('name')}, recent_posts={len(posts)})"
            )
        except Exception as exc:
            console.print(f"[red]Threads API 失败[/red]: {exc}")

    # 2. Verify DeepSeek LLM Provider
    provider = get_llm_provider()
    console.print(f"LLM Provider: {provider.__class__.__name__} (model={settings.llm_model}, base={settings.llm_base_url})")
    if settings.llm_api_key and settings.llm_provider != "mock":
        try:
            from app.schemas.generation import GenerationPlanRequest
            from app.services.assembly import build_generation_plan
            from app.services.generation_service import execute_generation_plan
            from app.schemas.generation import GenerationExecuteRequest

            with SessionLocal() as db:
                plan = build_generation_plan(
                    db,
                    GenerationPlanRequest(
                        genre="short-story",
                        topic="weekend muay thai date",
                        want_pr=True,
                        fit_point="muay thai",
                        seed=7,
                    ),
                )
                res = execute_generation_plan(
                    db,
                    GenerationExecuteRequest(plan=plan, render_asset=False, persist=False),
                    llm_provider=provider,
                )
            console.print(
                f"[green]DeepSeek LLM OK[/green]: gate_passed={res.gate_report.passed}, "
                f"ai_score={res.gate_report.ai_flavor_score}, len={len(res.draft.body)}"
            )
            console.print(f"Sample Draft:\n{res.draft.body}")
        except Exception as exc:
            console.print(f"[red]DeepSeek LLM 失败[/red]: {exc}")


if __name__ == "__main__":
    app()
