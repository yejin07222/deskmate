"""명령줄 진입점: python -m deskmate <명령>."""
import argparse
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import (appwindow, autos, autostart, coach, control, estimate, evaluate, history, labels, launcher, lms_sync, media,
               mini, notify, protocol, recent_files, study_off, supervisor, titles, todos, tray, web)
from . import llm as llm_module
from .canvas import CanvasClient, CanvasError
from .config import CONFIG_PATH, PROJECT_ROOT, ConfigError, load_config
from .envfile import load_token
from .judge import Judge
from .models import KST
from .recorder import Recorder, SystemClock
from .store import Store

ALREADY_RUNNING_EXIT_CODE = 3
ENV_PATH = PROJECT_ROOT / ".env"
_LEVEL_NAMES = {"quiet": "조용히", "normal": "보통", "strict": "빡빡하게"}


def _run(cfg) -> int:
    from . import winapi
    from .ask_dialog import ask_study
    from .audio import AudioProbe

    # 0이 아닌 코드: 감독자가 계속 재시도해, 먼저 돌던 기록기가 꺼지면 이어받는다.
    if not winapi.acquire_single_instance("Local\\DeskMate-recorder"):
        print("기록기가 이미 실행 중입니다.")
        return ALREADY_RUNNING_EXIT_CODE

    store = Store.open(cfg.data_dir)
    control.clear_user_stopped(store)
    clock = SystemClock()
    last_logged = {}

    def log(kind, error):
        """같은 종류의 오류는 분당 한 번만 남긴다."""
        now = clock.now()
        if kind not in last_logged or now - last_logged[kind] >= timedelta(minutes=1):
            last_logged[kind] = now
            detail = error if isinstance(error, str) else type(error).__name__
            # 소리 조회 오류 문구에는 프로그램 이름이 섞일 수 있다 (요구사항 46).
            if kind != "audio_error" and not isinstance(error, str):
                detail += f": {error}"
            store.add_event(now, kind, detail)

    audio = AudioProbe(cfg.audio_peak_threshold, winapi.window_titles,
                       on_error=lambda e: log("audio_error", e))
    reader = media.MediaReader()  # 오류는 Sample.media_error 로 기록기가 남긴다
    probe = winapi.WindowsProbe(audio, clock, skip_title=web.PAGE_TITLE, media_reader=reader)
    llm = llm_module.LLM(store, cfg, clock, key=_llm_key(cfg, log))
    recorder = Recorder(
        cfg, store, probe, clock, ask=ask_study, judge=Judge(store, cfg, llm=llm),
        recent=lambda: recent_files.read_recent(recent_files.default_recent_folder()))
    server = _start_web(cfg, store, clock, log, reader, llm.available)
    if server is not None:  # 페이지가 없으면 알림을 눌러도 갈 곳이 없다
        recorder.coach = _coach(cfg, store, clock, winapi, log, recorder.judge, llm)
    appwindow.Tracker(cfg.data_dir, lambda: winapi.window_rect(web.PAGE_TITLE)).run()
    try:
        mini.start(cfg.data_dir)
    except OSError as e:  # 미니 아이콘이 없어도 기록은 계속한다
        log("mini_error", e)
    open_page = None
    if server is not None:  # 서버가 없으면 같은 포트의 다른 프로그램을 열지 않는다
        open_page = lambda: _open_page(cfg, log)
    hotkeys = None
    try:
        hotkeys = winapi.HotkeyListener(_hotkeys(cfg, store, clock, open_page),
                                        on_error=lambda e: log("hotkey_error", e))
        hotkeys.start()
    except ValueError as e:  # 단축키 설정이 틀려도 기록은 계속한다
        log("hotkey_error", e)
        print(e)
    icon = None
    try:
        icon = winapi.TrayIcon(tray.Controls(store, clock, open_page),
                               on_error=lambda e: log("tray_error", e))
        icon.start()
    except Exception as e:  # 아이콘이 없어도 기록은 계속한다
        log("tray_error", e)
        icon = None
    try:
        return recorder.run(threading.Event())
    except KeyboardInterrupt:
        return 0
    finally:
        if icon is not None:
            icon.stop()
        if hotkeys is not None:
            hotkeys.stop()
        if server is not None:
            server.shutdown()
            server.server_close()
        store.close()


def _llm_key(cfg, log) -> str | None:
    """Claude API 를 고른 때만 .env 에서 키를 읽는다. 없으면 규칙만."""
    if cfg.llm_provider != llm_module.ANTHROPIC:
        return None
    try:
        return load_token(ENV_PATH, "ANTHROPIC_API_KEY")
    except ConfigError as e:
        log("llm_error", type(e).__name__)
        return None


