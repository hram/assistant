# Этап 5 — Дерево контекста

## Контекст

Продолжение проекта **Personal AI Assistant**. Этапы 1-4 выполнены: агент работает, память сохраняется и читается, даты в истории корректны.

Перед выполнением прочитай `personal_assistant_MASTER.md`.

---

## Цель этапа

Реализовать умную упаковку контекста перед каждым запросом к LLM:

- Не подавать всё подряд — только релевантное
- Чем срочнее/важнее сущность — тем больше деталей
- Нерелевантные ветки отрезаются без вызова LLM (дёшево)
- Токены тратятся пропорционально срочности

После этого этапа: агент при пробуждении видит не "все 47 задач и 12 ритмов", а только то что важно прямо сейчас — с нужным уровнем детализации.

---

## Архитектура: два прохода

```
Запрос к агенту
    │
    ▼
Проход 1 — Pruning (детерминированный, без LLM, бесплатно)
    Каждый источник отвечает: "я релевантен прямо сейчас?"
    Источники с score ниже порога — отрезаются
    │
    ▼
Проход 2 — Enrichment (только выжившие)
    score > 0.9 → полная история + все детали
    score > 0.6 → краткая сводка
    score > 0.3 → одна строка
    │
    ▼
Собранный контекст → LLM
```

---

## Структура новых файлов

```
app/services/context/
    builder.py      # оркестратор: запускает pruning → enrichment → собирает строку
    pruner.py       # Проход 1: вычисляет RelevanceScore для каждого источника
    enricher.py     # Проход 2: обогащает выжившие ветки до нужной глубины
    relevance.py    # RelevanceScore dataclass + логика вычисления
    sources/
        tasks.py    # источник: задачи
        goals.py    # источник: цели
        rhythms.py  # источник: ритмы
        memories.py # источник: воспоминания
        base.py     # абстрактный ContextSource
```

---

## app/services/context/relevance.py

```python
from dataclasses import dataclass, field
from datetime import datetime, timedelta

@dataclass
class RelevanceScore:
    value: float = 0.0       # итоговый score 0.0 → 1.0
    reasons: list[str] = field(default_factory=list)  # для отладки

    def add(self, delta: float, reason: str):
        self.value = min(1.0, self.value + delta)
        self.reasons.append(f"{delta:+.1f} {reason}")

    def subtract(self, delta: float, reason: str):
        self.value = max(0.0, self.value - delta)
        self.reasons.append(f"{-delta:+.1f} {reason}")

    @property
    def depth(self) -> str:
        """Глубина обогащения исходя из score"""
        if self.value >= 0.8:
            return "full"      # полная история + все детали
        elif self.value >= 0.5:
            return "summary"   # краткая сводка
        elif self.value >= 0.2:
            return "brief"     # одна строка
        else:
            return "none"      # отрезано


# Пороги
PRUNE_THRESHOLD = 0.2   # ниже — ветка отрезается
```

---

## app/services/context/sources/base.py

```python
from abc import ABC, abstractmethod
from app.services.context.relevance import RelevanceScore

class ContextSource(ABC):
    """Абстрактный источник контекста"""

    @abstractmethod
    async def compute_relevance(self, context: "BuildContext") -> RelevanceScore:
        """
        Проход 1: вычислить насколько этот источник релевантен прямо сейчас.
        Только логика и данные — без LLM.
        """
        ...

    @abstractmethod
    async def fetch(self, depth: str, context: "BuildContext") -> str:
        """
        Проход 2: вернуть контекст нужной глубины.
        depth: "full" | "summary" | "brief"
        Возвращает готовую строку для вставки в промпт.
        """
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        """Имя источника для логирования"""
        ...
```

---

## app/services/context/builder.py

