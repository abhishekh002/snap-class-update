"""Handle short requests typed into Studio before extracting source sentences."""

import re


class TutorQuestion(ValueError):
    """The learner supplied a request, without material to summarize."""


def notes_request(text):
    """Return an offline guide, ask for a choice, or leave lesson text alone."""
    text = text.strip()
    if len(text) > 400:
        return None
    query = " ".join(text.casefold().split()).strip(" .?!").replace("’", "'")
    if not query:
        return None
    if re.fullmatch(
        r"(?:(?:please|can (?:you|u)|could (?:you|u)) )?"
        r"(?:what (?:is|are)|what's|whats|define|explain|tell me about|what is meant by) "
        r"(?:the )?python(?: 3)?(?: programming language| programming| language)?"
        r"(?: used for| in simple (?:words|terms)| with an example| please)?",
        query,
    ):
        return PYTHON_OVERVIEW
    if "\n" in text:
        return None
    # Restrict the built-in introduction to beginner requests. Specific questions
    # about e.g. Python decorators should go to the tutor, not a general course.
    words = set(re.findall(r"[\w+#]+", query))
    if "python" in words and words <= _BEGINNER_WORDS and (
        words & {"learn", "learning", "teach", "guide", "roadmap", "beginner", "beginners",
                 "basics", "start", "started", "study", "tutorial", "steps"}
        or query in ("python", "python 3", "python programming")
    ):
        return PYTHON_GUIDE
    # A single unsourced line is ambiguous regardless of language or spelling.
    # Let obvious source material through and check the extraction itself too.
    if re.search(r"[.!?]\s+\w", text) and not text.endswith("?"):
        return None
    if (not text.endswith("?") and not re.match(r"^(?:what|who|why|where|when|how|which)\b", query)
            and re.search(r"\s(?:is|are|means|refers to|describes)\s", query)):
        return None
    raise TutorQuestion("Paste lesson text for notes or ask the online tutor about this question.")


def echoes_prompt(text, result):
    """A single extracted point identical to the input adds no information."""
    points = result.get("key_points", [])
    if len(points) != 1:
        return False

    def normalize(value):
        return " ".join(re.findall(r"\w+", value.casefold()))

    return normalize(points[0]["text"]) == normalize(text)


_BEGINNER_WORDS = set("""
    python 3 programming language code coding learn learning teach study start get started
    guide roadmap path plan tutorial basics basic course beginner beginners beginner's
    step steps by help show explain give make write create generate for to the a an in with
    please can could would you u i me my do should how want need like from scratch zero as
""".split())


PYTHON_OVERVIEW = {
    "guide": "Python",
    "intro": "Python is a programming language. You write instructions in a text file, "
             "and a program called the Python interpreter runs them. People use Python "
             "to build websites, analyze data, automate tasks and train AI models.",
    "steps": [
        ("Try a calculation",
         "This program calculates the average of three quiz scores. The sum function adds "
         "the scores, len counts them, and print displays the result, 8.0.",
         "scores = [7, 8, 9]\nprint(sum(scores) / len(scores))"),
    ],
}


PYTHON_GUIDE = {
    "guide": "Python for beginners",
    "intro": "Build a quiz score tracker in six steps. Run each example in a Python 3 editor, "
             "then change one value and predict what will happen.",
    "steps": [
        ("Run your first program",
         "Open a Python 3 editor, enter this line and select Run. You should see Quiz started without the quotation marks.",
         'print("Quiz started")'),
        ("Store a score",
         "A variable gives a value a name. Change 8 to 9 and check that the percentage changes from 80 to 90.",
         "score = 8\ntotal = 10\nprint(score / total * 100)"),
        ("Read a score and make a decision",
         "The input function reads text. The int function converts it to a whole number. "
         "Run this twice, entering 6 and then 7. Which one prints Pass?",
         'score = int(input("Score out of 10? "))\nif score >= 7:\n    print("Pass")\nelse:\n    print("Try again")'),
        ("Process several scores",
         "A list stores several values. The loop visits each score and prints its percentage. "
         "Add a fourth score and run it again.",
         "scores = [8, 6, 10]\nfor score in scores:\n    print(score * 10)"),
        ("Write a reusable function",
         "The function returns the mean. Check that these three scores give 8.0, then try your own list.",
         "def average(scores):\n    return sum(scores) / len(scores)\n\nprint(average([8, 6, 10]))"),
        ("Build the tracker yourself",
         "Start with this loop and reuse your average function. Use max(scores) to find the highest score. "
         "Count the scores of 7 or more with a loop and an if statement. "
         "For 8, 6 and 10, you should get 8.0, 10 and 2. Then try rejecting values outside 0 to 10.",
         'scores = []\nfor turn in range(3):\n    score = int(input("Score out of 10? "))\n    scores.append(score)\nprint(scores)'),
    ],
}
