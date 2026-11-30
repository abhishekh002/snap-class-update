import asyncio
import json

from google.genai import types

from src.ai.digitizer import _generate_with_gemini_fallback, _get_client


async def _generate_live_test_questions_async(
    *, note_text: str, topics: list[str], question_count: int
) -> list[dict]:
    if not topics:
        raise ValueError("Enter at least one test topic.")
    if not 3 <= question_count <= 30:
        raise ValueError("Choose between 3 and 30 questions.")
    source = note_text.strip()[:12000]
    if not source:
        source = "No course note text was available. Use the requested topics as source context."
    prompt = f"""Create an accurate, student-ready multiple-choice test for a course.
Return exactly {question_count} questions as a JSON array, without markdown.
Cover the requested topics evenly. Use four distinct options per question, exactly one correct answer, and a concise explanation for the teacher.
Do not invent facts that conflict with the source. Questions should test understanding and application, not only memorization.
Each object must have this shape:
{{"question":"...","options":["...","...","...","..."],"answer_index":0,"explanation":"..."}}

Topics: {", ".join(topics)}

Course note:
{source}
"""
    response = await _generate_with_gemini_fallback(
        _get_client(),
        [prompt],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.35,
        ),
    )
    raw = (response.text or "").strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    try:
        generated = json.loads(raw)
    except json.JSONDecodeError as error:
        raise RuntimeError("AI returned an invalid test format. Try generating again.") from error
    if not isinstance(generated, list) or len(generated) != question_count:
        raise RuntimeError("AI did not generate the requested number of questions. Try again.")

    questions = []
    for item in generated:
        if not isinstance(item, dict):
            raise RuntimeError("AI returned an invalid question. Try generating again.")
        question = str(item.get("question", "")).strip()
        options = item.get("options")
        answer_index = item.get("answer_index")
        explanation = str(item.get("explanation", "")).strip()
        if (
            not question
            or not isinstance(options, list)
            or len(options) != 4
            or any(not str(option).strip() for option in options)
            or not isinstance(answer_index, int)
            or isinstance(answer_index, bool)
            or not 0 <= answer_index < 4
        ):
            raise RuntimeError("AI returned an incomplete question. Try generating again.")
        questions.append({
            "question": question,
            "options": [str(option).strip() for option in options],
            "answer_index": answer_index,
            "explanation": explanation,
        })
    return questions


def generate_live_test_questions(
    *, note_text: str, topics: list[str], question_count: int
) -> list[dict]:
    return asyncio.run(
        _generate_live_test_questions_async(
            note_text=note_text,
            topics=topics,
            question_count=question_count,
        )
    )