```python
from dataclasses import dataclass
from datetime import datetime
from app.services.context.relevance import PRUNE_THRESHOLD
from app.services.context.sources.base import ContextSource

@dataclass
class BuildContext:
    """Входные данные для построения контекста"""
    user_message: str          # текущее сообщение пользователя
    current_time: datetime     # текущее время
    db: object                 # соединение с БД
    trigger: str = "dialog"    # "dialog" | "wakeup" | "reminder"

@dataclass
class BuiltContext:
    """Результат построения контекста"""
    text: str                              # готовая строка для LLM
    active_sources: list[str]              # какие источники выжили
    pruned_sources: list[str]              # какие отрезаны
    scores: dict[str, float]               # score каждого источника (для отладки)


class ContextBuilder:

    def __init__(self, sources: list[ContextSource]):
        self.sources = sources

    async def build(self, ctx: BuildContext) -> BuiltContext:
        """
        Главный метод. Запускает два прохода и собирает контекст.
        """
        active = []
        pruned = []
        scores = {}
        parts = []

        # Проход 1 — Pruning
        scored_sources = []
        for source in self.sources:
            try:
                score = await source.compute_relevance(ctx)
                scores[source.name] = round(score.value, 2)

                if score.value >= PRUNE_THRESHOLD:
                    scored_sources.append((source, score))
                    active.append(source.name)
                else:
                    pruned.append(source.name)
            except Exception:
                pruned.append(source.name)

        # Сортируем по score убывающий — важное первым
        scored_sources.sort(key=lambda x: x[1].value, reverse=True)

        # Проход 2 — Enrichment
        for source, score in scored_sources:
            try:
                text = await source.fetch(depth=score.depth, ctx=ctx)
                if text:
                    parts.append(text)
            except Exception:
                pass

        return BuiltContext(
            text="\n\n".join(parts),
            active_sources=active,
            pruned_sources=pruned,
            scores=scores,
        )
```

---

## app/services/context/sources/tasks.py

```python
from datetime import datetime, timedelta
from app.repositories import task_repo
from app.services.context.relevance import RelevanceScore
from .base import ContextSource, BuildContext

class TasksSource(ContextSource):

    name = "tasks"

    async def compute_relevance(self, ctx: BuildContext) -> RelevanceScore:
        score = RelevanceScore()
        now = ctx.current_time

        tasks = await task_repo.get_tasks(ctx.db, status="todo")
        if not tasks:
            return score

        # Есть просроченные?
        overdue = [t for t in tasks if t.due_at and t.due_at < now]
        if overdue:
            score.add(0.5, f"просрочено задач: {len(overdue)}")

        # Есть задачи на сегодня?
        today_end = now.replace(hour=23, minute=59)
        due_today = [t for t in tasks if t.due_at and now <= t.due_at <= today_end]
        if due_today:
            score.add(0.3, f"задач на сегодня: {len(due_today)}")

        # Упомянуто в сообщении?
        msg_lower = ctx.user_message.lower()
        if any(word in msg_lower for word in ["задач", "задачу", "сделать", "todo"]):
            score.add(0.3, "упомянуто в сообщении")

        # Есть хоть что-то активное?
        if tasks:
            score.add(0.1, f"активных задач: {len(tasks)}")

        return score

    async def fetch(self, depth: str, ctx: BuildContext) -> str:
        tasks = await task_repo.get_tasks(ctx.db, status="todo", limit=20)
        if not tasks:
            return ""

        if depth == "brief":
            return f"[Задачи] Активных: {len(tasks)}"

        if depth == "summary":
            lines = [f"[Задачи] Активных: {len(tasks)}"]
            for t in tasks[:5]:
                due = f" (до {t.due_at.strftime('%d.%m')})" if t.due_at else ""
                lines.append(f"  - {t.title}{due}")
            return "\n".join(lines)

        # full — с историей для задач у которых есть attempts
        lines = [f"[Задачи] Активных: {len(tasks)}"]
        for t in tasks[:10]:
            due = f" (до {t.due_at.strftime('%d.%m %H:%M')})" if t.due_at else ""
            status_marker = "🔴" if t.due_at and t.due_at < ctx.current_time else "•"
            lines.append(f"  {status_marker} [{t.id}] {t.title}{due}")

            # Для просроченных — показать историю попыток
            if t.due_at and t.due_at < ctx.current_time:
                history = await task_repo.get_task_history(ctx.db, t.id)
                attempts = [h for h in history if h["event_type"] == "attempt"]
                if attempts:
                    lines.append(f"    Попытки ({len(attempts)}):")
                    for a in attempts[-3:]:  # последние 3
                        lines.append(f"      - {a['comment']} ({a['created_at'][:10]})")

        return "\n".join(lines)
```

