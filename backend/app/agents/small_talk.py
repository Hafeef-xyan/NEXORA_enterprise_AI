"""Small talk: hello, thanks, "who are you?", "what can you do?".

Answered here, before the Supervisor's model, from the fixed replies
below. No model runs, no agent runs and no business data is read; only
the caller's permissions are used, to list what they may ask about.

A message counts as small talk only when every word of it is one of the
known phrases. "Hi, what was the revenue in January 2017?" has words
that are not, so it goes to the Supervisor like any other question.
"""

import re
import unicodedata
from collections.abc import Collection
from typing import Literal

from app.auth.rbac import domain_permission

SMALL_TALK_STRATEGY = "small_talk"

Intent = Literal["capabilities", "identity", "wellbeing", "joke", "thanks", "goodbye", "greeting"]

# Longer messages are never small talk.
MAX_WORDS = 14

# The most useful one is answered when a message has several
# ("Hi! What can you do?"), so the order matters.
_PHRASES: dict[Intent, tuple[str, ...]] = {
    "capabilities": (
        "help",
        "help me",
        "can you help me",
        "what can you do",
        "what can you do for me",
        "what do you do",
        "what can i ask",
        "what can i ask you",
        "what should i ask",
        "what can you help with",
        "what can you help me with",
        "how can you help",
        "how can you help me",
        "how does this work",
    ),
    "identity": (
        "who are you",
        "what are you",
        "who is dottie",
        "whos dottie",
        "what is your name",
        "whats your name",
        "are you a bot",
        "are you a robot",
        "are you an ai",
        "are you ai",
        "are you human",
        "are you a human",
        "are you a person",
        "are you real",
        "introduce yourself",
        "tell me about yourself",
    ),
    "wellbeing": (
        "how are you",
        "how are you doing",
        "how is it going",
        "hows it going",
        "how do you do",
        "whats up",
        "how is your day",
        "hows your day",
    ),
    "joke": ("tell me a joke", "tell a joke", "make me laugh", "say something funny"),
    "thanks": (
        "thanks",
        "thank you",
        "thank u",
        "thx",
        "ty",
        "many thanks",
        "thanks a lot",
        "thanks for the help",
        "thanks for your help",
        "thank you for your help",
        "good job",
        "great job",
        "nice work",
        "good work",
        "great work",
        "well done",
        "that helps",
        "that was helpful",
        "you are great",
        "youre great",
        "you are awesome",
        "youre awesome",
    ),
    "goodbye": (
        "bye",
        "bye bye",
        "goodbye",
        "good bye",
        "good night",
        "goodnight",
        "see you",
        "see you later",
        "see you tomorrow",
        "see ya",
        "take care",
        "have a good day",
        "have a nice day",
        "have a great day",
    ),
    "greeting": (
        "hi",
        "hello",
        "hey",
        "hiya",
        "yo",
        "namaste",
        "namaskaram",
        "greetings",
        "good morning",
        "morning",
        "good afternoon",
        "good evening",
        "nice to meet you",
    ),
}

# Allowed around small talk, but not small talk alone: "ok" may answer
# something NEXORA said, so on its own it goes to the Supervisor.
_FILLER = (
    "dottie",
    "nexora",
    "there",
    "team",
    "everyone",
    "again",
    "today",
    "so much",
    "very much",
    "please",
    "ok",
    "okay",
    "great",
    "perfect",
    "cool",
    "nice",
    "awesome",
    "and",
)

_INTENTS: dict[tuple[str, ...], Intent | None] = {
    **{tuple(phrase.split()): None for phrase in _FILLER},
    **{tuple(phrase.split()): intent for intent, phrases in _PHRASES.items() for phrase in phrases},
}
_LONGEST_PHRASE = max(len(phrase) for phrase in _INTENTS)


