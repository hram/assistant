from __future__ import annotations

from app.integrations.base import PullIntegration, PushIntegration


def get_pull_integrations() -> list[PullIntegration]:
    from app.integrations.running_portal import RunningPortalIntegration

    integrations: list[PullIntegration] = [
        RunningPortalIntegration(),
    ]
    return [integration for integration in integrations if integration.enabled]


def get_push_integration(name: str) -> PushIntegration | None:
    from app.integrations.home_assistant import HomeAssistantIntegration

    registry: dict[str, PushIntegration] = {
        "home_assistant": HomeAssistantIntegration(),
    }
    return registry.get(name)