---

## app/services/context/sources/goals.py

```python
from app.repositories import goal_repo
from app.services.context.relevance import RelevanceScore
from .base import ContextSource, BuildContext

class GoalsSource(ContextSource):

    name = "goals"

    async def compute_relevance(self, ctx: BuildContext) -> RelevanceScore:
        score = RelevanceScore()

        goals = await goal_repo.get_goals(ctx.db, status="active")
        if not goals:
            return score

        now = ctx.current_time
        msg_lower = ctx.user_message.lower()

        for goal in goals:
            # Дедлайн скоро?
            if goal.deadline:
                days_left = (goal.deadline - now.date()).days
                if days_left <= 3:
                    score.add(0.5, f"дедлайн через {days_left}д: {goal.title}")
                elif days_left <= 7:
                    score.add(0.3, f"дедлайн через неделю: {goal.title}")

            # Упомянуто в сообщении?
            if goal.title.lower() in msg_lower or "цел" in msg_lower:
                score.add(0.3, "упомянуто в сообщении")

            # Есть метрика — показать прогресс
            if goal.target_metric and goal.current_metric is not None:
                score.add(0.15, "цель с метрикой")

        if goals:
            score.add(0.1, f"активных целей: {len(goals)}")

        return score

    async def fetch(self, depth: str, ctx: BuildContext) -> str:
        goals = await goal_repo.get_goals(ctx.db, status="active")
        if not goals:
            return ""

        if depth == "brief":
            return f"[Цели] Активных: {len(goals)}"

        lines = [f"[Цели] Активных: {len(goals)}"]
        for g in goals:
            deadline_str = f" → {g.deadline}" if g.deadline else ""
            if g.target_metric:
                pct = round(g.current_metric / g.target_metric * 100) if g.target_metric else 0
                metric_str = f" {g.current_metric}/{g.target_metric} {g.metric_unit or ''} ({pct}%)"
            else:
                metric_str = ""
            lines.append(f"  • [{g.id}] {g.title}{metric_str}{deadline_str}")

        return "\n".join(lines)
```

---

## app/services/context/sources/rhythms.py

```python
from datetime import datetime, timedelta
from app.repositories import rhythm_repo
from app.services.context.relevance import RelevanceScore
from .base import ContextSource, BuildContext

class RhythmsSource(ContextSource):

    name = "rhythms"

    async def compute_relevance(self, ctx: BuildContext) -> RelevanceScore:
        score = RelevanceScore()
        now = ctx.current_time

        rhythms = await rhythm_repo.get_rhythms(ctx.db, is_active=True)
        if not rhythms:
            return score

        for r in rhythms:
            # Hard ритм — время пришло?
            if r.rhythm_type == "hard" and r.next_due_at:
                minutes_until = (r.next_due_at - now).total_seconds() / 60
                if -60 <= minutes_until <= r.remind_before_min:
                    score.add(0.6, f"hard ритм скоро: {r.title}")

            # Soft ритм — срок подходит?
            if r.next_due_at and r.next_due_at <= now:
                score.add(0.4, f"просрочен: {r.title}")
            elif r.next_due_at and r.next_due_at <= now + timedelta(hours=24):
                score.add(0.2, f"сегодня: {r.title}")

            # Упомянуто в сообщении?
            if r.title.lower() in ctx.user_message.lower():
                score.add(0.3, "упомянуто в сообщении")

        return score

    async def fetch(self, depth: str, ctx: BuildContext) -> str:
        rhythms = await rhythm_repo.get_rhythms(ctx.db, is_active=True)
        if not rhythms:
            return ""

        now = ctx.current_time
        lines = [f"[Ритмы] Активных: {len(rhythms)}"]

        for r in rhythms:
            if r.last_done_at:
                days_ago = (now - r.last_done_at).days
                last_str = f"последний раз {days_ago}д назад"
            else:
                last_str = "ни разу"

            next_str = ""
            if r.next_due_at:
                if r.next_due_at < now:
                    next_str = " ⚠️ просрочен"
                else:
                    next_str = f" → {r.next_due_at.strftime('%d.%m %H:%M')}"

            lines.append(f"  • [{r.id}] {r.title} ({last_str}){next_str}")

        return "\n".join(lines)
```