# The replies, reviewed here. They promise nothing about the data and
# never pretend to be a person.
_REPLIES: dict[Intent, tuple[str, ...]] = {
    "identity": (
        "I'm NEXORA, your company's AI assistant. I'm software, not a person: I send each "
        "question to the agents that keep those records, and show which ones answered. "
        "The ink drop you may see beside me is Dottie. She keeps the books tidy.",
    ),
    "wellbeing": (
        "All in order, thank you. Software doesn't have good or bad days, but the books are "
        "open. What would you like to look up?",
        "Ink's wet, pages are straight. What shall we look up?",
    ),
    "joke": (
        "Why did the ledger stay so calm? It knew everything would balance out in the end.",
        "I told the stockroom a joke, but it had already heard it. It was in the inventory.",
        "Why don't invoices ever get lost? They always know where they're due.",
    ),
    "thanks": (
        "You're welcome. I'll keep the page open if you need anything else.",
        "Happy to help. Ask away whenever the next question comes up.",
        "Any time. Tidy questions make tidy books.",
    ),
    "goodbye": (
        "Goodbye. I'll keep everything in order until you're back.",
        "See you next time. Your questions stay in the conversation list.",
    ),
    "greeting": (
        "Hello! The books are open. What would you like to look up?",
        "Hello! Ask me about the business in plain words, and I'll find who keeps those records.",
        "Good to see you. Which page shall we start on?",
    ),
}

# What each agent can be asked, with an example, in the order shown.
_CAPABILITIES: dict[str, str] = {
    "sales": 'Sales: revenue, orders and top products. Try "Show me the top 5 selling '
    'products in March 2017."',
    "finance": 'Finance: invoices, bills and payments. Try "What is the total outstanding '
    'invoice amount for February 2017?"',
    "operations": 'Operations: purchase orders, vendors and production. Try "Which vendors '
    'did we buy the most from in 2017?"',
    "inventory": 'Inventory: stock levels and movements. Try "How much stock is in the '
    'Kochi warehouse?"',
    "hr": 'HR: headcount, payroll and attendance. Try "How many employees work in the Kochi '
    'branch?"',
    "knowledge": 'Documents: company policies and procedures. Try "How many days of annual '
    'leave do employees get?"',
}

NOTHING_ALLOWED = (
    "I answer questions about company data and documents, but your role can't ask about any "
    "of them yet. An administrator can give your account access."
)


def _words(message: str) -> list[str]:
    """Lower-case words, without punctuation, emoji or stretched letters."""

    text = unicodedata.normalize("NFKC", message).lower()
    text = re.sub("['\u2019`]", "", text)
    # "hiii" and "heyyy"
    text = re.sub(r"([a-z])\1{2,}", r"\1", text)
    return re.findall(r"\w+", text)


def small_talk_intent(message: str) -> Intent | None:
    """What kind of small talk the whole message is, or None."""

    words = _words(message)
    if not words or len(words) > MAX_WORDS:
        return None

    found: set[Intent] = set()
    at = 0
    while at < len(words):
        for length in range(min(_LONGEST_PHRASE, len(words) - at), 0, -1):
            phrase = tuple(words[at : at + length])
            if phrase in _INTENTS:
                intent = _INTENTS[phrase]
                if intent:
                    found.add(intent)
                at += length
                break
        else:
            return None

    return next((intent for intent in _PHRASES if intent in found), None)


def _capabilities(permissions: Collection[str]) -> str:
    allowed = [
        text
        for domain, text in _CAPABILITIES.items()
        if domain_permission(domain) in set(permissions)
    ]
    if not allowed:
        return NOTHING_ALLOWED
    return (
        "Ask me in plain words, and I'll send your question to the agents that keep those "
        "records. You can ask about:\n\n"
        + "\n".join(f"- {text}" for text in allowed)
        + "\n\nFor figures over time, name a period, such as a month or a year."
    )


def small_talk_reply(message: str, permissions: Collection[str], turn: int = 0) -> str | None:
    """The reply to a small-talk message, or None for any other message.

    turn varies the wording, so saying thanks twice doesn't read twice.
    """

    intent = small_talk_intent(message)
    if intent is None:
        return None
    if intent == "capabilities":
        return _capabilities(permissions)
    replies = _REPLIES[intent]
    return replies[turn % len(replies)]
