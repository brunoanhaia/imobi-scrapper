"""Replay of the append-only triage event log."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

DECISION_STATES = {"yes", "no", "maybe", "seen"}
UNDO_DECISIONS = {"undo", "bulk_undo"}


def replay_stack(events: Iterable[Any]) -> list[tuple[str | None, Any]]:
    """Reconstruct the decision stack; each undo pops the previous decision."""
    stack: list[tuple[str | None, Any]] = []
    for event in events:
        if event.decision in DECISION_STATES:
            if event.decision == "seen":
                choice = stack[-1][0] if stack else None
            else:
                choice = event.decision
            stack.append((choice, event.created_at))
        elif event.decision in UNDO_DECISIONS and stack:
            stack.pop()
    return stack


def baseline_decision(events: Iterable[Any]) -> str | None:
    """Decision that reproduces the state after ``events`` when kept as a checkpoint."""
    stack = replay_stack(events)
    if not stack:
        return None
    return stack[-1][0] or "seen"
