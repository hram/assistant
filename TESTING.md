# Testing

Run the full test suite with:

```bash
python -m pytest
```

Current baseline after SQLite test tuning:

```text
37 passed in 0.34s
```

If the suite grows past 2-3 seconds without a clear reason, run:

```bash
python -m pytest --durations=10 -q
```

## Rules for New Tests

- Use the shared fixtures from `tests/conftest.py`.
- Use `client` for API tests.
- Use `mock_db` for repository and service tests.
- Do not create ad hoc SQLite databases in tests unless the fixture cannot cover the case.
- Do not call `init_db()` manually in every test.
- If a test truly needs its own DB path, enable `settings.SQLITE_FAST_PRAGMAS = True` and clear `_initialized_db_paths` for that path before `init_db()`.
- Do not test `/api/events` with a plain `client.get()`: it is an infinite SSE stream. Test route registration, `push_event()`, or delivery behavior instead.
- Mock LLM providers with `AsyncMock`; tests must not call real Claude/OpenAI.

## Why This Matters

SQLite DDL is slow on this filesystem with durable defaults. Before tuning, every temporary test DB spent 3-5 seconds in migrations, and the full suite took:

```text
37 passed in 113.36s
```

The fix is intentionally test-scoped:

- `SQLITE_FAST_PRAGMAS=True` only in test fixtures.
- `journal_mode=MEMORY`, `synchronous=OFF`, and `temp_store=MEMORY` only for test DB connections.
- `init_db()` is cached per DB path so API requests do not rerun migrations.

Production keeps durable SQLite defaults unless explicitly configured otherwise.
