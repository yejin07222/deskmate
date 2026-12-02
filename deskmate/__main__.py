"""명령줄 진입점: python -m deskmate <명령>."""
import argparse
import sys
import threading
from datetime import timedelta

from . import autostart, control, supervisor
from .config import CONFIG_PATH, ConfigError, load_config
from .recorder import Recorder, SystemClock
from .store import Store

ALREADY_RUNNING_EXIT_CODE = 3


def _run(cfg) -> int:
    from . import winapi
    from .ask_dialog import ask_study
    from .audio import AudioProbe

    # 0이 아닌 코드: 감독자가 계속 재시도해, 먼저 돌던 기록기가 꺼지면 이어받는다.
    if not winapi.acquire_single_instance("Local\\DeskMate-recorder"):
        print("기록기가 이미 실행 중입니다.")
        return ALREADY_RUNNING_EXIT_CODE

    store = Store.open(cfg.data_dir)
    clock = SystemClock()
    last_logged = {}

    def log(kind, error):
        """같은 종류의 오류는 분당 한 번만 남긴다."""
        now = clock.now()
        if kind not in last_logged or now - last_logged[kind] >= timedelta(minutes=1):
            last_logged[kind] = now
            detail = type(error).__name__
            # 소리 조회 오류 문구에는 프로그램 이름이 섞일 수 있다 (요구사항 46).
            if kind != "audio_error":
                detail += f": {error}"
            store.add_event(now, kind, detail)

    audio = AudioProbe(cfg.audio_peak_threshold, winapi.window_titles,
                       on_error=lambda e: log("audio_error", e))
    recorder = Recorder(cfg, store, winapi.WindowsProbe(audio, clock), clock, ask=ask_study)
    hotkeys = None
    try:
        hotkeys = winapi.HotkeyListener({
            cfg.hotkey_pause: lambda: control.set_paused(
                store, not control.is_paused(store), clock.now()),
            cfg.hotkey_hand_study: lambda: control.set_hand_study(
                store, not control.is_hand_study(store)),
        }, on_error=lambda e: log("hotkey_error", e))
        hotkeys.start()
    except ValueError as e:  # 단축키 설정이 틀려도 기록은 계속한다
        log("hotkey_error", e)
        print(e)
    try:
        return recorder.run(threading.Event())
    except KeyboardInterrupt:
        return 0
    finally:
        if hotkeys is not None:
            hotkeys.stop()
        store.close()


def _status(cfg, store):
    now = SystemClock().now()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    print("상태:", "paused" if control.is_paused(store) else "running(일시정지 아님)")
    print("공부 모드:", "on" if control.is_hand_study(store) else "off")
    records = store.records_between(midnight - timedelta(days=1), now)
    print("오늘 행 수:", sum(r.ts >= midnight for r in records))
    last = store.last_record()
    if last is None:
        print("기록 없음")
        return
    print(f"마지막 기록: {int((now - last.ts).total_seconds())}초 전")
    for r in store.records_between(last.ts - timedelta(seconds=4 * cfg.interval_sec), last.ts):
        print(f"{r.ts:%H:%M:%S}  {r.presence}/{r.reason}  {r.app}  {r.title or ''}")
        for a in r.audio:
            print(f"          소리: {a.app}  {a.title or ''}")


def _autostart(command) -> int:
    action = {"install-autostart": autostart.install_autostart,
              "uninstall-autostart": autostart.uninstall_autostart,
              "autostart-status": autostart.autostart_status}[command]
    result = action()
    print((result.stdout + result.stderr).strip())
    return result.returncode


def _parser():
    parser = argparse.ArgumentParser(prog="deskmate")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "supervise", "status", "pause", "resume", "stop",
                 "install-autostart", "uninstall-autostart", "autostart-status"):
        commands.add_parser(name)
    commands.add_parser("hand-study").add_argument("mode", choices=("on", "off"))
    commands.add_parser("wipe").add_argument("--yes", action="store_true")
    return parser


def main(argv=None) -> int:
    # pythonw 에는 표준 출력이 없다. 파이프로 나갈 때는 UTF-8 로 쓴다.
    if sys.stdout is not None:
        encoding = None if sys.stdout.isatty() else "utf-8"
        sys.stdout.reconfigure(encoding=encoding, errors="replace")
    args = _parser().parse_args(argv)

    if args.command == "supervise":
        from . import winapi

        if winapi.acquire_single_instance("Local\\DeskMate-supervisor"):
            supervisor.run_supervised([sys.executable, "-m", "deskmate", "run"])
        return 0
    if "autostart" in args.command:
        return _autostart(args.command)

    try:
        cfg = load_config(CONFIG_PATH)
    except ConfigError as e:
        print(e)
        return 2
    if args.command == "run":
        return _run(cfg)

    if args.command == "wipe" and not args.yes:
        if input("모든 기록을 지울까요? [y/N] ").strip().lower() != "y":
            print("취소했습니다.")
            return 1

    store = Store.open(cfg.data_dir)
    try:
        if args.command == "status":
            _status(cfg, store)
        elif args.command in ("pause", "resume"):
            control.set_paused(store, args.command == "pause", SystemClock().now())
            print("일시정지" if args.command == "pause" else "다시 기록")
        elif args.command == "hand-study":
            control.set_hand_study(store, args.mode == "on")
            print("공부 모드:", args.mode)
        elif args.command == "stop":
            control.request_stop(store)
            print("중지를 요청했습니다.")
        elif args.command == "wipe":
            counts = store.wipe_all()
            print("삭제함:", ", ".join(f"{table} {n}" for table, n in counts.items()))
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