def _llm_status(cfg, store):
    llm = llm_module.LLM(store, cfg, SystemClock(), key=_llm_key(cfg, lambda *a: None))
    state = "" if llm.available else " (키 없음, 규칙만)"
    print(f"LLM: {llm.provider}, {llm.model}{state}")
    print(f"LLM 호출: 오늘 {llm.used_today()}/{cfg.llm_daily_limit}")
    error = store.last_llm_error()
    if error:
        print("마지막 LLM 오류:", error)


def _coach(cfg, store, clock, winapi, log, judge, llm):
    lms = None
    if cfg.lms_url:
        try:
            lms = CanvasClient(cfg.lms_url, load_token(ENV_PATH))
        except (ConfigError, CanvasError) as e:  # LMS 과제 알림만 못 보낸다
            log("coach_error", type(e).__name__)
    # coach 는 워커 스레드에서 돌므로 알림을 바로 보내고 실패를 기록한다.
    def toast(message):
        registry = protocol.Registry()
        button, label = None, "취소"
        if message.endswith(autos.SUFFIX):
            button = protocol.cancel_url(registry)
        elif message == study_off.MESSAGE:
            button, label = protocol.study_url(registry), "다시 켜기"
        notify.show_toast(protocol.url(registry, _page_url(cfg)), message, cancel=button,
                          label=label)

    return coach.Coach(
        store, cfg, clock, notify=toast,
        opener=_com_open, list_windows=lambda: winapi.list_windows(web.PAGE_TITLE),
        lms=lms, enabled=notify.toasts_enabled, judge=judge, llm=llm)


def _com_open(target, program=None):
    import comtypes

    comtypes.CoInitialize()  # os.startfile 이 쓰는 셸 확장용
    launcher.os_open(target, program)


def _hotkeys(cfg, store, clock, open_page) -> dict:
    """{단축키: 할 일}. 열기 단축키가 다른 것과 겹치면 기존 기능이 우선."""
    hotkeys = {
        cfg.hotkey_pause: lambda: control.set_paused(
            store, not control.is_paused(store), clock.now()),
        cfg.hotkey_hand_study: lambda: control.set_hand_study(
            store, not control.is_hand_study(store)),
    }
    key = cfg.hotkey_open
    taken = {k.replace(" ", "").lower() for k in hotkeys}
    if open_page is not None and key and key.replace(" ", "").lower() not in taken:
        hotkeys[key] = open_page
    return hotkeys


def _open_page(cfg, log):
    """앱 창으로 화면을 연다. 단축키와 트레이 스레드에서 부른다."""
    try:
        import comtypes

        from . import winapi

        comtypes.CoInitialize()  # os.startfile 이 쓰는 셸 확장용
        appwindow.show(_page_url(cfg), web.PAGE_TITLE, focus=winapi.focus_window,
                       fallback=launcher.os_open, resize=winapi.resize_window,
                       profile=cfg.data_dir / "edge-profile",
                       rect=appwindow.load_rect(cfg.data_dir))
    except OSError as e:
        log("open_page_error", type(e).__name__)


def _page_url(cfg) -> str:
    return f"http://127.0.0.1:{cfg.web_port}/"


def _file_candidates(cfg):
    """추정에 쓸 파일 목록: 최근 파일, 다운로드, 검색 폴더. 5분 동안 다시 읽지 않는다."""
    cached = {}

    def listed():
        if not cached or time.monotonic() - cached["at"] > 300:
            folders = dict.fromkeys([str(Path.home() / "Downloads"), *cfg.search_folders])
            recent = recent_files.read_recent(recent_files.default_recent_folder())
            cached.update(at=time.monotonic(), found=estimate.candidates(recent, folders))
        return cached["found"]

    return listed


def _start_web(cfg, store, clock, log, reader, llm_on=None):
    """페이지 서버를 스레드로 띄운다. 실패해도(포트 사용 중 등) 기록은 계속한다."""
    # comtypes 는 처음 import 한 스레드에서 COM 을 초기화한다. 그 스레드는 메인이어야
    # 최근 파일 읽기가 동작하므로, 서버 스레드를 띄우기 전에 여기서 불러온다.
    import comtypes

    from . import filepick, images, winapi

    app = web.App(store, cfg, clock, launcher.os_open,
                  lambda: winapi.list_windows(web.PAGE_TITLE),
                  resolve=lambda: history.resolve(store, cfg, clock.now()),
                  playing=reader.sessions, llm_on=llm_on,
                  pick=lambda: filepick.pick_image(web.PAGE_TITLE, images.MAX_FILE),
                  guess=_file_candidates(cfg))
    try:
        server = web.make_server(app, cfg.web_port)
    except (OSError, OverflowError) as e:
        log("web_error", e)
        return None

    def serve():
        comtypes.CoInitialize()  # os.startfile 이 쓰는 셸 확장용
        server.serve_forever()

    threading.Thread(target=serve, daemon=True).start()
    return server


