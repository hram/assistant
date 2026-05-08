from __future__ import annotations

from datetime import datetime, timezone

from app.integrations.base import PushIntegration
from app.repositories import memory_repo, reminder_repo


class HomeAssistantIntegration(PushIntegration):
    @property
    def name(self) -> str:
        return "home_assistant"

    KNOWN_ENTITIES = {
        "sensor.trash_bin": {
            "full": ("мусорный бак полон", "Вынести мусор"),
        },
        "binary_sensor.door_left_open": {
            "on": ("дверь осталась открытой", "Закрыть дверь"),
        },
    }

    async def handle_event(self, payload: dict, db) -> str | None:
        entity_id = payload.get("entity_id", "")
        state = payload.get("state", "")
        friendly_name = payload.get("friendly_name", entity_id)

        if entity_id in self.KNOWN_ENTITIES:
            entity_states = self.KNOWN_ENTITIES[entity_id]
            if state in entity_states:
                fact, action_title = entity_states[state]
                await memory_repo.create_memory(
                    db,
                    content=fact,
                    category="event",
                    source="home_assistant",
                    importance=1,
                )
                await reminder_repo.create_reminder(
                    db,
                    source_type="integration",
                    source_id=None,
                    priority="soft",
                    scheduled_at=datetime.now(timezone.utc),
                    message=f"Дом: {action_title}",
                )
                return f"Событие обработано: {fact}"

        if entity_id and state:
            fact = f"{friendly_name}: {state}"
            await memory_repo.create_memory(
                db,
                content=fact,
                category="event",
                source="home_assistant",
                importance=2,
            )
            return f"Событие записано: {fact}"

        return None
