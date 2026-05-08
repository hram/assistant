from __future__ import annotations

from dataclasses import dataclass, field


PRUNE_THRESHOLD = 0.2


@dataclass
class RelevanceScore:
    value: float = 0.0
    reasons: list[str] = field(default_factory=list)

    def add(self, delta: float, reason: str) -> None:
        self.value = min(1.0, self.value + delta)
        self.reasons.append(f"+{delta:.1f} {reason}")

    def subtract(self, delta: float, reason: str) -> None:
        self.value = max(0.0, self.value - delta)
        self.reasons.append(f"-{delta:.1f} {reason}")

    @property
    def depth(self) -> str:
        if self.value >= 0.8:
            return "full"
        if self.value >= 0.5:
            return "summary"
        if self.value >= 0.2:
            return "brief"
        return "none"
