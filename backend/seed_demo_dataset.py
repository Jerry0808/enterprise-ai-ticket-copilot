"""Explicit, non-destructive local PostgreSQL demo input seeding.

Requires DEMO_DATABASE_URL; never falls back to DATABASE_URL. Existing demo
Tickets are left unchanged, including any later real AI enrichment.
"""
from __future__ import annotations

import os
import sys
from contextlib import contextmanager

from sqlalchemy import inspect
from sqlalchemy.engine import Engine, URL, make_url
from sqlmodel import Session, SQLModel, select

from database import create_database_engine
from models import KnowledgeEntry, Ticket
import seed_knowledge


DEMO_TICKETS = (
    dict(customer_name="林語晴", customer_email="lin.yuqing@example.com",
         subject="付款後出現兩筆信用卡扣款", channel="email", priority="high",
         description="第一次付款後，訂單一直顯示處理中，我以為沒有成功就又付款一次。\n現在信用卡上看到兩筆金額相近的扣款，訂單仍顯示付款處理中。\n想請問是否重複扣款，以及該如何確認？"),
    dict(customer_name="陳柏宇", customer_email="chen.boyu@example.com",
         subject="退款完成後仍未收到款項", channel="email", priority="medium",
         description="先前申請的退款已收到核准通知，但目前還沒有看到款項入帳。\n想請問應該如何確認退款進度，以及是否需要提供其他資料？"),
    dict(customer_name="王心瑜", customer_email="wang.xinyu@example.com",
         subject="收到非本人登入通知且收不到驗證碼", channel="web form", priority="high",
         description="我收到一封不是本人操作的登入通知，想先確認帳號是否安全。\n目前嘗試登入時，一直收不到雙因素驗證碼，無法進入帳號。\n請問現在可以如何保護帳號並恢復登入？"),
    dict(customer_name="張家豪", customer_email="zhang.jiahao@example.com",
         subject="包裹已超過預計送達日期", channel="email", priority="medium",
         description="包裹已比原本預計送達日期晚了約三天，物流頁面仍顯示運送中。\n想確認包裹目前的狀態，以及大概何時可以收到？"),
    dict(customer_name="黃思妤", customer_email="huang.siyu@example.com",
         subject="仍然無法登入帳號", channel="web form", priority="medium",
         description="我還是不能登入，請幫忙。"),
)


def validate_demo_url(raw_url: str | None) -> URL:
    if not raw_url:
        raise ValueError("DEMO_DATABASE_URL is required; no database fallback is allowed.")
    try:
        url = make_url(raw_url)
    except Exception:
        raise ValueError("Invalid demo database configuration.") from None
    if url.get_backend_name() != "postgresql" or "demo" not in (url.database or "").lower():
        raise ValueError("Only an explicitly named PostgreSQL demo database is allowed.")
    if url.host not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("Only local PostgreSQL demo databases are allowed.")
    return url


def inspect_existing_demo(engine: Engine) -> None:
    """Reject foreign data before create_all or canonical seed can write."""
    tables = set(inspect(engine).get_table_names())
    identities = {(item["customer_email"], item["subject"]) for item in DEMO_TICKETS}
    with Session(engine) as session:
        if "ticket" in tables:
            tickets = session.exec(select(Ticket)).all()
            keys = [(ticket.customer_email, ticket.subject) for ticket in tickets]
            if any(key not in identities for key in keys) or len(keys) != len(set(keys)):
                raise ValueError("Existing database contains unrelated or duplicate Tickets; nothing was changed.")
            print(f"Existing demo Tickets: {len(tickets)}")
        if "knowledge_entry" in tables:
            ids = {row.id for row in session.exec(select(KnowledgeEntry)).all()}
            canonical_ids = {row.id for row in seed_knowledge.knowledge_items}
            if not ids.issubset(canonical_ids):
                raise ValueError("Existing database contains noncanonical Knowledge; nothing was changed.")
            print(f"Existing canonical Knowledge: {len(ids)}")


@contextmanager
def canonical_seed_target(engine: Engine):
    # The existing seed owns its engine as a module global. Scoped redirection
    # reuses that exact implementation without changing application behavior.
    previous = seed_knowledge.engine
    seed_knowledge.engine = engine
    try:
        yield
    finally:
        seed_knowledge.engine = previous


def seed_ticket_inputs(session: Session) -> tuple[int, int]:
    created = unchanged = 0
    for values in DEMO_TICKETS:
        existing = session.exec(select(Ticket).where(
            Ticket.customer_email == values["customer_email"],
            Ticket.subject == values["subject"],
        )).one_or_none()
        if existing is not None:
            unchanged += 1
            continue
        session.add(Ticket(**values))
        created += 1
    session.commit()
    return created, unchanged


def main() -> int:
    engine = None
    try:
        url = validate_demo_url(os.getenv("DEMO_DATABASE_URL"))
        print(f"Target database: {url.database}")
        engine = create_database_engine(url)
        inspect_existing_demo(engine)
        SQLModel.metadata.create_all(engine)
        with canonical_seed_target(engine):
            seed_knowledge.seed_knowledge()
        with Session(engine) as session:
            created, unchanged = seed_ticket_inputs(session)
        print(f"Demo Tickets — Created: {created}; Unchanged: {unchanged}")
        return 0
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1
    except Exception:
        # Driver errors may include connection strings. Never dump them here.
        print("Demo seed failed; inspect local database availability/configuration. No data was deleted.", file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
