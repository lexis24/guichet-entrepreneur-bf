"""Factory du modèle conversationnel.

Un seul point de création du client ``ChatAnthropic`` afin que les modes
Assistant et Coach partagent EXACTEMENT la même configuration technique
(modèle, ``max_tokens``, ``reasoning``). Seul le prompt système les distingue.
"""

from __future__ import annotations

from chatlas import ChatAnthropic

import config
from prompts import ASSISTANT_SYSTEM_PROMPT, COACH_SYSTEM_PROMPT


def create_chat_model(system_prompt: str = ASSISTANT_SYSTEM_PROMPT) -> ChatAnthropic:
    """Crée le client de chat avec la configuration commune du projet."""
    return ChatAnthropic(
        model=config.CHAT_MODEL,
        system_prompt=system_prompt,
        api_key=config.ANTHROPIC_API_KEY,
        max_tokens=config.CHAT_MAX_TOKENS,
        reasoning=config.CHAT_REASONING,
    )


def system_prompt_for_mode(mode: str) -> str:
    """Retourne le prompt système correspondant au mode demandé."""
    if config.normaliser_mode(mode) == config.MODE_COACH:
        return COACH_SYSTEM_PROMPT
    return ASSISTANT_SYSTEM_PROMPT


def apply_mode(chat_model: ChatAnthropic, mode: str) -> str:
    """Applique le prompt système du mode à un client existant.

    Le remplacement du ``system_prompt`` par chatlas ne touche pas aux tours
    de conversation déjà enregistrés : l'historique envoyé au modèle est donc
    intégralement conservé lors d'un basculement de mode.

    Returns:
        Le mode normalisé effectivement appliqué.
    """
    mode = config.normaliser_mode(mode)
    prompt = system_prompt_for_mode(mode)
    if chat_model.system_prompt != prompt:
        chat_model.system_prompt = prompt
    return mode
