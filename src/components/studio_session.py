"""AI Studio's in-memory view state. Never share conversations across profiles."""

from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from uuid import uuid4
from zoneinfo import ZoneInfo


def now():
    return datetime.now(ZoneInfo("Asia/Kolkata"))


def _source_id(source):
    """Identify reattached material without retaining file bytes in the history."""
    if not source:
        return None
    return sha256(source.get("image") or source.get("text", "").encode()).digest()


@dataclass
class Conversation:
    messages: list[dict] = field(default_factory=list)
    updated: datetime = field(default_factory=now)
    saved: bool = False
    mode: str = "Understand"
    mcp_tool: str = ""
    key: str = field(default_factory=lambda: uuid4().hex)

    @property
    def title(self):
        if not self.messages:
            return "New chat"
        return " ".join(self.messages[0]["content"].split())[:90]

    def question(self, text, source=None, *, task=None, mcp=None):
        self.messages.append({
            "role": "user", "content": text, "task": task or text, "mode": self.mode,
            "source": source.get("title") if source else None,
            "source_id": _source_id(source),
            "mcp": mcp,
        })
        self.updated = now()
        return len(self.messages) - 1

    def can_answer(self, index, material):
        question = self.messages[index]
        return not question["source"] or bool(
            material and not material.get("error") and material["title"] == question["source"]
            and _source_id(material) == question["source_id"]
        )

    def ai_history(self, index):
        """Local study material and results stay out of online tutor prompts."""
        return [item for item in self.messages[:index] if not item.get("mcp")]

    def answer(self, index, content, card, *, answer_key=None, study_result=None):
        """Replace only the requested reply, keeping later turns and saved notes."""
        self.updated = now()
        question = self.messages[index]
        response = {
            "role": "assistant", "content": content, "card": card, "mode": question["mode"],
            "source": question["source"], "stamp": self.updated.strftime("%I:%M %p"),
            "key": uuid4().hex,
            "mcp": question.get("mcp"), "answer_key": answer_key,
        }
        if study_result is not None:
            response["study_result"] = study_result
        end = index + 1
        if end < len(self.messages) and self.messages[end]["role"] == "assistant":
            end += 1
        self.messages[index + 1:end] = [response]
        return response["key"]


@dataclass
class StudioSession:
    owner: tuple
    current: Conversation = field(default_factory=Conversation)
    chats: dict[str, Conversation] = field(default_factory=dict)
    notes: dict[str, str] = field(default_factory=dict)

    def select(self, key=None):
        if self.current.messages:
            self.chats[self.current.key] = self.current
        # A new conversation starts empty but keeps the learner's local tool.
        self.current = self.chats[key] if key else Conversation(mcp_tool=self.current.mcp_tool)

    def clear(self):
        self.chats.pop(self.current.key, None)
        self.current = Conversation(mode=self.current.mode, mcp_tool=self.current.mcp_tool)

    def recent(self, today=None):
        today = today or now().date()
        chats = self.chats.copy()
        if self.current.messages:
            chats[self.current.key] = self.current
        for chat in sorted(chats.values(), key=lambda c: c.updated, reverse=True):
            days = (today - chat.updated.date()).days
            group = ("Today" if days <= 0 else "Yesterday" if days == 1
                     else "Previous 7 Days" if days <= 7 else "Older")
            yield {"id": chat.key, "title": chat.title, "group": group, "saved": chat.saved}

    def toggle_note(self, response):
        key = response["key"]
        if key in self.notes:
            del self.notes[key]
        else:
            self.notes[key] = response["content"]
            if response.get("answer_key"):
                self.notes[key] += "\n\n### Answer key\n\n" + response["answer_key"]