def _mcp(cfg, store) -> int:
    """stdio MCP 서버. 표준 출력은 MCP 메시지에만 쓴다."""
    # _start_web 과 같은 이유로 메인 스레드에서 먼저 불러온다.
    import comtypes  # noqa: F401

    from . import mcp_server, winapi

    clock = SystemClock()
    server = mcp_server.build(
        store, cfg, clock, _com_open, lambda: winapi.list_windows(web.PAGE_TITLE),
        resolve=lambda: history.resolve(store, cfg, clock.now()),
        playing=media.MediaReader().sessions)
    server.run("stdio")
    return 0


def _supervise(revive) -> int:
    from . import winapi

    if not winapi.acquire_single_instance("Local\\DeskMate-supervisor"):
        return 0
    log = lambda line: None
    try:
        cfg = load_config(CONFIG_PATH)
    except ConfigError:  # 설정 오류는 기록기가 알린다
        cfg = None
    if cfg is not None:
        store = Store.open(cfg.data_dir)
        try:
            if revive and control.user_stopped(store):
                return 0
            control.clear_user_stopped(store)
        finally:
            store.close()
        log = supervisor.file_log(cfg.data_dir / "supervisor.log")
    log("감시 시작 (자동 복구)" if revive else "감시 시작")
    supervisor.run_supervised([sys.executable, "-m", "deskmate", "run"], log=log)
    return 0


def _clean_titles(store, apply):
    """바꾸기 전 제목은 앞부분(주소의 사이트까지)만 보인다."""
    found = titles.preview(store)
    for table, old, new, count in found:
        shown = "/".join(old.split("/")[:3])[:60]
        print(f"{table}  {count}행  {shown}…  →  {new}")
    print(f"모두 {len(found)}종류, {sum(f[3] for f in found)}행")
    if apply:
        print("바꿈:", titles.apply(store), "행")
    elif found:
        print("바꾸려면 --yes 를 붙여 다시 실행하세요.")


def _status(cfg, store):
    now = SystemClock().now()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    print("상태:", "paused" if control.is_paused(store) else "running(일시정지 아님)")
    print("공부 모드:", "on" if control.is_hand_study(store) else "off")
    print("페이지:", _page_url(cfg))
    print("관리 정도:", _LEVEL_NAMES[coach.level(store)])
    _llm_status(cfg, store)
    quiet = coach.quiet_until(store)
    if quiet and quiet > now:
        print(f"조용한 시간: {quiet:%m-%d %H:%M} 까지")
    error, missing = store.get_state("media_error"), store.get_state("media_missing")
    if error or missing:
        names = "" if error else f": {missing}"
        print(f"미디어 정보 사용 불가 (창 제목 사용){names}")
    if not notify.toasts_enabled():
        print("경고: 윈도우 알림이 꺼져 있어 알림이 보이지 않습니다. "
              "설정 > 시스템 > 알림에서 켜 주세요.")
    records = store.records_between(midnight - timedelta(days=1), now)
    print("오늘 행 수:", sum(r.ts >= midnight for r in records))
    last = store.last_record()
    if last is None:
        print("기록 없음")
        return
    print(f"마지막 기록: {int((now - last.ts).total_seconds())}초 전")
    for activity in store.activity_between(last.ts, last.ts):
        print("현재 분류:", activity.category or "기록 제외", activity.todo_key or "")
    for r in store.records_between(last.ts - timedelta(seconds=4 * cfg.interval_sec), last.ts):
        print(f"{r.ts:%H:%M:%S}  {r.presence}/{r.reason}  {r.app}  {r.title or ''}")
        for a in r.audio:
            print(f"          소리: {a.app}  {a.title or ''}")


def _sync(cfg, store) -> int:
    if not cfg.lms_url:
        print("config.toml 에 lms_url 을 설정해 주세요.")
        return 2
    try:
        client = CanvasClient(cfg.lms_url, load_token(ENV_PATH))
        failed = lms_sync.sync(client, store, SystemClock().now())
    except (ConfigError, CanvasError) as e:
        print(e)
        return 1
    if failed:
        print("동기화에 실패한 과목 (이전 내용 유지):", ", ".join(failed))
        return 1
    print("동기화 완료")
    return 0


