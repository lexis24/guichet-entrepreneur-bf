"""Prompts système de l'application, un module par mode conversationnel."""

from .assistant import ASSISTANT_SYSTEM_PROMPT, SYSTEM
from .coach import (
    ASSISTANT_TRANSITION_INSTRUCTION,
    COACH_SYSTEM_PROMPT,
    COACH_TRANSITION_INSTRUCTION,
)

__all__ = [
    "ASSISTANT_SYSTEM_PROMPT",
    "SYSTEM",
    "COACH_SYSTEM_PROMPT",
    "COACH_TRANSITION_INSTRUCTION",
    "ASSISTANT_TRANSITION_INSTRUCTION",
]