---

## app/services/context/sources/memories.py

```python
from app.repositories import memory_repo
from app.services.context.relevance import RelevanceScore
from .base import ContextSource, BuildContext

class MemoriesSource(ContextSource):

    name = "memories"

    async def compute_relevance(self, ctx: BuildContext) -> RelevanceScore:
        score = RelevanceScore()

        # Воспоминания всегда релевантны на базовом уровне
        count = await memory_repo.count_memories(ctx.db)
        if count > 0:
            score.add(0.3, f"есть воспоминаний: {count}")

        return score

    async def fetch(self, depth: str, ctx: BuildContext) -> str:
        # Ищем релевантные текущему сообщению
        from app.services.memory_service import MemoryService
        keywords = MemoryService._extract_keywords_static(ctx.user_message)
        memories = await memory_repo.search_memories(ctx.db, keywords=keywords, limit=7)

        if not memories:
            return ""

        lines = ["[Память о пользователе]"]
        for m in memories:
            lines.append(f"  - {m.content}")

        return "\n".join(lines)
```

Добавить в `memory_repo.py`:
```python
async def count_memories(db) -> int:
    row = await db.execute_fetchone("SELECT COUNT(*) as cnt FROM memories")
    return row["cnt"] if row else 0
```

Добавить статический метод в `MemoryService`:
```python
@staticmethod
def _extract_keywords_static(text: str) -> list[str]:
    stop_words = {"что", "как", "это", "для", "мне", "моя", "моё", "меня",
                  "тебя", "буду", "хочу", "надо", "нужно", "можно", "когда"}
    words = text.lower().split()
    return [w for w in words if len(w) > 4 and w not in stop_words]
```

---

## Обновить app/services/agent/agent.py

Заменить ручную сборку контекста на `ContextBuilder`:

```python
from datetime import datetime
from app.services.context.builder import ContextBuilder, BuildContext
from app.services.context.sources.tasks import TasksSource
from app.services.context.sources.goals import GoalsSource
from app.services.context.sources.rhythms import RhythmsSource
from app.services.context.sources.memories import MemoriesSource

class Agent:

    def __init__(self, llm: LLMProvider):
        self.llm = llm
        self.executor = ToolExecutor()
        self.memory_service = MemoryService(llm=llm)
        self.context_builder = ContextBuilder(sources=[
            RhythmsSource(),   # ритмы первыми — часто самые срочные
            TasksSource(),
            GoalsSource(),
            MemoriesSource(),
        ])

    async def handle_message(self, user_text: str, db) -> str:
        await message_repo.save_message(db, role="user", content=user_text)
        history = await message_repo.get_messages_for_context(db, limit=20)

        # Построить контекст через дерево
        built = await self.context_builder.build(BuildContext(
            user_message=user_text,
            current_time=datetime.now(),
            db=db,
            trigger="dialog",
        ))

        system = self._build_system(built.text)

        llm_messages = self._format_history_for_llm(history)
        response = await self.llm.chat(messages=llm_messages, system=system)

        tool_call = await self.executor.parse_tool_call(response.content)
        if tool_call:
            result = await self.executor.execute(tool_call, db)
            await message_repo.save_message(db, role="assistant", content=result)
            await self._extract_memories_background(history, db)
            return result

        await message_repo.save_message(db, role="assistant", content=response.content)
        await self._extract_memories_background(history, db)
        return response.content

    def _build_system(self, context_text: str) -> str:
        from app.services.agent.prompts import SYSTEM_PROMPT
        from datetime import datetime
        now = datetime.now()
        date_block = f"\n## Текущее время\nСейчас: {now.strftime('%-d %B %Y, %H:%M')}\n"
        context_block = f"\n## Текущий контекст\n{context_text}\n" if context_text else ""
        return SYSTEM_PROMPT + date_block + context_block
```

