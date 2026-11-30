"""
Conversational memory logic: deciding whether a question is a follow-up
to the recent conversation and, only when it looks like one, rewriting it
into a standalone query for retrieval.

This module never touches MongoDB. It receives prior turns as plain data
(already fetched by ChatService from ChatRepository) and returns a
decision plus, when relevant, a rewritten query. Persisting the actual
conversation is entirely ChatService/ChatRepository's job.
"""

from __future__ import annotations

import re

from rag import gemini
from schemas.ragschemas import ChatMessage, MessageRole

# Heuristic follow-up signals: pronouns and referential phrases that
# usually can't be resolved without earlier context, plus very short
# questions (which are rarely self-contained).
_FOLLOW_UP_PATTERNS = re.compile(
    r"\b("
    r"it|this|that|these|those|"
    r"he|she|they|him|her|them|"
    r"the (above|previous|latter|former)|"
    r"also|again|further|furthermore|"
    r"what about|how about|and (what|how|why|when)"
    r")\b",
    re.IGNORECASE,
)


def is_follow_up(question: str, history: list[ChatMessage]) -> bool:
    """
    Heuristically decide whether `question` depends on prior conversation
    turns. Deliberately conservative (a plain regex/heuristic, not an LLM
    call) since this check runs on every message and gates a more
    expensive Gemini rewrite call.
    """

    if not history:
        return False

    stripped = question.strip()

    if not stripped:
        return False

    if _FOLLOW_UP_PATTERNS.search(stripped):
        return True

    # Very short questions ("why?", "and then?") are almost always
    # follow-ups once there's already a conversation going.
    word_count = len(stripped.split())
    if word_count <= 4:
        return True

    return False


def format_history_for_prompt(history: list[ChatMessage], max_turns: int) -> str:
    """
    Render the most recent `max_turns` messages as plain text for use in
    a Gemini prompt (either the rewrite call or the final answer call).
    """

    recent = history[-max_turns:] if max_turns > 0 else history

    lines = []
    for message in recent:
        speaker = "User" if message.role == MessageRole.USER else "Assistant"
        lines.append(f"{speaker}: {message.content}")

    return "\n".join(lines)


async def resolve_query(
    question: str,
    history: list[ChatMessage],
    max_history_turns: int,
) -> str:
    """
    Return the query that should actually be sent to retrieval:
    the original question unless it looks like a follow-up, in which
    case a rewritten, standalone version of it (via one Gemini call).

    This is the cost-conscious behavior: rewriting only fires when the
    heuristic in `is_follow_up` trips, not on every message.
    """

    if not is_follow_up(question, history):
        return question

    context = format_history_for_prompt(history, max_history_turns)

    if not context:
        return question

    return await gemini.rewrite_query(
        conversation_context=context,
        follow_up_question=question,
    )
