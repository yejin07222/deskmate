"""이어하기 (요구사항 51)."""
from . import environment, launcher


def targets(store, cfg, key, now, open_windows) -> set:
    """직전 작업 때 열려 있었고 지금 닫힌 파일·작업 동반 프로그램 중 열 수 있는 것."""
    previous = set(environment.last_session(store, key, now))
    opened = launcher.open_items(cfg, open_windows)
    env = environment.build(store, key)
    return {item for item, _ in launcher.targets(store, cfg, env)
            if item[0] != "url" and item in previous and not launcher.is_open(item, opened)}


def accept(store, cfg, key, now, open_windows, opener) -> int:
    """닫힌 것만 연다. 열기 기록 번호를 돌려준다."""
    only = targets(store, cfg, key, now, open_windows)
    return launcher.launch(store, cfg, key, now, open_windows, opener,
                           source="resume", only=only)
