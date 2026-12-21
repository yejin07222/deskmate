"""일시정지와 공부 모드와 중지 신호. CLI, 단축키, 기록기는 state 테이블로 주고받는다."""


def set_paused(store, paused: bool, now):
    if paused == is_paused(store):
        return
    store.set_state("paused", "1" if paused else "0")
    store.add_event(now, "pause" if paused else "resume")


def is_paused(store) -> bool:
    return store.get_state("paused", "0") == "1"


def set_hand_study(store, on: bool):
    store.set_state("hand_study", "1" if on else "0")
    store.set_state("hand_study_day", "")
    store.set_state("study_off", "")  # 직접 바꾸면 "껐음" 알림은 거둔다


def is_hand_study(store) -> bool:
    return store.get_state("hand_study", "0") == "1"


def request_stop(store):
    store.set_state("stop_requested", "1")
    store.set_state("user_stopped", "1")


def stop_requested(store) -> bool:
    return store.get_state("stop_requested", "0") == "1"


def user_stopped(store) -> bool:
    """사용자가 중지한 채인지. 자동 복구는 이때 켜지 않는다."""
    return store.get_state("user_stopped", "0") == "1"


def clear_user_stopped(store):
    store.set_state("user_stopped", "0")


def clear_stop_request(store):
    store.set_state("stop_requested", "0")