---

## Добавить GET /api/context — для отладки

```python
# app/api/system.py
@router.get("/api/context/debug")
async def debug_context(message: str = "привет", db=Depends(get_db), llm=Depends(get_llm)):
    """Показывает как выглядит контекст для LLM на данный момент"""
    from app.services.context.builder import ContextBuilder, BuildContext
    from app.services.context.sources.tasks import TasksSource
    from app.services.context.sources.goals import GoalsSource
    from app.services.context.sources.rhythms import RhythmsSource
    from app.services.context.sources.memories import MemoriesSource
    from datetime import datetime

    builder = ContextBuilder(sources=[
        RhythmsSource(), TasksSource(), GoalsSource(), MemoriesSource()
    ])
    built = await builder.build(BuildContext(
        user_message=message,
        current_time=datetime.now(),
        db=db,
    ))

    return {
        "context_text": built.text,
        "active_sources": built.active_sources,
        "pruned_sources": built.pruned_sources,
        "scores": built.scores,
    }
```

---

## Тесты

### tests/test_context.py

```python
import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock
from app.services.context.builder import ContextBuilder, BuildContext
from app.services.context.sources.tasks import TasksSource
from app.services.context.relevance import PRUNE_THRESHOLD

@pytest.mark.asyncio
async def test_overdue_task_gets_high_score(mock_db):
    """Просроченная задача получает высокий score"""
    source = TasksSource()
    # Создать задачу с due_at в прошлом
    ...
    score = await source.compute_relevance(BuildContext(
        user_message="что делать?",
        current_time=datetime.now(),
        db=mock_db,
    ))
    assert score.value >= 0.5

@pytest.mark.asyncio
async def test_no_tasks_pruned(mock_db):
    """Если задач нет — источник отрезается"""
    source = TasksSource()
    score = await source.compute_relevance(BuildContext(
        user_message="привет",
        current_time=datetime.now(),
        db=mock_db,
    ))
    assert score.value < PRUNE_THRESHOLD

@pytest.mark.asyncio
async def test_builder_returns_only_relevant(mock_db):
    """Builder отрезает нерелевантные источники"""
    builder = ContextBuilder(sources=[TasksSource(), GoalsSource()])
    built = await builder.build(BuildContext(
        user_message="привет",
        current_time=datetime.now(),
        db=mock_db,
    ))
    # Пустая БД — всё должно быть отрезано
    assert len(built.active_sources) == 0 or built.text == ""
```

---

## Проверка после выполнения

```bash
# 1. Посмотреть как выглядит контекст прямо сейчас
curl "http://localhost:8000/api/context/debug?message=что+мне+сделать+сегодня"
# → scores покажут что релевантно, что отрезано

# 2. Спросить агента
curl -X POST http://localhost:8000/api/chat \
  -d '{"message": "что мне сделать сегодня?"}'
# → агент должен упомянуть ритмы и задачи исходя из контекста

# 3. Проверить что нерелевантное не попадает
curl "http://localhost:8000/api/context/debug?message=привет"
# → большинство источников в pruned_sources

# 4. Тесты
pytest tests/test_context.py -v
```

---

## Что НЕ делать в этом этапе

- Не реализовывать Celery воркер — это Этап 6
- Не реализовывать интеграции с порталами — это Этап 7
- Не менять UI — только бэкенд
- Не добавлять векторный поиск — простого LIKE достаточно
