from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

from app.models.account import Account, Persona
from app.models.candidate import Candidate
from app.models.memory_engage import PostComment, PostMemory
from app.models.publish import PublishTask
from app.services.engage import generate_reply_draft
from app.services.llm_provider import RuleBasedMockLLMProvider
from app.services.seed_loader import load_brand_from_json, load_persona_from_json, load_seed_cases
from app.services.threads_publisher import execute_publish_task, reset_circuit_breakers


def _seed(db):
    reset_circuit_breakers()
    load_brand_from_json(db)
    load_persona_from_json(db)
    load_seed_cases(db)


class _SpyLLMProvider(RuleBasedMockLLMProvider):
    def __init__(self) -> None:
        self.called_with: dict | None = None

    def draft_comment_reply(self, **kwargs) -> str:
        self.called_with = kwargs
        return "honestly he surprised me with that too haha"


def test_minor_10_llm_persona_comment_reply_and_minor_11_auto_storyline_tag(db_session):
    """Issues #10 & #11: generate_reply_draft delegates to LLMProvider with post/comment_angles, and publish auto-tags storyline_tag."""
    _seed(db_session)
    acct = db_session.scalar(select(Account))
    persona = db_session.scalar(select(Persona))
    assert acct is not None and persona is not None

    cand = Candidate(
        account_id=acct.id,
        persona_id=persona.id,
        genre="short-story",
        post_type="日常贴",
        body="movie guy brought two blankets to the outdoor screening without even being asked.",
        comment_angles=["ask if movie guy has a brother", "share best green flag", "react to blanket detail"],
        review_status="APPROVED",
    )
    db_session.add(cand)
    db_session.flush()

    task = PublishTask(
        candidate_id=cand.id,
        account_id=acct.id,
        scheduled_at=datetime.now(timezone.utc),
        status="SCHEDULED",
    )
    db_session.add(task)
    db_session.commit()

    # Publishing should automatically extract storyline_tag='storyline:movie-guy' in PostMemory (#11)
    published = execute_publish_task(db_session, task.id, dry_run=True)
    mem = db_session.scalar(select(PostMemory).where(PostMemory.publish_task_id == published.id))
    assert mem is not None
    assert mem.storyline_tag == "storyline:movie-guy"

    # Comment reply drafting should delegate to LLMProvider with post_body, comment_angles, and persona (#10)
    comment = PostComment(
        publish_task_id=published.id,
        account_id=acct.id,
        threads_post_id=published.threads_post_id or "p1",
        threads_comment_id="cmt_spy_1",
        author_username="reader_a",
        comment_text="omg that blanket move is top tier",
        is_skepticism=False,
        status="PENDING",
    )
    db_session.add(comment)
    db_session.commit()

    spy = _SpyLLMProvider()
    updated = generate_reply_draft(db_session, comment.id, llm_provider=spy)
    assert spy.called_with is not None
    assert "movie guy" in spy.called_with["post_body"]
    assert len(spy.called_with["comment_angles"]) == 3
    assert spy.called_with["persona"].id == persona.id
    assert updated.reply_draft == "honestly he surprised me with that too haha"
    assert updated.reply_qc_passed is True
