"""
MANNERS: instant replies to "thank you", "good job", "hello" and "good night".

These used to go to the AI model. On a laptop CPU it re-reads its instructions, the tool
descriptions and the recent conversation before it answers, so a simple "thank you"
could take as long as a real question. Recognising it here takes no time at all.

Only a message that is nothing BUT a courtesy matches. "Thanks, what time is it?" and
"thanks, but that's wrong" still need a real answer, so they carry on as usual.
"""
from __future__ import annotations

import random
import re

OPEN = r"(?:(?:oh|ok|okay|alright|great|perfect|lovely|wonderful|excellent|that's (?:great|perfect|all)|hey) )*(?:jarvis )?"
END = r"(?: (?:jarvis|sir|again|then))*"

THANKS = (r"(?:many thanks|thanks|thank you|cheers|much appreciated|i appreciate (?:it|that|your help))"
          r"(?: (?:so much|very much|a lot|a million|a bunch))?"
          r"(?: for (?:that|this|everything|(?:all )?(?:your|the) help|helping(?: me)?))?")
PRAISE = r"(?:good job|great job|nice job|good work|great work|nice work|well done|nicely done)"

# What counts as each courtesy, and the replies to choose from
COURTESIES = [
    (re.compile(OPEN + rf"(?:{PRAISE}{END} )?{THANKS}(?: {PRAISE})?{END}"),
     ("You're very welcome.", "My pleasure.", "Not at all. Happy to help.")),
    (re.compile(OPEN + PRAISE + END), ("Thank you. I do try.", "Most kind of you.")),
    (re.compile(OPEN + r"(?:hello|hi|hey|good (?:morning|afternoon|evening))(?: there)?" + END),
     ("Hello. What can I do for you?", "Hello. How can I help?")),
    (re.compile(OPEN + r"good ?night" + END), ("Good night. Sleep well.",)),
]


def courtesy(text: str) -> str | None:
    """'Thank you, Jarvis!' -> 'You're very welcome.' None if there's more to it than politeness."""
    said = re.sub(r"[^a-z0-9' ]", " ", text.lower().replace("\u2019", "'"))
    said = re.sub(r"\s+", " ", said).strip()
    for pattern, replies in COURTESIES:
        if pattern.fullmatch(said):
            return random.choice(replies)
    return None
