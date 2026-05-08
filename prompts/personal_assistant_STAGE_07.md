# Этап 7 — Интеграции

## Контекст

Продолжение проекта **Personal AI Assistant**. Этапы 1-6 выполнены, мониторинг LLM добавлен.

Перед выполнением прочитай `personal_assistant_MASTER.md`.

---

## Цель этапа

Агент получает данные из внешних источников автоматически:

- Базовые классы Pull/Push интеграций
- Реестр интеграций с auto-discovery
- RunningPortalClient — Pull, беговой портал
- HomeAssistantIntegration — Push, webhook
- RunningSource — новый источник в дереве контекста

После этого этапа: агент без вопросов знает твой прогресс по бегу и реагирует на события от Home Assistant.

---

## Структура новых файлов

```
app/integrations/
    base.py              # PullIntegration / PushIntegration ABC
    registry.py          # реестр, auto-discovery
    running_portal.py    # Pull — беговой портал
    home_assistant.py    # Push — Home Assistant

app/services/context/sources/
    running.py           # новый источник контекста
```

---

## app/integrations/base.py

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass

@dataclass
class IntegrationContext:
    """Данные которые интеграция возвращает в контекст"""
    source_name: str
    data: dict           # сырые данные
    summary: str         # готовая строка для LLM
    relevance_score: float = 0.3   # базовый score для pruner

class PullIntegration(ABC):
    """
    Интеграция которую ассистент опрашивает сам (по расписанию или по запросу).
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Уникальное имя интеграции"""
        ...

    @property
    def enabled(self) -> bool:
        """Включена ли интеграция (проверяет наличие конфига в .env)"""
        return True

    @abstractmethod
    async def fetch(self) -> IntegrationContext | None:
        """
        Получить данные.
        Возвращает None если данных нет или интеграция недоступна.
        Никогда не бросает исключений наружу — только логирует.
        """
        ...


