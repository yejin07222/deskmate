"""맨 앞 창이 공부 자료인지 판단 (설정 기반)."""
import re


def is_study_material(app: str, title: str | None, cfg) -> bool:
    name = app.lower().removesuffix(".exe")
    if name in {p.lower().removesuffix(".exe") for p in cfg.study_programs}:
        return True
    text = (title or "").lower()
    if any(p and p.lower() in text for p in cfg.study_title_patterns):
        return True
    return any(re.search(re.escape(ext.lower()) + r"(?![a-z0-9])", text)
               for ext in cfg.study_extensions if ext)