def _eval(args, cfg, store) -> int:
    clock = SystemClock()
    models = [m.strip() for m in (args.models or "").split(",") if m.strip()]
    if models:
        key = None
        if args.allow_api and any(m.startswith("claude") for m in models):
            try:
                key = load_token(ENV_PATH, "ANTHROPIC_API_KEY")
            except ConfigError as e:
                print(e)
        try:
            asked = evaluate.run_models(store, cfg, clock, models, args.allow_api, key)
        except ValueError as e:
            print(e)
            return 2
        for model, count in asked.items():
            print(f"{model}: 새로 물은 틱 {count['asked']}, 실패 {count['failed']}")
    result = evaluate.report(store, cfg, clock.now())
    print(evaluate.render(result))
    print("저장:", evaluate.save(result, cfg.data_dir, clock.now()))
    return 0


def _todo_line(item) -> str:
    due = f"{item.due:%Y-%m-%d %H:%M}" if item.due else "마감 없음"
    parts = ["[x]" if item.done else "[ ]", item.key, due, item.title]
    if item.course:
        parts.append(f"({item.course})")
    if item.kind == "event":
        parts.append("[일정]")
    if not item.online:
        parts.append("[온라인 제출 없음]")
    return "  ".join(parts)


def _todo(args, store) -> int:
    try:
        if args.action == "list":
            items = todos.list_todos(store, include_done=args.all, now=SystemClock().now())
            print("\n".join(map(_todo_line, items)) if items else "할 일 없음")
        elif args.action == "add":
            key = todos.add(store, args.title, due=args.due,
                            kind="event" if args.event else "task", course=args.course)
            print("추가함:", key)
        elif args.action == "edit":
            todos.edit(store, args.key, title=args.title, due=args.due, clear_due=args.no_due)
            print("수정함:", args.key)
        elif args.action == "delete":
            todos.delete(store, args.key)
            print("삭제함:", args.key)
        else:
            todos.set_done(store, args.key, args.action == "done", SystemClock().now())
            print("완료" if args.action == "done" else "완료 해제", args.key)
    except todos.TodoError as e:
        print(e)
        return 1
    return 0


def _autostart(command) -> int:
    action = {"install-autostart": autostart.install_autostart,
              "uninstall-autostart": autostart.uninstall_autostart,
              "autostart-status": autostart.autostart_status}[command]
    result = action()
    print((result.stdout + result.stderr).strip())
    if result.returncode == 0 and command != "autostart-status":
        _protocol(command == "install-autostart")
    return result.returncode


def _protocol(install):
    """알림 클릭용 주소를 자동 시작과 함께 등록하고 지운다."""
    try:
        if install:
            protocol.register(protocol.Registry(),
                              Path(sys.executable).with_name("pythonw.exe"),
                              PROJECT_ROOT / "scripts" / "open_window.pyw")
        else:
            protocol.unregister(protocol.Registry())
    except (ImportError, OSError) as e:  # 실패해도 알림은 브라우저 탭으로 열린다
        print(f"알림 클릭용 주소를 바꾸지 못했어요: {type(e).__name__}")


