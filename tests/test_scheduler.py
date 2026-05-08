from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from app.repositories import message_repo, reminder_repo, rhythm_repo
from app.services.delivery_service import DeliveryService
from app.services.llm.base import LLMResponse
from app.services.scheduler_service import SchedulerService


@pytest.mark.asyncio
async def test_scheduler_creates_reminder_for_overdue_rhythm(mock_db):
    rhythm = await rhythm_repo.create_rhythm(mock_db, title="Разминка — 5 минут в день")
    await rhythm_repo.update_rhythm(
        mock_db,
        rhythm.id,
        last_done_at=datetime.now(timezone.utc) - timedelta(days=2),
    )

    created = await SchedulerService(mock_db).run()
    pending = await reminder_repo.get_pending(mock_db, before=datetime.now(timezone.utc) + timedelta(minutes=1))

    assert created >= 1
    assert len(pending) == 1
    assert pending[0].source_type == "rhythm"
    assert pending[0].source_id == rhythm.id


@pytest.mark.asyncio
async def test_scheduler_no_duplicate_reminders(mock_db):
    rhythm = await rhythm_repo.create_rhythm(mock_db, title="Разминка — 5 минут в день")
    await rhythm_repo.update_rhythm(
        mock_db,
        rhythm.id,
        last_done_at=datetime.now(timezone.utc) - timedelta(days=2),
    )
    scheduler = SchedulerService(mock_db)

    await scheduler.run()
    await scheduler.run()
    pending = await reminder_repo.get_pending(mock_db, before=datetime.now(timezone.utc) + timedelta(minutes=1))

    assert len(pending) == 1


@pytest.mark.asyncio
async def test_delivery_skips_empty_context_without_llm_call(mock_db):
    llm = AsyncMock()
    await reminder_repo.create_reminder(
        mock_db,
        source_type="task",
        source_id=1,
        priority="soft",
        scheduled_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    )

    delivered = await DeliveryService(mock_db, llm=llm).run()

    assert delivered == 0
    llm.chat.assert_not_called()


@pytest.mark.asyncio
async def test_delivery_pushes_hard_reminder_without_llm(mock_db):
    llm = AsyncMock()
    await reminder_repo.create_reminder(
        mock_db,
        source_type="rhythm",
        source_id=1,
        priority="hard",
        scheduled_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        message="Время: разминка",
    )

    delivered = await DeliveryService(mock_db, llm=llm).run()
    messages = await message_repo.get_recent_messages(mock_db, limit=5)

    assert delivered == 1
    assert messages[-1].content == "Время: разминка"
    llm.chat.assert_not_called()


@pytest.mark.asyncio
async def test_delivery_uses_llm_for_soft_relevant_context(mock_db):
    rhythm = await rhythm_repo.create_rhythm(mock_db, title="Разминка — 5 минут в день")
    await rhythm_repo.update_rhythm(
        mock_db,
        rhythm.id,
        last_done_at=datetime.now(timezone.utc) - timedelta(days=2),
    )
    await reminder_repo.create_reminder(
        mock_db,
        source_type="rhythm",
        source_id=rhythm.id,
        priority="soft",
        scheduled_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    llm = AsyncMock()
    llm.chat.return_value = LLMResponse(content="Пора отметить разминку.")

    delivered = await DeliveryService(mock_db, llm=llm).run()
    messages = await message_repo.get_recent_messages(mock_db, limit=5)

    assert delivered == 1
    assert messages[-1].content == "Пора отметить разминку."
    llm.chat.assert_called_once()


@pytest.mark.asyncio
async def test_debug_schedule_endpoint(client):
    response = await client.post("/api/debug/schedule")

    assert response.status_code == 200
    assert "created" in response.json()