class PushIntegration(ABC):
    """
    Интеграция которая сама присылает события через webhook.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @abstractmethod
    async def handle_event(self, payload: dict, db) -> str | None:
        """
        Обработать входящее событие.
        Возвращает текст сообщения для пользователя или None.
        """
        ...
```

---

## app/integrations/registry.py

```python
from app.integrations.base import PullIntegration, PushIntegration
from app.config import settings

def get_pull_integrations() -> list[PullIntegration]:
    """
    Возвращает все включённые Pull-интеграции.
    Добавить новую = создать класс и зарегистрировать здесь.
    """
    from app.integrations.running_portal import RunningPortalIntegration

    all_integrations = [
        RunningPortalIntegration(),
    ]

    return [i for i in all_integrations if i.enabled]


def get_push_integration(name: str) -> PushIntegration | None:
    """Найти Push-интеграцию по имени для webhook роутера"""
    from app.integrations.home_assistant import HomeAssistantIntegration

    registry = {
        "home_assistant": HomeAssistantIntegration(),
    }

    return registry.get(name)
```

---

## app/integrations/running_portal.py

```python
import httpx
from app.config import settings
from app.integrations.base import PullIntegration, IntegrationContext

class RunningPortalIntegration(PullIntegration):

    name = "running_portal"

    @property
    def enabled(self) -> bool:
        return bool(settings.RUNNING_PORTAL_URL)

    async def fetch(self) -> IntegrationContext | None:
        if not settings.RUNNING_PORTAL_URL:
            return None

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(
                    f"{settings.RUNNING_PORTAL_URL}/api/goals/monthly"
                )
                response.raise_for_status()
                data = response.json()
        except Exception as e:
            # Интеграция упала — логируем и возвращаем None
            # Не роняем всё приложение
            import logging
            logging.getLogger(__name__).warning(f"RunningPortal недоступен: {e}")
            return None

        summary = self._build_summary(data)
        relevance = self._compute_relevance(data)

        return IntegrationContext(
            source_name=self.name,
            data=data,
            summary=summary,
            relevance_score=relevance,
        )

    def _build_summary(self, data: dict) -> str:
        """Строит читаемую строку для LLM из ответа /api/goals/monthly"""
        status = data.get("status")

        if status == "no_goal":
            return "[Бег] Цель на месяц не задана"

        goal = data.get("goal", {})
        progress = data.get("progress", {})

        runs_goal = goal.get("runs_goal", "?")
        runs_done = progress.get("runs_count", 0)
        runs_remaining = data.get("runs_remaining", "?")
        km_goal = goal.get("km_goal", "?")
        km_done = progress.get("total_km", 0)
        days_remaining = data.get("days_remaining", "?")
        needed_per_day = data.get("needed_km_per_day", "?")

        status_emoji = {
            "on_track": "✅",
            "slightly_behind": "⚠️",
            "behind": "🔴",
        }.get(status, "")

        return (
            f"[Бег] {status_emoji} Цель: {runs_goal} пробежек / {km_goal} км\n"
            f"  Выполнено: {runs_done} пробежек / {km_done:.1f} км\n"
            f"  Осталось: {runs_remaining} пробежек за {days_remaining} дней\n"
            f"  Нужный темп: {needed_per_day} км/день\n"
            f"  Статус: {status}"
        )

    def _compute_relevance(self, data: dict) -> float:
        """Чем хуже статус — тем выше релевантность"""
        status = data.get("status")
        if status == "behind":
            return 0.7
        elif status == "slightly_behind":
            return 0.5
        elif status == "on_track":
            return 0.3
        return 0.2
```

---

## app/integrations/home_assistant.py

```python
from app.integrations.base import PushIntegration
from app.repositories import memory_repo, reminder_repo
from datetime import datetime

class HomeAssistantIntegration(PushIntegration):

    name = "home_assistant"

    # Маппинг entity_id → человекочитаемое описание и действие
    KNOWN_ENTITIES = {
        "sensor.trash_bin": {
            "full": ("мусорный бак полон", "Вынести мусор"),
        },
        "binary_sensor.door_left_open": {
            "on": ("дверь осталась открытой", "Закрыть дверь"),
        },
        # Добавлять новые сущности здесь по мере необходимости
    }

    async def handle_event(self, payload: dict, db) -> str | None:
        """
        Payload от Home Assistant:
        {
            "entity_id": "sensor.trash_bin",
            "state": "full",
            "friendly_name": "Мусорный бак"  # опционально
        }
        """
        entity_id = payload.get("entity_id", "")
        state = payload.get("state", "")
        friendly_name = payload.get("friendly_name", entity_id)

        # Известная сущность — обработать по маппингу
        if entity_id in self.KNOWN_ENTITIES:
            entity_states = self.KNOWN_ENTITIES[entity_id]
            if state in entity_states:
                fact, action_title = entity_states[state]

                # Сохранить факт в память
                await memory_repo.create_memory(
                    db,
                    content=fact,
                    category="event",
                    source="home_assistant",
                    importance=1,
                )

                # Поставить напоминание немедленно
                await reminder_repo.create_reminder(
                    db,
                    source_type="integration",
                    source_id=None,
                    priority="soft",
                    scheduled_at=datetime.now(),
                    message=f"🏠 {action_title}",
                )

                return f"Событие обработано: {fact}"

        # Неизвестная сущность — сохранить как факт для контекста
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
```

---

## app/services/context/sources/running.py

Новый источник в дереве контекста — встраивается наравне с tasks/goals/rhythms.

```python
from app.integrations.registry import get_pull_integrations
from app.services.context.relevance import RelevanceScore
from .base import ContextSource, BuildContext

class RunningSource(ContextSource):

    name = "running_portal"

    async def compute_relevance(self, ctx: BuildContext) -> RelevanceScore:
        score = RelevanceScore()

        # Упомянуто в сообщении?
        msg_lower = ctx.user_message.lower()
        running_keywords = ["бег", "пробеж", "пробежал", "км", "километр", "бегать"]
        if any(kw in msg_lower for kw in running_keywords):
            score.add(0.4, "упомянуто в сообщении")

        # Интеграция включена?
        integrations = get_pull_integrations()
        running = next((i for i in integrations if i.name == "running_portal"), None)
        if running:
            score.add(0.2, "интеграция активна")

        return score

    async def fetch(self, depth: str, ctx: BuildContext) -> str:
        integrations = get_pull_integrations()
        running = next((i for i in integrations if i.name == "running_portal"), None)

        if not running:
            return ""

        result = await running.fetch()
        if not result:
            return ""

        # Обновить score на основе реальных данных
        if depth == "brief":
            # Только статус одной строкой
            status = result.data.get("status", "unknown")
            return f"[Бег] статус: {status}"

        return result.summary
```

---

## Обновить app/services/context/builder.py

Добавить RunningSource в список источников агента:

```python
# app/services/agent/agent.py — в конструкторе Agent

from app.services.context.sources.running import RunningSource

self.context_builder = ContextBuilder(sources=[
    RhythmsSource(),
    TasksSource(),
    GoalsSource(),
    MemoriesSource(),
    RunningSource(),    # НОВОЕ
])
```

---

## app/api/webhooks.py — реализация

Заменить заглушку на реальный обработчик:

```python
from fastapi import APIRouter, Depends, HTTPException
from app.db.database import get_db
from app.integrations.registry import get_push_integration
from app.api.events import push_event

router = APIRouter(tags=["webhooks"])

@router.post("/webhooks/{integration_name}")
async def handle_webhook(
    integration_name: str,
    payload: dict,
    db=Depends(get_db),
):
    integration = get_push_integration(integration_name)

    if not integration:
        raise HTTPException(
            status_code=404,
            detail=f"Интеграция '{integration_name}' не найдена"
        )

    result = await integration.handle_event(payload, db)

    # Если интеграция поставила напоминание — доставить через SSE немедленно
    if result:
        from app.services.delivery_service import DeliveryService
        from app.dependencies import get_llm
        delivery = DeliveryService(db=db, llm=get_llm())
        await delivery.run()

    return {"status": "ok", "result": result}
```

---

## Обновить .env.example

```env
# Integrations
RUNNING_PORTAL_URL=http://localhost:8001
HOME_ASSISTANT_URL=http://homeassistant.local:8123
HOME_ASSISTANT_TOKEN=
```

---

## Обновить app/api/system.py — добавить статус интеграций

```python
@router.get("/api/integrations/status")
async def integrations_status():
    """Показывает статус всех зарегистрированных интеграций"""
    from app.integrations.registry import get_pull_integrations

    result = []
    for integration in get_pull_integrations():
        status = {"name": integration.name, "enabled": integration.enabled}
        if integration.enabled:
            try:
                ctx = await integration.fetch()
                status["status"] = "ok" if ctx else "no_data"
                status["summary"] = ctx.summary if ctx else None
            except Exception as e:
                status["status"] = "error"
                status["error"] = str(e)
        else:
            status["status"] = "disabled"
        result.append(status)

    return {"integrations": result}
```

---

## Тесты

### tests/test_integrations.py

```python
import pytest
from unittest.mock import patch, AsyncMock
from app.integrations.running_portal import RunningPortalIntegration

@pytest.mark.asyncio
async def test_running_portal_on_track():
    """RunningPortal правильно парсит on_track ответ"""
    integration = RunningPortalIntegration()

    mock_data = {
        "status": "on_track",
        "goal": {"runs_goal": 19, "km_goal": 190},
        "progress": {"runs_count": 8, "total_km": 76.0},
        "runs_remaining": 11,
        "days_remaining": 16,
        "needed_km_per_day": 3.13,
    }

    with patch("httpx.AsyncClient") as mock_client:
        mock_response = AsyncMock()
        mock_response.json.return_value = mock_data
        mock_client.return_value.__aenter__.return_value.get = AsyncMock(
            return_value=mock_response
        )
        result = await integration.fetch()

    assert result is not None
    assert result.relevance_score == 0.3
    assert "on_track" in result.summary

@pytest.mark.asyncio
async def test_running_portal_unavailable():
    """Если портал недоступен — возвращает None, не падает"""
    integration = RunningPortalIntegration()

    with patch("httpx.AsyncClient") as mock_client:
        mock_client.return_value.__aenter__.return_value.get = AsyncMock(
            side_effect=Exception("connection refused")
        )
        result = await integration.fetch()

    assert result is None

@pytest.mark.asyncio
async def test_home_assistant_trash_event(mock_db):
    """HA webhook для мусорного бака создаёт напоминание"""
    from app.integrations.home_assistant import HomeAssistantIntegration

    integration = HomeAssistantIntegration()
    result = await integration.handle_event(
        {"entity_id": "sensor.trash_bin", "state": "full"},
        mock_db,
    )

    assert result is not None
    assert "мусор" in result.lower()

@pytest.mark.asyncio
async def test_home_assistant_unknown_entity(mock_db):
    """Неизвестная сущность сохраняется в память"""
    from app.integrations.home_assistant import HomeAssistantIntegration

    integration = HomeAssistantIntegration()
    result = await integration.handle_event(
        {"entity_id": "sensor.unknown", "state": "42", "friendly_name": "Датчик"},
        mock_db,
    )

    assert result is not None
```

---

## Проверка после выполнения

```bash
# 1. Статус интеграций
curl http://localhost:8000/api/integrations/status
# → running_portal: ok/disabled, зависит от RUNNING_PORTAL_URL в .env

# 2. Если беговой портал запущен — проверить контекст
curl "http://localhost:8000/api/context/debug?message=как+мои+пробежки"
# → running_portal должен быть в active_sources

# 3. Проверить webhook Home Assistant
curl -X POST http://localhost:8000/api/webhooks/home_assistant \
  -H "Content-Type: application/json" \
  -d '{"entity_id": "sensor.trash_bin", "state": "full"}'
# → {"status": "ok", "result": "Событие обработано: мусорный бак полон"}

# 4. Проверить что напоминание попало в очередь и доставилось
curl http://localhost:8000/api/stats/llm/recent
# → должен быть вызов source=delivery

# 5. Тесты
pytest tests/test_integrations.py -v
```

---

## Что НЕ делать в этом этапе

- Не реализовывать другие интеграции (медицина, лекарства) — архитектура готова, реализуешь по образцу сам
- Не делать аутентификацию webhook — это одиночное личное приложение
- Не делать полноценный UI — это Этап 8
