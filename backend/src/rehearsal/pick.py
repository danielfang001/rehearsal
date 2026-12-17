"""Choosing one of a list by meaning, with a small model, where code would otherwise match words.

Code can't tell that "a pint" is a beer or that "a coffee machine" is not a coffee; a model can. So wherever the
game has to turn words into one of a fixed set of options (a kind, a person, a place), it asks Haiku to choose,
shows it the options, and checks the answer at the door: an answer that isn't one of the options goes back with
the reason (CLAUDE.md, "Reject, don't patch"). After a few tries it gives up and the caller gets "" (nothing
chosen), never a guess of ours.

With no model (the mock backend, tests), nothing is chosen: callers treat that as "none of them".
"""

import logging

from pydantic import BaseModel

from rehearsal import llm

log_ = logging.getLogger("rehearsal")
NONE = "none"


class Picked(BaseModel):
    choice: str  # one of the options exactly, or "none"


SYSTEM = ("You choose one option from a list for a game. Read the question, the words, and the options, and answer "
          "with the option that means the same thing, copied exactly. Choose by meaning, not by shared words. "
          "Choose an option only when the words name that same thing, maybe by another name or a kind of it. Something "
          "made from it, holding it, or used with it is not it. "
          f'If none of them is the same thing, answer "{NONE}": that is fine and often right.')

llm.register(SYSTEM, Picked, model="haiku")  # the server starts it ahead of time
_cache: dict[tuple, str] = {}


def pick(question: str, words: str, options: dict[str, str], backend: str | None = None) -> str:
    """The option `words` mean, as one of `options` (name -> a short note on it, may be ""), or "" if none fits
    or there's no model. Answers are kept, so the same question costs one call."""
    if not words.strip() or not options:
        return ""
    key = (question, words.strip().lower(), tuple(sorted(options.items())))
    if key in _cache:
        return _cache[key]
    backend = backend or llm.choose_backend()
    if backend == "mock":
        return ""
    # the names alone, then what each is: a note written next to a name gets copied into the answer
    names = "\n".join(f"- {n}" for n in options)
    notes = "\n".join(f"{n}: {note}" for n, note in options.items() if note)
    prompt = (f"{question}\n\nWORDS: {words}\n\nOPTIONS (answer one of these names exactly):\n{names}"
              + (f"\n\nWHAT EACH IS:\n{notes}" if notes else ""))

    def check(a: Picked) -> list[str]:
        c = a.choice.strip()
        return [] if c == NONE or c in options else [f"{c!r} isn't one of the options. Copy one exactly, or {NONE!r}."]

    try:
        a, problems = llm.ask_checked(backend, SYSTEM, prompt, Picked, check, effort="low", tries=3, model="haiku")
    except Exception as e:  # noqa: BLE001 (no answer: nothing chosen, said in the log)
        log_.warning("pick failed for %r: %r", words, e)
        return ""
    if problems:
        log_.warning("pick gave up on %r: %s", words, "; ".join(problems))
        return ""
    out = "" if a.choice.strip() == NONE else a.choice.strip()
    _cache[key] = out
    return out
