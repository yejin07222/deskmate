"""캘린더와 스크린타임 창의 본문 (DESIGN.md). 창의 틀과 요청 처리는 web 에 있다."""
import calendar
import html
from collections import Counter
from datetime import date, timedelta

from . import routine, todos, totals
from .config import WEEKDAYS
from .privacy import has_excluded_word

_SHOWN = 2  # 날 칸에 바로 보이는 수
_YEARS = range(2000, 2101)
_QUICK = "그냥 공부"
_CATEGORIES = (("study", _QUICK), ("rest", "휴식"), ("away", "자리 비움"), (None, "분류 못 함"))
_TOP_PROGRAMS = 8


def parse_month(text) -> tuple[int, int] | None:
    year, _, month = text.partition("-")
    if not (len(year) == 4 and len(month) == 2 and (year + month).isascii()
            and (year + month).isdigit()):
        return None
    year, month = int(year), int(month)
    return (year, month) if year in _YEARS and 1 <= month <= 12 else None


def month_page(store, cfg, now, year, month, start_form) -> str:
    """start_form(key, 이름 HTML) 은 마감을 누르면 시작하는 폼을 만든다."""
    deadlines = {}
    for todo in todos.list_todos(store, include_done=True, now=now):
        if todo.due is None or any(has_excluded_word(text, cfg.exclude_words)
                                   for text in (todo.title, todo.course)):
            continue
        name = html.escape(todo.title)
        entry = f"<s>{name}</s>" if todo.done else start_form(todo.key, name)
        deadlines.setdefault(todo.due.date(), []).append((todo.done, entry))
    confirmed = [row for row in store.routines()
                 if row["answer"] == 1 and row["active"] and routine.allowed(store, cfg, row)]

    def label(row):
        return html.escape(routine.label(store, row["kind"], row["value"]))

    def cell(day):
        if not day:
            return "<td></td>"
        current = date(year, month, day)
        entries = [entry for _, entry in sorted(deadlines.get(current, ()), key=lambda e: e[0])]
        entries += [label(row) for row in confirmed
                    if row["unit"] == "weekly" and row["weekday"] == current.weekday()]
        items = [f'<div class="entry">{entry}</div>' for entry in entries]
        body = "".join(items[:_SHOWN])
        if len(items) > _SHOWN:
            body += (f"<details><summary>+{len(items) - _SHOWN}</summary>"
                     f"{''.join(items[_SHOWN:])}</details>")
        today = ' class="today"' if current == now.date() else ""
        return f'<td data-day="{current}"{today}><span class="day">{day}</span>{body}</td>'

    def link(step, arrow, name):
        y, m = divmod(year * 12 + month - 1 + step, 12)
        if y not in _YEARS:
            return "<span></span>"
        return f'<a href="/calendar/{y:04d}-{m + 1:02d}" aria-label="{name}">{arrow}</a>'

    head = "".join(f"<th>{name}</th>" for name in WEEKDAYS)
    weeks = "".join(f"<tr>{''.join(map(cell, week))}</tr>"
                    for week in calendar.Calendar().monthdayscalendar(year, month))
    everyday = " · ".join(f"{name}: {label(row)}" for unit, name in (
        ("daily", "매일"), ("weekdays", "평일")) for row in confirmed if row["unit"] == unit)
    return (f'<main><nav>{link(-1, "◀", "지난달")}<span>{year}년 {month}월</span>'
            f'{link(1, "▶", "다음 달")}</nav>'
            f'<table class="month"><tr>{head}</tr>{weeks}</table>'
            + (f'<p class="everyday">{everyday}</p>' if everyday else "") + "</main>")


def _bar_list(kind, rows) -> str:
    """rows: (이름, 초, 막대 모양). 막대 길이는 그 목록 합계의 몫."""
    total = sum(seconds for _, seconds, _ in rows)
    return "<ul class=\"bars\">" + "".join(
        f'<li data-kind="{kind}" data-name="{html.escape(name)}">'
        f'<span class="name">{html.escape(name)}</span><span class="time">{totals.duration(seconds)}</span>'
        f'<div class="bar{style} w{round(100 * seconds / total)}"></div></li>'
        for name, seconds, style in rows) + "</ul>"


def screen_page(store, cfg, now, week) -> str:
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if week:
        start -= timedelta(days=start.weekday())
    categories, programs, tasks = Counter(), Counter(), Counter()
    known = {t.key: t for t in todos.list_todos(store, include_done=True, now=now)}
    for row in store.usage_between(start, now):
        app = (row["app"] or "").lower()
        if row["presence"] == "excluded":
            continue  # 기록 제외는 보이지 않는다
        elif "away" in (row["presence"], row["category"]):
            categories["away"] += cfg.interval_sec
        elif app:  # 프로그램이 빈 틱은 DeskMate 를 보던 시간이라 넣지 않는다
            category, key = row["category"], row["todo_key"]
            todo = known.get(key)
            if category == "task" and todo and todo.kind == todos.TEMP and todo.title == _QUICK:
                category = "study"
            if category == "task" and key:
                title = todo.title if todo else "지운 할 일"
                if has_excluded_word(title, cfg.exclude_words):
                    title = "그 밖의 할 일"
                tasks[title] += cfg.interval_sec
            else:
                categories[None if category == "task" else category] += cfg.interval_sec
            name = app.removesuffix(".exe")
            if has_excluded_word(name, cfg.exclude_words):  # 나중에 더한 제외 단어
                name = "그 밖"
            programs[name] += cfg.interval_sec

    others = programs.pop("그 밖", 0)
    top = programs.most_common()
    others += sum(seconds for _, seconds in top[_TOP_PROGRAMS:])
    top = top[:_TOP_PROGRAMS] + ([("그 밖", others)] if others else [])

    tabs = (('<span>일</span>', '<a href="/screentime/week">주</a>') if not week
            else ('<a href="/screentime">일</a>', '<span>주</span>'))
    nav = f"<main><nav>{''.join(tabs)}</nav>"
    if not categories and not tasks:
        return f"{nav}<p>기록 없음</p></main>"
    body = nav
    if tasks:
        body += _bar_list("todo", [(name, seconds, "") for name, seconds in tasks.most_common()])
    others_rows = [(name, categories[key], " rest" if key == "rest" else "")
                   for key, name in _CATEGORIES if categories[key]]
    if others_rows:
        body += _bar_list("category", others_rows)
    if top:
        by_program = [(name, seconds, "") for name, seconds in top]
        body += (f"<details><summary>▸ 프로그램별 보기</summary>"
                 f"{_bar_list('program', by_program)}</details>")
    return body + "</main>"
