from __future__ import annotations

import pytest

from app.config import settings
from app.services.llm.base import LLMMessage
from app.services.llm.codex_cli_provider import CodexCLIProvider
from app.services.llm.factory import get_llm_provider


def test_factory_creates_codex_provider(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "codex-cli")
    monkeypatch.setattr(settings, "CODEX_CLI_PATH", "/usr/bin/codex")
    monkeypatch.setattr(settings, "CODEX_MODEL", "gpt-test")
    monkeypatch.setattr(settings, "CODEX_SANDBOX", "read-only")
    monkeypatch.setattr(settings, "CODEX_TIMEOUT_SECONDS", 90)

    provider = get_llm_provider()

    assert provider.get_model_name() == "codex-cli:gpt-test"


@pytest.mark.asyncio
async def test_codex_provider_reads_output_last_message(monkeypatch, tmp_path):
    provider = CodexCLIProvider(cli_path="/usr/bin/codex", sandbox="read-only")

    async def fake_create_subprocess_exec(*cmd, **kwargs):
        assert cmd[1:6] == ("-a", "never", "-s", "read-only", "exec")
        assert "--ignore-user-config" in cmd
        assert "--ignore-rules" in cmd
        assert "--ephemeral" in cmd
        output_path = cmd[cmd.index("-o") + 1]

        class FakeProcess:
            returncode = 0

            async def communicate(self, stdin):
                assert "[ВОПРОС]".encode("utf-8") in stdin
                with open(output_path, "w", encoding="utf-8") as file:
                    file.write("Ответ Codex")
                return b"", b""

        return FakeProcess()

    monkeypatch.setattr("asyncio.create_subprocess_exec", fake_create_subprocess_exec)

    response = await provider.chat(messages=[LLMMessage(role="user", content="привет")])

    assert response.content == "Ответ Codex"
    assert response.model == "codex-cli"
