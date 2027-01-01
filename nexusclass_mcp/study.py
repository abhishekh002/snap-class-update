"""Local study aids. All facts come from the caller's text."""

import re
from collections import Counter
from dataclasses import dataclass
from math import ceil
from random import Random


_WORD = re.compile(r"[^\W\d_][\w'-]*", re.UNICODE)
_STOP = set("""
    the and for that this are with from into what have your which when will these
    those between their there they been being also where some than can how its you
    each used use has was were not but such other through about like known called
    means refers describes only first second third more less main most many
""".split())
_DEFINITION = re.compile(
    r"^(.{1,64}?)(\s+(?:is|are|means|refers to|describes)\s+|:\s+|\s+[–—-]\s+)(.+)$",
    re.IGNORECASE,
)
_QUESTION_HEADING = re.compile(r"^(?:what|who|where|when|how|which|why)\s+(?:is|are)\b", re.I)


@dataclass(frozen=True)
class Fact:
    line: int
    text: str
    term: str
    words: tuple[str, ...]


def _facts(text: str) -> list[Fact]:
    facts = []
    seen = set()
    for number, line in enumerate(text.splitlines(), 1):
        line = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", line.strip()).replace("**", "")
        if not line or line.startswith("#"):
            continue
        for part in re.split(r"(?<=[.!?।])\s+|(?<=[。！？])", line):
            sentence = " ".join(part.split())
            # A question heading is not a definition of "what" or "how".
            if not sentence or _QUESTION_HEADING.match(sentence) or sentence.casefold() in seen:
                continue
            seen.add(sentence.casefold())
            match = _DEFINITION.match(sentence)
            term = match[1].strip() if match and len(match[1].split()) <= 6 else ""
            if term.casefold() in {"it", "this", "that", "there", "they", "these", "those"}:
                term = ""
            words = tuple(w for w in _WORD.findall(sentence)
                          if len(w) > 2 and w.casefold() not in _STOP)
            facts.append(Fact(number, sentence, term, words))
    if not facts:
        raise ValueError("Paste the study material, including the text under any headings.")
    return facts


def _frequency(facts):
    return Counter(word.casefold() for fact in facts for word in fact.words)


def notes(text: str, max_points: int) -> dict:
    facts = _facts(text)
    frequency = _frequency(facts)

    def score(fact):
        terms = {word.casefold() for word in fact.words}
        relevance = sum(min(6, frequency[word]) for word in terms) / max(1, len(terms))
        return relevance + bool(fact.term)

    ranked = sorted(range(len(facts)), key=lambda i: score(facts[i]), reverse=True)
    chosen = [facts[i] for i in sorted(ranked[:max_points])]
    terms = [fact.term for fact in chosen if fact.term]
    return {
        "key_points": [{"text": f.text, "source_line": f.line} for f in chosen],
        "key_terms": list(dict.fromkeys(terms))[:10] or [w for w, _ in frequency.most_common(6)],
    }


def quiz(text: str, count: int, seed: int) -> dict:
    facts = _facts(text)
    frequency = _frequency(facts)
    rng = Random(seed)
    # Keep one definition per term. Never invent a distractor or pad a short quiz.
    definitions = {}
    for fact in facts:
        if fact.term and fact.term.casefold() not in fact.text[len(fact.term):].casefold():
            definitions.setdefault(fact.term.casefold(), fact)
    ordered = list(definitions.values())
    rng.shuffle(ordered)
    other = [fact for fact in facts if not fact.term or fact.term.casefold() not in definitions]
    rng.shuffle(other)
    questions, answers, used = [], [], set()
    for fact in ordered + other:
        if len(questions) == count:
            break
        term = fact.term if fact.term.casefold() in definitions else ""
        if not term:
            candidates = [w for w in fact.words if w.casefold() not in used]
            if not candidates or len(fact.text.split()) < 3:
                continue
            term = max(candidates, key=lambda w: (frequency[w.casefold()], len(w)))
        if term.casefold() in used:
            continue
        used.add(term.casefold())
        masked = re.sub(r"(?<!\w)" + re.escape(term) + r"(?!\w)", "____", fact.text, flags=re.I)
        if masked == fact.text:
            continue
        # Wording makes the expected answer the exact phrase in the source.
        if masked.startswith("____: "):
            masked = "Which term matches this definition? " + masked.removeprefix("____: ")
        options = []
        if term == fact.term and len(definitions) >= 4:
            pool = [f.term for f in ordered if f.term != term and f.term.casefold() not in masked.casefold()]
            if len(pool) >= 3:
                options = [term, *rng.sample(pool, 3)]
                rng.shuffle(options)
        number = len(questions) + 1
        questions.append({"number": number, "question": masked, "options": options})
        answers.append({"number": number, "answer": term, "source_line": fact.line})
    if not questions:
        raise ValueError("Include a definition like 'Gravity is a force' or a few complete sentences.")
    return {"questions": questions, "answer_key": answers}


def plan(topics: list[str], days: int, minutes_per_day: int) -> dict:
    cleaned = {}
    for topic in topics:
        name = " ".join(topic.split())
        if not name:
            raise ValueError("Give each topic a name.")
        cleaned.setdefault(name.casefold(), name)
    topics = list(cleaned.values())
    # Spread first encounters over the early days, keeping time for later practice.
    capacity = minutes_per_day // 10
    if len(topics) > days * capacity:
        raise ValueError("Allow at least 10 minutes per new topic. Add days or increase daily minutes.")
    learning_days = min(len(topics), max(ceil(days * 2 / 3), ceil(len(topics) / capacity)))
    schedule = []
    for index in range(days):
        if index < learning_days:
            start = index * len(topics) // learning_days
            end = (index + 1) * len(topics) // learning_days
            focus = topics[start:end]
            task = "Study and work through an example"
        else:
            focus = schedule[(index - learning_days) % learning_days]["topics"]
            task = "Solve practice questions without notes"
        review = []
        for gap in (1, 3, 7):
            if index >= gap:
                review.extend(t for t in schedule[index - gap]["topics"] if t not in review and t not in focus)
        checkpoint = max(2, minutes_per_day // 5)
        warmup = minutes_per_day // 5 if review else 0
        blocks = []
        if warmup:
            blocks.append({"minutes": warmup, "task": "Recall from memory", "topics": review[:3]})
        blocks.append({"minutes": minutes_per_day - warmup - checkpoint, "task": task, "topics": focus})
        blocks.append({"minutes": checkpoint, "task": "Check answers and record one correction", "topics": focus})
        schedule.append({"day": index + 1, "topics": focus, "blocks": blocks})
    return {"total_minutes": days * minutes_per_day, "schedule": schedule}
