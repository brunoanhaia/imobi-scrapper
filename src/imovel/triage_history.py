"""Replay of the append-only triage event log."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

DECISION_STATES = {"yes", "no", "maybe", "seen"}
POP_DECISIONS = {"undo_stack"}
RESET_DECISIONS = {"undo", "bulk_undo"}


def replay_stack(events: Iterable[Any]) -> list[tuple[str | None, Any]]:
    """Reconstruct the decision stack; stack-undo pops, legacy undo resets."""
    stack: list[tuple[str | None, Any]] = []
    for event in events:
        if event.decision in DECISION_STATES:
            if event.decision == "seen":
                choice = stack[-1][0] if stack else None
            else:
                choice = event.decision
            stack.append((choice, event.created_at))
        elif event.decision in RESET_DECISIONS:
            stack.clear()
        elif event.decision in POP_DECISIONS and stack:
            stack.pop()
    return stack


def baseline_checkpoint(events: Iterable[Any]) -> tuple[str, Any] | None:
    """Decision and timestamp that reproduce the state after ``events``."""
    stack = replay_stack(events)
    if not stack:
        return None
    choice, created_at = stack[-1]
    return choice or "seen", created_at
