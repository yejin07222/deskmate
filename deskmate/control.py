"""일시정지·공부 모드·중지 신호. CLI·단축키·기록기는 state 테이블로 주고받는다."""


def set_paused(store, paused: bool, now):
    if paused == is_paused(store):
        return
    store.set_state("paused", "1" if paused else "0")
    store.add_event(now, "pause" if paused else "resume")


def is_paused(store) -> bool:
    return store.get_state("paused", "0") == "1"


def set_hand_study(store, on: bool):
    store.set_state("hand_study", "1" if on else "0")


def is_hand_study(store) -> bool:
    return store.get_state("hand_study", "0") == "1"


def request_stop(store):
    store.set_state("stop_requested", "1")


def stop_requested(store) -> bool:
    return store.get_state("stop_requested", "0") == "1"


def clear_stop_request(store):
    store.set_state("stop_requested", "0")
