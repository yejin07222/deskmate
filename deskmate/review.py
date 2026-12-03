"""개입 결정의 LLM 검토 (요구사항 19). 막기만 하고, 마감 위험은 막지 못한다."""
from datetime import timedelta

from .privacy import has_excluded_word
from .sanitize import mask

HOLD = timedelta(minutes=60)
MAX_MESSAGE = 60
SLOT = "{todo}"
_TEXT = {"type": "string"}


def _schema(**properties):
    return {"type": "object", "additionalProperties": False,
            "required": list(properties), "properties": properties}


REVIEW_SCHEMA = _schema(send={"type": "boolean"}, reason=_TEXT, message=_TEXT)
MESSAGE_SCHEMA = _schema(message=_TEXT)


def payload(cfg, context, choice, name) -> dict:
    """창 제목은 넣지 않는다. name 은 할 일이나 반복 일 이름."""
    todo = next((t for t in context.todos if t.key == choice.target), None)
    recent = [p.reaction for p in context.past
              if p.kind == choice.kind and p.reaction][-5:]
    safe = name and not has_excluded_word(name, cfg.exclude_words)
    return {
        "kind": choice.kind, "level": context.level, "time": f"{context.now:%H:%M}",
        "hours_to_due": (round((todo.due - context.now).total_seconds() / 3600)
                         if todo and todo.due else None),
        "rest_min": int(context.rest_sec // 60),
        "spent_min": int(context.spent.get(choice.target, 0) // 60),
        "recent_reactions": {r: recent.count(r) for r in set(recent)},
        "name": mask(name) if safe else None,
    }


def sentence(template, name) -> str | None:
    """쓸 수 있는 문장이면 이름을 채워서."""
    if (not name or SLOT not in template or len(template) > MAX_MESSAGE
            or len(template.splitlines()) != 1):
        return None
    return template.replace(SLOT, name)