def _parser():
    parser = argparse.ArgumentParser(prog="deskmate")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("supervise").add_argument("--revive", action="store_true")
    for name in ("run", "status", "pause", "resume", "stop",
                 "install-autostart", "uninstall-autostart", "autostart-status", "sync", "mcp",
                 "open", "cancel"):
        commands.add_parser(name)
    commands.add_parser("hand-study").add_argument("mode", choices=("on", "off"))
    score = commands.add_parser("eval", help="합격 기준 1~5 계산")
    score.add_argument("--models", help="쉼표로 나눈 모델 이름. 정답 붙은 틱을 다시 묻는다")
    score.add_argument("--allow-api", action="store_true", help="Claude 모델 사용 (비용)")
    draw = commands.add_parser("label-test", help="시험용 정답 표본 뽑기")
    draw.add_argument("--since", required=True, help="YYYY-MM-DD")
    draw.add_argument("--until", required=True, help="YYYY-MM-DD (그날까지)")
    draw.add_argument("--seed", type=int, required=True)
    demo = commands.add_parser("demo", help="가짜 데이터로 돌려보기")
    demo.add_argument("--port", type=int, default=8766)
    demo.add_argument("--ollama", action="store_true", help="가짜 답 대신 내 Ollama 사용")
    demo.add_argument("--video", action="store_true", help="영상용 데모 (파일을 실제로 연다)")
    demo.add_argument("--mcp", action="store_true", help="영상용 데모 데이터를 보는 MCP 서버")
    demo.add_argument("--stop", action="store_true", help="영상용 데모 끄기")
    commands.add_parser("clean-titles", help="저장된 주소 모양의 제목 가리기").add_argument(
        "--yes", action="store_true", help="미리 보기가 아니라 바꾸기")
    wipe = commands.add_parser("wipe")
    wipe.add_argument("--yes", action="store_true")
    wipe.add_argument("--all", action="store_true", help="할 일과 LMS 내용까지 삭제")

    actions = commands.add_parser("todo").add_subparsers(dest="action", required=True)
    actions.add_parser("list").add_argument(
        "--all", action="store_true", help="끝난 일과 마감이 7일 넘게 지난 일까지 표시")
    add = actions.add_parser("add")
    add.add_argument("title")
    add.add_argument("--due")
    add.add_argument("--event", action="store_true")
    add.add_argument("--course")
    edit = actions.add_parser("edit")
    edit.add_argument("key")
    edit.add_argument("--title")
    due = edit.add_mutually_exclusive_group()
    due.add_argument("--due")
    due.add_argument("--no-due", action="store_true")
    for name in ("delete", "done", "undo"):
        actions.add_parser(name).add_argument("key")
    return parser


def main(argv=None) -> int:
    # pythonw 에는 표준 출력이 없다. 파이프로 나갈 때는 UTF-8 로 쓴다.
    if sys.stdout is not None:
        encoding = None if sys.stdout.isatty() else "utf-8"
        sys.stdout.reconfigure(encoding=encoding, errors="replace")
    args = _parser().parse_args(argv)

    if args.command == "supervise":
        return _supervise(args.revive)
    if args.command == "demo":  # 설정, 토큰, data/ 를 읽지 않는다
        if args.video or args.mcp or args.stop:
            from . import video

            if args.stop:
                video.request_stop()
                print("데모를 끄라고 했어요.")
                return 0
            return video.mcp() if args.mcp else video.serve(args.port)
        from . import demo

        return demo.serve(args.port, args.ollama)
    if "autostart" in args.command:
        return _autostart(args.command)

    try:
        cfg = load_config(CONFIG_PATH)
    except ConfigError as e:
        print(e, file=sys.stderr if args.command == "mcp" else sys.stdout)
        return 2
    if args.command == "run":
        return _run(cfg)
    if args.command == "open":  # 서버는 돌고 있는 기록기의 것
        _open_page(cfg, lambda kind, error: None)
        return 0

    if args.command == "wipe" and not args.yes:
        question = ("직접 넣은 일과 완료 표시까지 모두 지울까요? 복구할 수 없습니다."
                    if args.all else "사용 기록을 모두 지울까요?")
        if input(f"{question} [y/N] ").strip().lower() != "y":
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
            if args.mode == "on":
                study_off.restore(store, SystemClock().now())
            else:
                control.set_hand_study(store, False)
            print("공부 모드:", args.mode)
        elif args.command == "clean-titles":
            _clean_titles(store, args.yes)
        elif args.command == "stop":
            control.request_stop(store)
            print("중지를 요청했습니다.")
        elif args.command == "cancel":  # 알림의 [취소]
            if autos.cancel(store, SystemClock().now(), cfg.interval_sec):
                control.set_hand_study(store, False)
                print("취소했어요.")
            else:
                print("취소할 것이 없어요.")
        elif args.command == "mcp":
            return _mcp(cfg, store)
        elif args.command == "sync":
            return _sync(cfg, store)
        elif args.command == "todo":
            return _todo(args, store)
        elif args.command == "label-test":
            count = labels.draw_test(
                store, cfg, datetime.fromisoformat(args.since).replace(tzinfo=KST),
                datetime.fromisoformat(args.until).replace(hour=23, minute=59, second=59,
                                                           tzinfo=KST), args.seed)
            if not count:
                print(f"{labels.SIZE}개를 채울 기록이 없어 그대로 뒀어요.")
                return 1
            print(f"시험용 {count}개를 뽑았어요. 고치기용 {len(store.tune_labels())}개는 보관했어요.")
            print("\n".join(evaluate._sample_lines(labels.summary(store))))
        elif args.command == "eval":
            return _eval(args, cfg, store)
        elif args.command == "wipe":
            counts = store.wipe_all(include_todos=args.all)
            print("삭제함:", ", ".join(f"{table} {n}" for table, n in counts.items()))
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
