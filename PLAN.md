# DeskMate 1단계 계획 — 사용 기록 (요구사항 1~9)

## 0. 맥락

DeskMate는 사용 기록 → 분류 → 계획 → 개입 → 작업 환경 복원으로 이어진다. 1단계는 맨 아래층인 **"5초마다 앞 창과 소리 내는 프로그램을 SQLite에 믿을 수 있게 쌓는 기록기"** 만 만든다. 이후 모든 단계가 이 데이터에 의존한다.

이번 개정(REQUIREMENTS.md 새 버전 반영):
- **새 요구사항 2번**(소리를 내는 프로그램 + 읽을 수 있으면 그 창 제목)을 추가. 이후 "작업 동반"(17번), 작업 동반 프로그램 복원(20, 21번)의 원재료다.
- 이전 계획의 2~8번은 **3~9번으로 번호가 하나씩 밀림**. 내용(자리 비움 3, 입력 없음 질문 4, 공부 모드 5, 저장 6, 제외 목록 7, 일시정지와 삭제 8, 자동 시작 9)은 유지하되 합격 기준과 스키마를 오디오에 맞게 고침.
- 휴식(넷플릭스와 게임 등)은 나쁜 것이 아니라는 원칙에 따라, 1단계는 **판단 없이 사실만 기록**한다 (분류는 3단계).

현재 저장소는 `REQUIREMENTS.md`, `.gitignore`뿐이다. 승인하면 이 문서를 `PLAN.md`로 저장하고 **멈춘다.** 구현은 별도 지시 후 시작한다.

### 실행과 개발 환경 (이 계획 전체의 전제)

| 항목 | 결정 |
|---|---|
| 실행 | **윈도우 Python** (`C:\Users\jinyk\AppData\Local\Programs\Python\Python312\python.exe`, 3.12.10 확인함). 기록기는 WSL의 python3로 실행하지 않는다. WSL에서는 소리, 창, 입력 상태를 볼 수 없다. |
| 개발 | WSL의 Claude Code. 파일 편집은 `/mnt/c/Users/jinyk/Documents/deskmate`에서, **실행과 테스트는 WSL에서 `python.exe`를 호출**한다 (WSL→Windows interop). |
| 가상환경 | `python.exe -m venv .venv` → `.venv/Scripts/python.exe` (`.venv/`는 이미 gitignore). |
| 테스트 | `scripts/py.sh -m pytest` (`.venv/Scripts/python.exe` 우선, 없으면 PATH의 `python.exe`). 테스트도 **윈도우 Python으로** 돌려 실제 실행 환경과 일치시킨다. |
| 구조 | 핵심 로직은 윈도우 API를 import하지 않는 순수 코드, 윈도우 호출은 `winapi.py`, `audio.py` 어댑터로 분리하고 가짜(fake)를 주입해 테스트. 실제 API 테스트는 `@pytest.mark.windows`. |
| 외부 패키지 | 런타임: **`pycaw`(+`comtypes`) 만 추가** (소리 세션 조회용, 아래 §6-1 참고). 나머지는 표준 라이브러리(`ctypes`, `sqlite3`, `tomllib`, `tkinter`, `subprocess`). `requirements.txt`(런타임, 설치된 버전으로 고정), `requirements-dev.txt`(pytest). |
| SQLite 접근 | **DB 파일은 윈도우 Python만 연다.** WSL에서 `/mnt/c`의 WAL DB를 열면 잠금이 깨질 수 있다. 확인은 `python.exe -m deskmate status`로. |
| 시각 | 한국 시간 고정 오프셋(`timezone(timedelta(hours=9))`), ISO 8601 문자열로 저장. (`zoneinfo`는 윈도우에 tzdata 별도 설치가 필요해서 쓰지 않음) |
| 줄바꿈 | `.gitattributes`에 `* text=auto eol=lf`. |

---

## 1. 요구사항별 합격 기준 (하나씩)

"자동"은 `pytest`, "수동"은 사람이 윈도우에서 확인. 8번은 기능이 둘(일시정지 / 삭제)이라 8a, 8b로 나눴다.

| # | 요구사항 | 합격 기준 | 방식 | 테스트 |
|---|---|---|---|---|
| 1 | 5초마다 앞 창 기록 | 가짜 시계와 프로브로 60초(12틱)를 돌리면 **정확히 12행**, 시각 간격 5초, 각 행의 `app`, `title`이 그 순간의 맨 앞 창과 같다. *수동:* `run`을 1분 켜고 창을 바꿔 쓴 뒤 `status` 최근 행이 실제와 일치. | 자동+수동 | `test_recorder.py::test_tick_every_interval` |
| 2 | 소리 내는 프로그램 기록 | 가짜 오디오 프로브가 ① 소리 나는 `spotify.exe`(창 제목 "가수 - 곡") ② 소리 나는 `chrome.exe`(제목 못 읽음) ③ 무음 세션 `vlc.exe` ④ 뮤트된 `teams.exe`를 돌려줄 때, 그 틱의 오디오 기록은 **①②만**이고 ①의 제목은 "가수 - 곡", ②의 제목은 NULL. 맨 앞 창이 메모장이어도 오디오 행은 남는다. 소리가 없으면 오디오 행 0개. *수동:* Spotify 재생 + 메모장을 앞에 두고 `status`에 `spotify.exe` + 곡 제목. | 자동+수동 | `test_audio.py`, `test_recorder.py::test_audio_saved_with_tick` |
| 3 | 자리 비움 / 공부 | 표 기반 테스트 한 개: ① 잠금 → `away/lock` ② 입력 없음 179초 → `active` ③ 180초 + 강의 PDF 창 → `reading/idle_study` ④ 180초 + 공부 자료 아닌 창 → `away/idle_away` ⑤ 틱 사이 10분 공백(절전) → 5초 간격 120행 `away/sleep`. | 자동 | `test_presence.py::test_decide_table`, `test_recorder.py::test_sleep_gap_filled` |
| 4 | 1시간 입력 없음 → 복귀 시 질문 | 70분 입력 없음 뒤 입력 복귀: 묻기 콜백이 **정확히 1번** 호출(구간 시작과 끝 전달). "예"면 구간 전체 `reading/user_confirmed`, "아니오"면 `away/user_confirmed`. 59분이면 호출 0번. 같은 구간은 다시 묻지 않음. | 자동 | `test_idle_review.py` |
| 5 | 공부 모드 | 모드 ON + 입력 없음 10분 + 공부 자료 아닌 창 → `reading/hand_study`. OFF 다음 틱부터 `away`. *수동:* `hand-study on` 후 가만히 4분 → `status`가 `reading`. | 자동+수동 | `test_presence.py`, `test_control.py` |
| 6 | SQLite 파일에만 저장 | 틱 3번을 임시 폴더에서 돌린 전후로 파일 시스템을 비교해 새로 생긴 파일이 **`data/` 아래 `.db`(+`-wal`/`-shm`)뿐**(로그, json, csv 없음). 오류 기록도 DB `events` 테이블로만. | 자동 | `test_store.py::test_only_sqlite_in_data_dir` |
| 7 | 제외 목록: 이름만 저장 | 제외 목록에 `KakaoTalk.exe`(대소문자, `.exe` 유무 무시) → 앞 창이든 **오디오 항목이든** `app`은 저장, `title`은 NULL. 닫은 뒤 `.db`/`.db-wal` 바이트에 원래 제목 문자열(앞 창 제목, 곡 제목 모두)이 없다. | 자동 | `test_privacy.py`, `test_store.py::test_excluded_title_not_on_disk` |
| 8a | 단축키 일시정지와 재개 | 일시정지 중 틱 3번 → 앞 창과 오디오 행 모두 0개 증가, 재개 후 다시 증가. 일시정지 구간을 절전 공백으로 오인해 `away`로 채우지 않는다. `"ctrl+alt+shift+p"` → (modifier, vk) 정확히 파싱. *수동:* 실제 단축키로 토글, `status`가 paused/running 표시. | 자동+수동 | `test_control.py`, `test_winapi_pure.py::test_parse_hotkey` |
| 8b | 명령 하나로 전체 삭제 | `wipe --yes` 한 번이면 `records`, `audio`, `events`, `idle_questions` 행이 0이고, 이전 창 제목과 곡 제목 문자열이 `.db`/`-wal` 바이트에 남지 않는다 (`secure_delete`+`VACUUM`+체크포인트). 종료 코드 0. | 자동 | `test_wipe.py` |
| 9 | 윈도우 시작 시 자동 시작, 오류 시 재시작 | 자동: 자식이 비정상 종료 2번 뒤 정상 종료하는 가짜 상황에서 감독자가 **3번 실행**, 대기 1→2초, 코드 0이면 재시작 안 함. 작업 XML에 로그온 트리거와 실패 시 재시작, `pythonw.exe` 포함. *수동(진짜 기준):* `install-autostart` 후 로그아웃→로그인(또는 재부팅)하면 30초 안에 새 행, 작업 관리자에서 `pythonw.exe`를 강제 종료하면 1분 안에 다시 행. | 자동+**수동** | `test_supervisor.py`, `test_autostart.py` |

---

## 2. 만들 파일 목록

```
deskmate/
├─ PLAN.md                     # 이 문서 (승인 후 저장)
├─ config.example.toml         # 설정 예시 (커밋). 실제 config.toml은 gitignore에 추가
├─ requirements.txt            # 런타임: pycaw, comtypes (버전 고정)
├─ requirements-dev.txt        # pytest
├─ pytest.ini                  # markers: windows
├─ .gitattributes              # eol=lf
├─ .gitignore                  # + config.toml
├─ scripts/
│   ├─ py.sh                   # WSL에서 윈도우 python.exe(.venv 우선) 호출 래퍼
│   └─ setup_dev.sh            # venv 생성 + requirements 설치
├─ deskmate/
│   ├─ __init__.py
│   ├─ __main__.py             # CLI 진입점 (서브커맨드는 §4)
│   ├─ models.py               # Sample, AudioSource, Record, IdleSpan, 상수
│   ├─ config.py               # load_config
│   ├─ study.py                # is_study_material
│   ├─ presence.py             # decide_presence
│   ├─ privacy.py              # redact_title
│   ├─ store.py                # SQLite (records/audio/events/state/idle_questions)
│   ├─ control.py              # 일시정지와 공부 모드와 중지 플래그 (store의 state 테이블)
│   ├─ audio.py                # 소리 세션 조회(어댑터) + 필터 순수 함수      ← 신규
│   ├─ recorder.py             # Recorder (틱, 공백 채우기, 실행 루프)
│   ├─ idle_review.py          # 1시간 이상 입력 없음 구간 찾기, 질문, 기록 수정
│   ├─ ask_dialog.py           # tkinter 예/아니오 창 (별도 프로세스)
│   ├─ winapi.py               # 앞 창과 입력 대기, 잠금, 단축키, 단일 실행 (ctypes)
│   ├─ supervisor.py           # 재시작 감독자
│   └─ autostart.py            # 작업 스케줄러 XML 생성, 설치, 제거
└─ tests/
    ├─ conftest.py             # FakeClock, FakeProbe(앞 창+오디오), tmp store, config 팩토리
    ├─ test_config.py  test_study.py  test_presence.py  test_privacy.py
    ├─ test_audio.py                                                          ← 신규
    ├─ test_store.py   test_recorder.py  test_idle_review.py
    ├─ test_control.py test_wipe.py  test_supervisor.py  test_autostart.py
    ├─ test_winapi_pure.py     # 단축키 파싱 등 (플랫폼 무관)
    └─ windows/test_winapi_smoke.py   # @pytest.mark.windows: 앞 창, 입력, 오디오 실제 호출
```

---

## 3. 데이터 모델

**AudioSource** (소리 내는 한 프로그램): `app`(소문자 exe), `title`(`str | None`)

**Sample** (프로브가 한 순간에 읽은 원본, 저장 안 함): `ts`, `app`, `title`, `idle_seconds`(float), `locked`(bool), `audio: tuple[AudioSource, ...]`

**Record** (저장되는 한 틱): `ts`(PK), `app`, `title`(제외 앱이면 None), `presence`, `reason`, `audio: tuple[AudioSource, ...]`

| presence | reason | 뜻 |
|---|---|---|
| `active` | `input` | 최근 3분 안에 입력이 있었음 (분류는 3단계 몫) |
| `reading` | `idle_study` / `hand_study` / `user_confirmed` | 공부 |
| `away` | `lock` / `sleep` / `idle_away` / `user_confirmed` | 자리 비움 |

오디오는 **presence 판단에 쓰지 않는다**(3번은 입력 기준). 다만 전부 저장해 두므로, 입력 없이 넷플릭스를 보던 시간이 1단계에선 `away/idle_away`로 남아도 3단계에서 오디오를 근거로 "휴식"으로 다시 해석할 수 있다.

**SQLite 테이블** (`data/deskmate.db`, WAL, `secure_delete=ON`):

- `records(ts PK, app, title NULL, presence, reason)`
- `audio(ts, app, title NULL, PRIMARY KEY(ts, app))` — 한 틱에 0개 이상 (소리 내는 프로그램 수만큼)
- `events(ts, kind, detail)` — kind: `start` `stop` `pause` `resume` `crash` `wipe`. 공백이 "절전"인지 "기록기 꺼짐"인지 가르는 근거.
- `state(key PK, value)` — `paused`, `hand_study`, `stop_requested`. CLI, 단축키, 기록기가 DB로 신호를 주고받는 유일한 통로.
- `idle_questions(start_ts PK, end_ts, asked_ts, answer)` — 같은 구간을 두 번 묻지 않기 위함.

---

## 4. 테스트가 호출할 함수의 입력과 출력

### 설정 — `config.py`
| 함수 | 입력 | 출력 / 규칙 |
|---|---|---|
| `load_config(path: Path \| None)` | `config.toml` 경로 (없으면 기본값) | `Config` — `interval_sec=5`, `idle_threshold_sec=180`, `long_idle_sec=3600`, `audio_peak_threshold=0.001`, `exclude_apps: tuple[str]`, `study_programs`, `study_title_patterns`, `study_extensions`, `hotkey_pause`, `hotkey_hand_study`, `data_dir`. 문법 오류 → `ConfigError`(키 이름 포함). `data_dir`은 cwd가 아니라 프로젝트 루트 기준. |

### 판단 — 순수 함수 (윈도우 API 없이 테스트)
| 함수 | 입력 | 출력 / 규칙 |
|---|---|---|
| `is_study_material(app, title, cfg)` | 프로그램명, 제목, Config | `bool`. 공부용 프로그램과 제목 패턴과 확장자(`.pdf .pptx` …) 중 하나라도 맞으면 True. |
| `decide_presence(sample, cfg, hand_study)` | `Sample`, `Config`, `bool` | `(presence, reason)`. **우선순위:** ① 잠금 아니고 `idle < 180` → `active/input` ② 공부 모드 → `reading/hand_study` ③ 잠금 → `away/lock` ④ 공부 자료 → `reading/idle_study` ⑤ 그 외 `away/idle_away`. 오디오는 보지 않음. |
| `redact_title(app, title, exclude_apps)` | 프로그램명, 제목, 제외 목록 | `str \| None`. 제외 앱이면 `None`. 대소문자, `.exe` 유무 무시. **앞 창과 오디오 항목 둘 다에 적용.** |

### 소리 — `audio.py`
| 함수 | 입력 | 출력 / 규칙 |
|---|---|---|
| `select_playing(raw_sessions, peak_threshold)` | `list[RawAudioSession(pid, exe, state_active, muted, peak)]` | `list[RawAudioSession]` — 활성(`state_active`), 뮤트 아님, `peak > 임계값`인 것만. 시스템 효과음 세션(pid 0 / SystemSounds) 제외. 순수 함수. |
| `resolve_titles(playing, window_titles_by_pid, window_titles_by_exe)` | 소리 세션들, 창 제목 조회 함수 둘 | `tuple[AudioSource, ...]` (exe 기준 중복 제거, `app` 정렬). 제목: ① 그 PID의 보이는 최상위 창 제목 ② 없으면 **같은 exe의 다른 창** 제목(크롬은 소리 PID에 창이 없음) ③ 읽을 수 없으면 `None`. |
| `AudioProbe.sources()` *(윈도우 전용)* | – | `tuple[AudioSource, ...]`. pycaw로 세션 목록 + 미터 값을 읽어 위 두 함수에 넘김. COM 초기화는 호출하는 스레드에서. 오디오 장치가 없거나 COM 오류 → 빈 튜플 + `crash`가 아닌 `events(kind="audio_error")` 한 줄(반복 시 분당 1회로 제한). |

> 크롬처럼 탭이 많은 프로그램은 창 제목이 "현재 보는 탭"이라 **소리 내는 탭의 제목이 아닐 수 있다.** 읽을 수 없으면 NULL이 정상이고(요구사항 2의 "읽을 수 있으면"), 정확한 탭 판별은 20번(크롬 방문 기록), 선택 기능 몫으로 남긴다.

### 저장소 — `store.py`
| 함수 | 입력 | 출력 / 규칙 |
|---|---|---|
| `Store.open(data_dir)` | 폴더 | `Store` (폴더와 테이블 자동 생성, WAL, busy_timeout) |
| `insert_records(list[Record])` | 행들 | 삽입 수 (`records`와 `audio`를 한 트랜잭션, ts 중복 무시) |
| `records_between(start, end)` | `datetime` 둘 | `list[Record]` (오디오 포함, ts 오름차순) |
| `last_record()` | – | `Record \| None` |
| `update_span(start, end, presence, reason, only_reasons=None)` | 구간, 새 값, 바꿀 reason 제한 | 수정된 행 수 |
| `add_event(ts, kind, detail="")` / `events_between(start,end,kind=None)` | – | – / `list[Event]` |
| `get_state(key, default)` / `set_state(key, value)` | – | `str` / None |
| `wipe_all()` | – | `dict[테이블→삭제 행 수]`. 이어서 체크포인트+`VACUUM`. |
| `close()` | – | – |

### 기록기 — `recorder.py`
| 함수 | 입력 | 출력 / 규칙 |
|---|---|---|
| `Recorder(cfg, store, probe, clock, ask=None)` | `probe.sample() -> Sample`, `clock.now() -> datetime`, `ask(span) -> bool\|None` | 의존성 주입 (가짜 주입이 테스트의 핵심) |
| `tick()` | – | `Record \| None`. 일시정지면 `None`(저장 0). 직전 틱과 `3×interval` 넘게 벌어졌고 같은 실행 안이며 일시정지 구간이 아니면 **절전 공백을 5초 단위로 채움**(공부 모드면 `reading/hand_study`, 아니면 `away/sleep`; 공백 행에 오디오 없음). 꺼져 있던 공백(`start` 이벤트 직전)은 채우지 않음. 이어서 앞 창과 오디오 모두 `redact_title` → `decide_presence` → 저장 → `idle_review`. |
| `run(stop: threading.Event)` | – | 5초마다 `tick()`, `monotonic` 기준 스케줄(누적 오차 없음). 오디오 조회가 느려져도 틱이 밀리지 않게 한 틱의 총 시간이 예산 안인지 측정해 `events`에 경고만 남김. `stop_requested`면 정상 종료, 예외는 `crash` 이벤트(예외 종류+메시지만)로 남기고 비정상 종료 코드. |

### 입력 없는 시간 질문 — `idle_review.py`
| 함수 | 입력 | 출력 / 규칙 |
|---|---|---|
| `find_idle_span(store, now, cfg)` | – | `IdleSpan(start, end) \| None`. 마지막 레코드가 `active`이고 바로 앞에 `lock/sleep/idle_away/idle_study`가 이어진 구간이 있고, 마지막 입력부터 `long_idle_sec`(1시간)을 넘으면 반환 (`idle_*`로 시작하는 구간은 `idle_threshold_sec`를 더해 계산). `hand_study` 구간 제외. 이미 `idle_questions`에 있으면 `None`. |
| `review_return(store, span, answer)` | 구간, `True/False/None` | `True` → 구간 전체 `reading/user_confirmed`, `False` → `away/user_confirmed`, `None`(창 닫음) → 변경 없음. 어느 경우든 `idle_questions`에 기록 → 다시 묻지 않음. 수정 행 수 반환. |
| `ask_dialog.ask_study(span)` | – | 별도 프로세스로 tkinter 창. 종료 코드 0=예, 1=아니오, 2=닫음 → `True/False/None`. **기록 루프를 막지 않도록 워커 스레드에서 호출.** (윈도우 알림 버튼은 6단계.) |

### 제어 — `control.py`
| 함수 | 출력 |
|---|---|
| `set_paused(store, bool, now)` / `is_paused(store)` | `pause`/`resume` 이벤트 기록 / `bool` |
| `set_hand_study(store, bool)` / `is_hand_study(store)` | – / `bool` |
| `request_stop(store)` | 기록기가 다음 틱에 정상 종료 |

### 윈도우 전용 — `winapi.py`
| 함수 | 출력 / 규칙 |
|---|---|
| `foreground_window() -> tuple[str, str]` | `(exe 소문자, 제목)`. 창 없음 → `("","")`. 관리자 권한 창이라 프로세스명을 못 읽으면 `("unknown.exe", 제목)`. |
| `idle_seconds() -> float` | `GetLastInputInfo` (32비트 틱 래핑 처리) |
| `is_locked() -> bool` | 입력 데스크톱을 못 열거나 맨 앞 창이 `LockApp.exe` |
| `parse_hotkey("ctrl+alt+shift+p") -> (int, int)` | (modifier 비트, 가상키). 잘못된 문자열 → `ValueError`. 순수 함수. |
| `HotkeyListener({hotkey: callback}).start()/stop()` | 전용 스레드에서 `RegisterHotKey` + 메시지 루프 |
| `acquire_single_instance(name) -> bool` | 이름 있는 뮤텍스. 둘째 인스턴스는 False (중복 기록 방지). |

### 감독자와 자동 시작
| 함수 | 입력 | 출력 / 규칙 |
|---|---|---|
| `run_supervised(cmd, spawn, sleep, max_backoff=60)` | 실행 명령, 주입 가능한 `spawn`, `sleep` | 코드 0이면 반환. 비정상이면 1,2,4…60초 대기 후 재시작 (자식이 60초 넘게 살았으면 대기 초기화). |
| `build_task_xml(pythonw, project_dir, user)` | 경로, 사용자 | 작업 스케줄러 XML: `LogonTrigger`, `RestartOnFailure`(1분 간격), 배터리와 실행시간 제한 없음, 중복 실행 무시, 창 숨김, 작업 폴더=프로젝트 루트, 실행 `pythonw.exe -m deskmate supervise`. |
| `install_autostart()` / `uninstall_autostart()` / `autostart_status()` | – | `schtasks.exe`로 `DeskMate` 작업 생성, 삭제, 조회. 윈도우 Python으로 실행해야 경로가 윈도우 형식이 된다. |

### CLI — `python.exe -m deskmate <명령>`
`run` (포그라운드 기록), `supervise` (자동 시작이 쓰는 명령), `status` (마지막 5행 + **그 틱의 소리 내는 프로그램**, 일시정지와 공부 모드 상태, 오늘 행 수), `pause` / `resume`, `hand-study on|off`, `stop`, `wipe [--yes]`, `install-autostart` / `uninstall-autostart`

---

## 5. 구현 순서 (각 단계: 테스트 먼저 → 구현 → 통과)

| 단계 | 내용 | 요구사항 |
|---|---|---|
| M0 | 뼈대: `setup_dev.sh`, `py.sh`, pytest, `.gitattributes`, `pycaw` 설치, `python.exe`로 빈 테스트 통과 | – |
| M0.5 | **pycaw 사전 검증(스파이크):** 윈도우에서 소리 세션 목록, peak, 뮤트를 읽는 10줄 스크립트로 Spotify/크롬/무음에서 값이 기대대로 나오는지 확인. 안 되면 §6-1 대안으로 전환 | 2 |
| M1 | `models`, `config`, `store`, `privacy` | 6, 7 |
| M2 | `study`, `presence` | 3, 5 |
| M3 | `audio`(순수 함수), `recorder.tick` + 절전 공백 채우기 | 1, 2, 3 |
| M4 | `control` + 일시정지와 공부 모드 + `wipe` + CLI | 5, 8 |
| M5 | `idle_review` + `ask_dialog` | 4 |
| M6 | `winapi` + `AudioProbe` + `run` 루프, 윈도우 스모크 테스트 | 1, 2, 8 |
| M7 | `supervisor` + `autostart` | 9 |
| M8 | **수동 합격 점검**: 1, 2, 5, 8a, 9를 윈도우에서 직접 확인 (§1 기준) | 전체 |

---

## 6. 계획상 가정과 열린 결정 (승인 시 이대로 진행, 바꾸고 싶으면 알려줄 것)

1. **소리 감지는 `pycaw`(+`comtypes`) 사용을 권장.** 윈도우의 "앱별 오디오 세션"(Core Audio WASAPI) COM API가 필요한데, 표준 라이브러리 `ctypes`만으로 쓰려면 COM 인터페이스 정의를 직접 작성해야 해서 길고 깨지기 쉽다. 이 한 가지만 외부 의존성을 허용하고(나머지는 0개), 대안은 순수 ctypes COM 직접 구현(의존성 0, 구현과 검증 부담 큼). M0.5 스파이크에서 pycaw가 기대대로 동작하는지 먼저 확인한다.
2. **"소리를 내고 있다"의 정의:** 세션이 활성이고, 뮤트가 아니며, 그 순간 출력 피크가 임계값(`audio_peak_threshold`, 기본 0.001)을 넘을 때. 일시정지된 영상과 무음 탭은 제외. 5초에 한 번 샘플이라 곡 사이 무음에 걸리면 한 틱 누락될 수 있다 (분석 단계에서 앞뒤 틱으로 보정).
3. **공부 모드 vs 잠금과 절전.** 3번은 잠금과 절전을 무조건 "자리 비움", 5번은 "끌 때까지 입력이 없어도 공부"라 충돌한다. **공부 모드가 이긴다**로 가정 (직접 켠 선언이고, 종이 필기 중 화면이 잠기는 게 흔한 상황). 반대로 하려면 `decide_presence` 우선순위만 바꾸면 된다.
4. **"공부 자료" 판정은 1단계에서 설정 기반**(프로그램과 제목 패턴과 확장자). 과제 파일 이름 비교는 Canvas가 붙는 2~3단계에서 `known_files` 인자로 추가.
5. **`wipe` 범위:** 1단계에서는 사용 기록 테이블(`records/audio/events/idle_questions`)과 상태. 단, 일시정지 상태는 유지한다. 이후 과제와 계획 같은 파생 데이터가 생기면 범위를 다시 정한다.
6. **자동 시작은 시작 폴더가 아니라 작업 스케줄러** (실패 시 재시작). 크래시 루프 방지로 감독자에 지수 백오프.
7. **다이얼로그는 tkinter 별도 프로세스.** 토스트 알림과 버튼은 6단계에서.
8. **`config.toml`은 개인 설정(제외 앱 이름 등)이라 gitignore**, 커밋은 `config.example.toml`만.
9. 기록기가 꺼져 있던 시간(재부팅과 크래시)은 **채우지 않는다.** 모르는 시간을 `away`로 단정하지 않기 위해서.
10. 오디오 창 제목에도 제외 목록을 적용하므로, 음악 앱을 제외 목록에 넣으면 곡 제목은 저장되지 않는다 (프로그램 이름만 저장).

---

## 7. 이 단계 끝의 확인

- `scripts/py.sh -m pytest` 전부 통과 (윈도우 스모크 포함).
- §1 표의 수동 항목(1, 2, 5, 8a, 9)을 윈도우에서 직접 확인.
- `git status`에 `data/`, `config.toml`, `.venv/`가 없음.

---

## 요구사항 46 계획 — 기록 제외 단어

### Context
config.toml에 적은 단어가 걸리는 순간은 내용을 아예 저장하지 않아야 한다. 지금은 `exclude_apps`(요구사항 7, 창 제목만 지움)뿐이다.
이 절은 계획만이며 구현은 별도 지시 후 시작한다. `config.toml`은 읽지 않는다.

### 일치 규칙
- 대소문자는 무시한다.
- 한글이 없는 단어(영어): 단어 단위. 앞뒤에 영문자와 숫자가 붙어 있지 않아야 한다. 공백, `-`, `.`, `_`, 한글은 경계로 본다.
- 한글이 한 글자라도 든 단어: 포함만 되면 일치.
- 빈 문자열이나 공백뿐인 단어는 무시한다 (모든 기록이 제외되는 것을 막음).

REQUIREMENTS.md 46번 문장은 한글 포함 일치로 이미 고쳤다(커밋 8f2dbfa). 한글 포함 일치는 띄어쓰기 없이 붙여 쓰는 경우를 놓치지 않으려는 사용자 결정(2026-12-02)이다.

### 합격 기준 (테스트는 가짜 단어 `SecretApp`, `비밀일기`만 사용)

| # | 기준 | 테스트 |
|---|---|---|
| A | `SecretApp - Chrome`, `secretapp - chrome`은 제외, `MySecretApplication`은 제외 안 함 | `test_privacy.py` |
| B | `비밀일기를 쓰자`, `내비밀일기장` 둘 다 제외 | `test_privacy.py` |
| C | 프로그램 이름도 같은 규칙: `secretapp.exe` 제외, `mysecretapplication.exe` 제외 안 함 | `test_privacy.py` |
| D | 걸린 틱은 시각만 있는 "기록 제외" 1행: `app=""`, `title=NULL`, `presence=excluded`, `reason=excluded`, 오디오 0행 | `test_recorder.py` |
| E | 앞 창은 깨끗해도 소리 내는 프로그램의 이름과 제목이 걸리면 D와 같다 | `test_recorder.py` |
| F | DB를 닫은 뒤 `.db`/`-wal` 바이트에 걸린 틱의 앱 이름, 창 제목, 곡 제목이 없다. 어느 단어가 걸렸는지도 저장하지 않는다 | `test_store.py` (`db_bytes` 사용) |
| G | 입력 없음, 잠금, 공부 모드 상태에서도 걸리면 D. 이후의 "공부했나요?" 답이 이 행을 바꾸지 않는다 | `test_recorder.py`, `test_idle_review.py` |
| H | `exclude_words`가 없거나 빈 목록이면 기존 동작 그대로. 목록이 아니면 `ConfigError` | `test_config.py`, 기존 테스트 전부 |
| I | `config.example.toml`에는 `exclude_words = ["SecretApp", "비밀일기"]`만 있다 | `test_config.py` |

### 구현
- `deskmate/config.py`: `Config.exclude_words: tuple[str, ...] = ()`. 기존 `_convert`의 tuple 처리를 그대로 쓴다.
- `deskmate/privacy.py`: 순수 함수 `has_excluded_word(text, words) -> bool` 추가. 영어는 `re.escape(word)` 앞뒤에 `(?<![a-z0-9])`, `(?![a-z0-9])`를 붙이고 양쪽을 `casefold`한다.
- `deskmate/models.py`: 상수 `EXCLUDED = "excluded"`.
- `deskmate/recorder.py` `tick()`: `_fill_gap` 다음, `decide_presence` 전에 앞 창 `app`, `title`과 모든 `sample.audio`의 `app`, `title`을 검사한다. 걸리면 `Record(ts, "", None, EXCLUDED, EXCLUDED)`를 저장하고 `_last_ts`를 갱신한 뒤 반환한다. `exclude_apps`보다 우선한다.
- `config.example.toml`: 위 I의 줄과 일치 규칙을 설명하는 주석.
- 스키마 변경은 없다. `idle_review.IDLE_REASONS`에 `excluded`가 없으므로 덮어쓰이지 않는다.
- `status` 출력은 그대로 `excluded/excluded`로 보인다.

순서: 테스트 작성 → 실패 확인 → 구현 → 통과.

### 가정과 한계
- 소리 항목만 걸려도 틱 전체를 제외한다(E). 뒤에서 계속 재생 중이면 그동안의 작업 기록도 남지 않는다.
- 제외 행은 입력 없음 구간을 끊으므로, 그 전후의 "공부했나요?" 질문이 안 뜨거나 구간이 짧아질 수 있다.
- 이미 저장된 과거 기록은 지우지 않는다 (필요하면 `wipe`).
- `events`의 오류 메시지는 이 검사를 거치지 않는다. 구현할 때 창 제목과 프로그램 이름이 섞일 수 있는지 확인하고, 있으면 알린다.
- 설정 변경은 기록기를 다시 시작해야 적용된다.

### 확인
- `scripts/py.sh -m pytest` 전부 통과.
- 실제 `config.toml`이나 `data/`를 읽는 `run`, `status`는 실행하지 않는다. 실기 확인은 사용자가 가짜 단어를 직접 넣고 한다.

---

## DeskMate 2단계 계획 — 과제와 일정 (요구사항 10~13)

### Context
1단계는 사용 기록만 쌓는다. 분류, 계획, 개입에는 "할 일"이 필요하므로, Canvas에서 읽은 과제와 공지와 직접 넣은 일을 같은 DB에 모은다. **14, 15번([선택])은 제외.**

이 절은 계획만이며, 구현은 별도 지시 후, 테스트 작성 → 실패 확인 → 구현 순서로 한다.

원칙
- `.env` 내용은 읽거나 출력하지 않는다. 코드가 실행 중에 `CANVAS_TOKEN`만 읽는다. 개발 중 `config.toml`도 열지 않는다.
- 테스트는 가짜 응답, 가짜 토큰, 가짜 과목명, 임시 `.env`만 쓴다. 실제 LMS에 접속하지 않는다.
- 새 외부 패키지 없음 (`urllib`).
- 학교 주소는 코드와 예시 파일에 넣지 않는다(요구사항 50). 예시는 `https://canvas.example.com`.

### 합격 기준

| # | 기준 | 테스트 |
|---|---|---|
| 10-A | 가짜 응답으로 `sync` 하면 과목, 과제(이름, 마감, 페이지 주소), 제출 여부, 공지(제목, 본문, 게시 시각)가 저장된다 | `test_lms_sync.py` |
| 10-B | `Link: rel="next"`로 나뉜 응답을 끝까지 읽는다 | `test_canvas.py` |
| 10-C | 주소는 `config.toml`의 `lms_url`, 토큰은 `.env`의 `CANVAS_TOKEN`에서만 읽는다. 따옴표, BOM, CRLF 허용. 없으면 키 이름만 알리는 오류 | `test_config.py`, `test_envfile.py` |
| 10-D | 토큰이 DB 바이트, 표준 출력과 오류, 예외 문구에 없다 (401, 네트워크 오류 포함) | `test_canvas.py`, `test_lms_sync.py` |
| 10-E | `lms_url`이 `https`가 아니면 요청 전에 거부. 다른 호스트의 next 링크와 리다이렉트에는 토큰을 보내지 않는다 | `test_canvas.py` |
| 10-F | 다시 `sync` 해도 중복이 없고 바뀐 마감과 제출 상태가 반영된다 | `test_lms_sync.py` |
| 10-G | 한 과목 조회가 실패해도 나머지 과목은 계속 동기화한다. 실패한 과목은 이전 내용이 그대로 남고, 끝에 실패한 과목 이름을 알리며 종료 코드가 0이 아니다 | `test_lms_sync.py` |
| 10-H | 수강 목록에 없는 과목은 `active=0`이 되고 그 과제는 할 일 목록(`--all` 포함)에서 숨는다. 저장 내용은 지우지 않으며, 다시 나타나면 `active=1`. 과목 목록 조회가 실패하면 아무것도 바꾸지 않는다 | `test_lms_sync.py`, `test_todos.py` |
| 10-I | 기본 transport는 리다이렉트를 따라가지 않고 3xx를 그대로 돌려준다 | `test_canvas.py` |
| 10-J | 과목의 `end_at`(없으면 학기 `term.end_at`)이 지났으면 `active=0`이 되고 과제와 공지를 조회하지 않는다. 저장 내용은 지우지 않는다. 종료일 정보가 없으면 수강 중으로 둔다 | `test_lms_sync.py`, `test_canvas.py` |
| 11 | `sync` 전체에서 나간 요청이 모두 GET이고 본문이 없다. 클라이언트에는 메서드를 고르는 인자나 쓰기 함수가 없다 | `test_canvas.py` |
| 12-A | `2026-12-10T14:59:00Z` → `2026-12-10T23:59:00+09:00`. 날짜가 넘어가는 경우 포함. 마감, 제출, 게시, 동기화 시각 모두 `+09:00` | `test_times.py`, `test_lms_sync.py` |
| 12-B | 날짜만 있는 값 `2026-12-10` → 그날 23:59 KST (LMS와 직접 입력 모두) | `test_times.py`, `test_todos.py` |
| 12-C | 마감이 아예 없는 과제는 날짜를 지어내지 않고 "마감 없음"으로 두며 목록 맨 뒤에 둔다 | `test_todos.py` |
| 13-A | 직접 과제와 개인 일정을 추가, 수정, 삭제할 수 있다. LMS 항목은 수정과 삭제를 거부한다 | `test_todos.py` |
| 13-B | LMS 과제와 직접 넣은 일이 **한 목록**에 마감 순으로 나오고, 둘 다 완료 표시와 해제가 된다 | `test_todos.py`, `test_cli_todo.py` |
| 13-C | 제출한 LMS 과제는 자동으로 완료로 보인다 (온라인 제출이 없는 과제는 제외) | `test_todos.py` |
| 13-D | `workflow_state=graded`면 `submitted_at`이 없어도 제출로 저장한다 | `test_lms_sync.py` |
| 13-E | `submission_types`가 `on_paper`, `none`뿐인 과제는 "온라인 제출 없음"으로 표시되고, 채점돼도 직접 표시하기 전에는 완료가 아니다 | `test_todos.py`, `test_cli_todo.py` |
| 13-F | 직접 표시와 해제한 뒤(`changed_ts`) 더 늦은 `submitted_at`이 들어오면 완료로 바뀐다. 제출이 더 먼저면 직접 표시한 값이 `sync` 뒤에도 유지된다 | `test_todos.py`, `test_lms_sync.py` |
| 13-G | LMS에서 없어진 과제는 DB에 남고 "사라짐"으로 표시돼 목록(`--all` 포함)에서 숨는다. 다시 나타나면 표시가 풀리고 완료 표시도 그대로다. 조회에 실패한 과목은 아무것도 "사라짐"이 되지 않는다 | `test_lms_sync.py`, `test_todos.py` |
| 13-H | 마감이 7일 넘게 지난 미완료 항목(직접 넣은 일과 일정 포함)은 기본 목록에서 숨고 `--all`에서만 보인다. 마감 없는 항목은 숨기지 않는다 | `test_todos.py`, `test_cli_todo.py` |
| W-A | `wipe`는 사용 기록만 지운다. 직접 넣은 일, 완료 표시, LMS 내용은 남는다 | `test_wipe.py` |
| W-B | `wipe --all`은 전부 지우고, 지운 제목과 본문이 `.db`/`-wal` 바이트에 남지 않는다. 일시정지 상태는 지금처럼 유지한다 | `test_wipe.py` |

### 설계

#### 파일
| 파일 | 내용 |
|---|---|
| `deskmate/config.py` | `Config.lms_url: str = ""` (기존 `_convert`의 str 처리 사용) |
| `deskmate/envfile.py` (신규) | `load_token(env_path) -> str`. `CANVAS_TOKEN` 줄만 해석 |
| `deskmate/canvas.py` (신규) | `CanvasClient(base_url, token, transport=None)`: `courses()`, `assignments(course_id)`, `announcements(course_ids, start, end)`. 요청 함수는 GET 하나뿐. `transport`가 없으면 모듈의 `default_transport(request) -> (상태, 헤더, 본문)`을 호출 시점에 찾아 쓰며, 이 함수는 리다이렉트를 따라가지 않는다 |
| `deskmate/times.py` (신규) | `parse_due(text) -> datetime \| None`. `Z`, 오프셋은 KST로 변환, 날짜만 있으면 23:59, 오프셋 없는 시각은 KST로 간주 |
| `deskmate/lms_sync.py` (신규) | `sync(client, store, now)`: 응답을 저장 형식으로 바꿔 과목 단위 트랜잭션으로 교체. 실패한 과목은 건너뛰고 계속하며, 실패한 과목 이름 목록을 돌려준다 |
| `deskmate/todos.py` (신규) | `add`, `edit`, `delete`, `set_done`, `list_todos` |
| `deskmate/store.py` | 새 테이블과 접근 함수, `wipe_all(include_todos=False)` |
| `deskmate/__main__.py` | `sync`, `todo ...`, `wipe --all`. 토큰 파일 경로는 `ENV_PATH`. `sync`는 실패한 과목이 있으면 이름을 출력하고 0이 아닌 코드로 끝난다 |
| `config.example.toml` | `lms_url` 예시 |

시각 저장은 기존 `store.to_text` / `from_text`, 시간대는 `models.KST`를 재사용한다.

#### Canvas 요청 (모두 GET, `per_page=100`)
- `/api/v1/courses?enrollment_state=active&include[]=term`
- `/api/v1/courses/:id/assignments?include[]=submission`
- `/api/v1/announcements?context_codes[]=course_<id>&start_date=…&end_date=…` — 기본 조회 기간이 짧으므로 최근 180일을 명시

제출 여부(`submitted`): `workflow_state`가 `graded`이거나, `submitted_at`이 있고 `workflow_state`가 `unsubmitted`가 아니면 제출. 면제(`excused`)는 따로 저장한다.

온라인 제출 없음: `submission_types`의 값이 모두 `on_paper` 또는 `none`.

#### 데이터
- `courses(id, name, active)` — `sync` 때 수강 목록에 없거나 종료일이 지난 과목은 `active=0`
- `assignments(id, course_id, name, due_at NULL, url, submitted, excused, submitted_at NULL, graded_at NULL, online, gone)`
- `announcements(id, course_id, title, message, posted_at)`
- `tasks(id AUTOINCREMENT, kind 'task'|'event', title, due_at NULL, course NULL)` — 직접 넣은 일
- `todo_done(key PK, done, changed_ts)` — key는 `lms:<과제id>` / `my:<id>`
- `lms_state(key, value)` — 마지막 동기화 시각 (`state`와 분리해 기본 `wipe`에 지워지지 않게)

완료 값은 위에서부터 먼저 맞는 규칙을 쓴다.
1. 온라인 제출이 있는 과제가 제출 상태이고 `submitted_at > changed_ts` → 완료 (LMS를 따름)
2. `todo_done`이 있으면 그 값
3. 온라인 제출 없음 → 미완료
4. 그 외 `submitted or excused`

`submitted`는 완료 값과 따로 둔다(36번은 이 값을 써야 한다). `submitted_at`이 없는 `graded`는 비교할 때 `graded_at`을 대신 쓴다. 직접 넣은 일을 삭제하면 완료 표시도 지우고, id는 재사용하지 않는다.

사라진 과제: 과목의 과제 목록을 끝까지 받은 경우에만, 응답에 없는 과제를 `gone=1`로 표시한다. 지우지 않는다.

LMS에는 아무것도 쓰지 않으므로 완료 표시는 DeskMate 안에만 남는다.

#### CLI
```
python.exe -m deskmate sync
python.exe -m deskmate todo list [--all]          # 기본은 안 끝났고 마감이 7일 넘게 지나지 않은 것만
python.exe -m deskmate todo add "제목" [--due "2026-12-10" | "2026-12-10 15:00"] [--event] [--course 이름]
python.exe -m deskmate todo edit my:3 [--title …] [--due … | --no-due]
python.exe -m deskmate todo delete my:3
python.exe -m deskmate todo done lms:123          # 해제는 undo
python.exe -m deskmate wipe [--all] [--yes]
```
`wipe --all`의 확인 문구에는 직접 넣은 일과 완료 표시가 복구되지 않는다고 적는다.

### 순서
1. `times`, `config.lms_url`, `envfile` (12, 10)
2. `store` 새 테이블, `wipe` / `wipe --all` (W)
3. `todos`와 CLI (13)
4. `canvas` (10, 11)
5. `lms_sync`와 `sync` 명령 (10, 12)

각 단계는 테스트 먼저.

### 가정과 범위 밖
- 온라인 제출 없는 과제가 `graded`가 되면 `submitted`는 참이지만 완료는 직접 표시해야 한다 (1번 요청의 두 규칙이 겹치는 경우).
- `graded_at` 대체는 `submitted_at`이 없는 채점 과제에도 "LMS를 따라감"을 적용하기 위한 것이다.
- 미제출로 0점 채점된 과제도 `graded`라서 제출(완료)로 보인다. 다시 해야 하면 `todo undo`로 해제한다.
- 화면의 체크리스트와 "시작" 버튼(39번)은 나중 단계. 지금은 CLI.
- `sync`는 수동 실행. 자동 주기 동기화는 계획과 개입 단계에서 정한다.
- 종료일은 과목 `end_at`이 학기 `end_at`보다 우선한다. 해석할 수 없는 값은 정보 없음으로 본다.
- 대상은 현재 수강 중인 과목. 목록에서 빠지거나 끝난 과목(`active=0`)의 저장 내용은 지우지 않고 할 일 목록에서만 숨긴다.
- 기록 제외 단어(46번)는 사용 기록용이라 LMS 내용과 직접 넣은 일에는 적용하지 않는다.
- 개인 일정도 같은 목록에 넣고 완료 표시를 할 수 있다.
- 커밋 전 자동 검사(45번)는 이번 범위 아님. `.env`, `config.toml`, `data/`는 이미 gitignore.

### 확인
- `scripts/py.sh -m pytest` 전부 통과 (기존 테스트 포함). 테스트에서 실제 네트워크 연결을 시도하면 실패하게 막는다.
- 실제 LMS 확인은 사용자가 직접 한다: `config.toml`에 `lms_url = "<학교 LMS 주소>"` 한 줄을 넣고(`.env`의 토큰은 그대로), `sync` 후 `todo list`를 웹의 LMS와 비교.

---

## DeskMate 3단계 계획 — 활동 해석(규칙), 작업 환경, 시작 버튼, 이어하기 (16, 20, 21, 51)

### Context
1단계는 사용 기록, 2단계는 할 일을 쌓는다. 3단계는 둘을 이어 "이 시간에 무슨 일을 했는지" 정하고, 그 일의 창을 다시 열어 주며, 합격 기준 2번(43번의 "작업 환경 열기")을 나중에 계산할 기록을 남긴다.

이 절은 계획만이며, 구현은 별도 지시 후, 테스트 작성 → 실패 확인 → 구현 순서.

범위 밖: LLM(19), 작업 동반 표시(17), 되묻기와 정정(18), 관리 정도(49), 알림 버튼(33), 크롬 방문 기록(22), 평가 스크립트(43), 화면 디자인(39).

### 결정
1. **"시작"은 분류 근거가 된다.** 아래 "시작 이후" 규칙을 따른다.
2. **작업 동반(임시 규칙):** 17번이 없으므로 "그 과제 시간의 20% 이상 소리를 낸 프로그램"만 기억한다. 소리 없는 게임과 사이트는 빠진다.
3. **사이트는 주소까지 못 연다.** 브라우저는 프로그램만 켠다. 닫은 탭은 되살리지 못한다.
4. **알림 수락은 두 번 클릭:** 윈도우 알림 클릭 → 로컬 페이지 → "다시 열기". 항상 묻기만 한다.
5. **열린 창 목록을 새로 기록한다.** 뒤에 있는 창 제목도 `data/`에 남는다.
6. **"필요 없던 창" 비교:** 두 방식 모두 "10분 안에 한 번도 앞에 안 둔 창"을 계산하고, 우리 방식은 "1분 안에 닫음"도 센다. 작업 동반 프로그램은 앞에 둘 일이 없으므로 두 방식 모두 "필요 없던 것" 계산에서 뺀다.

### 규칙

#### 분류 (16)
틱마다 위에서부터 먼저 맞는 것. 비교 대상은 맨 앞 창 제목(파일 이름 포함). 대소문자, 공백, 기호는 무시한다. "시작한 일"은 "시작"을 눌러 아직 유지 중인 할 일이다.

| 순서 | 조건 | 분류 | 시작한 일 |
|---|---|---|---|
| 1 | `excluded` | 분류하지 않음 | 그대로 |
| 2 | `away` | 자리 비움 | 10분 넘게 이어지면 끝 |
| 3 | 할 일 이름이 제목에 분명히 있음 | 그 할 일 | 다른 할 일이면 끝 |
| 4 | 시작한 일이 있고, 맨 앞 창의 제목과 프로그램 이름이 `rest_words`에 걸림 | 휴식 | 10분 넘게 이어지면 끝 |
| 5 | 시작한 일이 있음 (그 밖의 모든 창: 브라우저 자료 조사, 구글 문서 등) | **시작한 일** | 유지 |
| 6 | 파일 이름이 한 할 일에만 연결돼 있음 | 그 할 일 | (시작한 일 없음) |
| 7 | 과목명, `reading`, `is_study_material` | 공부 | (시작한 일 없음) |
| 8 | 그 외 | 휴식 | (시작한 일 없음) |

- "분명히": 정규화한 할 일 이름이 제목에 그대로 있음. 4자 미만이거나 흔한 이름("과제1" 등)은 과목명도 있어야 한다. 여럿이면 과목명이 맞는 것, 그다음 긴 이름. 시작한 일이 후보에 있으면 그것을 유지하고, 그 외에 가릴 수 없으면 3번은 건너뛴다.

#### "시작" 이후
- 휴식과 자리 비움 틱은 **그대로 휴식과 자리 비움으로 기록**한다. 10분 이하면 시작한 일이 유지되고 돌아오면 다시 그 일이다. 둘이 섞여 이어져도 합쳐서 센다.
- `rest_words`는 시작한 일이 있을 때만 쓴다. 일치 방식은 46번과 같고(`privacy.has_excluded_word` 재사용: 대소문자 무시, 영어는 단어 단위, 한글은 포함), 3번이 먼저다. 시작한 일이 없으면 6~8번 그대로다.
- `config.toml`에 안 적으면 기본값 `["넷플릭스", "netflix", "LeagueClient.exe", "League of Legends.exe"]`를 쓴다. `config.example.toml`에도 같은 목록을 예시로 넣고, 적으면 기본값을 대신한다.
- 끝나는 때: 휴식(4번), 자리 비움 10분 초과, 3번으로 다른 할 일, 다른 일의 "시작"(그 일로 교체), 그 일의 완료와 삭제, 일시정지나 기록기 꺼짐 10분 초과.
- 3번으로 다른 할 일에 넘어가면 시작한 일은 끝나고 새 일에 이어 붙지 않는다.
- **파일 연결:** 시작한 일로 분류된 틱에 **맨 앞에 온** 파일만 그 일에 연결한다(한 번이면 충분). 뒤에 열려 있기만 한 파일, 휴식과 자리 비움 틱의 파일은 연결하지 않는다. 파일 이름에 다른 할 일 이름이 있으면 연결하지 않는다.
- 연결된 파일은 6번(다음부터 "시작" 없이도 분류)과 작업 환경(20)에 쓴다. 두 일 이상에 연결된 파일은 6번에 쓰지 않는다.
- 시작한 일은 DB에 저장해 기록기를 다시 시작해도 이어진다.
- `activity`에 어떤 규칙으로 정했는지 남긴다. 43번의 "규칙만" 비교에서 "시작"의 영향을 가려낼 수 있다.

#### 열린 창과 "항목"
- 5초마다 보이는 최상위 창의 프로그램, 실행 파일 경로, 제목을 읽는다.
- 항목 = 파일(제목에서 파일 이름을 찾은 경우) 또는 프로그램. 비교와 측정은 모두 항목 단위.
- 7번(제외 앱)은 제목과 파일을 저장하지 않는다. 46번에 걸린 **뒤쪽 창은 그 창만 버린다**(틱 전체 제외는 지금 규칙 그대로). 파일 경로에도 46번을 적용한다.
- 일시정지와 제외 틱에는 갱신하지 않으며, 이를 "창을 닫음"으로 보지 않는다.
- 파일 경로는 윈도우 "최근 파일"(`%APPDATA%\Microsoft\Windows\Recent`)에서 이름으로 찾고, 본 시점에 저장한다. 확장자가 제목에 없으면 이름 부분으로 비교한다. `.lnk`는 `Shell.Application`으로 읽는다 (`WScript.Shell`은 `✓`, `é`, 일부 한자가 든 경로에서 오류).
- 최근 항목에 없거나 가리키는 파일이 없으면 `search_folders`(기본값: 문서, 다운로드, 바탕 화면) 안을 하위 폴더까지 이름으로 찾는다. 같은 이름이면 가장 최근에 고친 것. 숨김 폴더는 건너뛴다. `[]`이면 찾지 않는다. 같은 이름은 기록기가 도는 동안 한 번만 찾는다(못 찾은 경우 포함).
- 폴더에서 찾은 경로에도 46번을 적용한다. 찾은 파일 하나의 경로만 저장하고 폴더 목록은 저장하지 않는다.

#### 작업 환경 (20, 21)
- 파일: "시작" 이후 연결된 파일 + 그 과제로 분류된 틱에 맨 앞에 온 파일. 뒤에 있기만 한 파일은 넣지 않는다
- 프로그램: 결정 2의 작업 동반
- LMS 과제면 과제 페이지(`assignments.url`, `lms_url`과 같은 호스트의 https만)
- 여는 대상: 이미 열린 항목은 건너뜀. 문서, 이미지, 영상 확장자만 열고 실행 파일과 스크립트는 열지 않음. 없는 파일은 "실패"로 남기고 계속.

#### 이어하기 (51)
- 조건: 한 할 일을 5분 이상 한 뒤, 휴식과 자리 비움이 5분 이상 이어졌다가 돌아옴
- "돌아옴": 자리 비움 뒤 첫 입력. 휴식 뒤에는 같은 할 일(또는 같은 과목 공부)이 앞에 옴
- 대상: 직전 작업 때 열려 있었고 지금 닫힌 파일과 작업 동반 프로그램
- 대상이 없거나, 완료와 제출한 일(36번)이면 묻지 않음. 한 번의 휴식에 한 번만
- 알림: "아까 하던 ○○ 이어서 할까요?"
- 수락("다시 열기")하면 그 할 일을 "시작"한 것과 같다 (시작한 일로 설정). 열기 기록의 `source`는 `resume`으로 남긴다.
- 윈도우 알림이 꺼져 있으면(전체 또는 알림을 보내는 앱) 알림 호출은 오류 없이 끝난다. 레지스트리 설정을 읽어 알아채고 `status`에 경고를 띄운다. 방해 금지 모드는 알아채지 못한다.

### 합격 기준
"자동"은 pytest(가짜 창과 가짜 최근 파일과 가짜 실행기), "수동"은 윈도우에서 직접.

| # | 기준 | 테스트 |
|---|---|---|
| 16-A | 위 분류 표 1~8을 표 기반으로 모두 통과. 가짜 과목과 과제 이름만 사용 | `test_classify.py` |
| 16-D | "시작" 뒤에는 `report.docx`, 브라우저 검색 창, 구글 문서, 코드 편집기가 모두 그 할 일이다. "시작"이 없으면 지금 규칙대로(공부 또는 휴식) | `test_classify.py` |
| 16-I | "시작" 뒤 제목이나 프로그램 이름이 `rest_words`에 걸리면(`넷플릭스`, `Netflix - Chrome`, `LeagueClient.exe`) 휴식이고, `netflixclone`은 안 걸린다. 10분 넘게 이어지면 끝. 할 일 이름이 분명히 든 제목은 3번이 먼저다. "시작"이 없으면 `rest_words`는 결과를 바꾸지 않는다 | `test_classify.py`, `test_session.py` |
| 16-J | `rest_words`를 안 적으면 기본값, 적으면 그 목록, 목록이 아니면 `ConfigError`. `config.example.toml`의 목록은 기본값과 같다 | `test_config.py` |
| 16-E | 휴식과 자리 비움(섞인 것 포함) 10분까지는 돌아오면 그 할 일, 10분 5초면 아니다. 그 틱들 자체는 휴식과 자리 비움이다 | `test_session.py` |
| 16-F | 다른 할 일 이름이 제목에 나오면 그쪽으로 분류되고 시작한 일은 끝나, 이후 `report.docx`는 처음 일로 돌아가지 않는다. 짧은 이름만 나오고 과목명이 없으면 바뀌지 않는다 | `test_session.py` |
| 16-G | 다른 일의 "시작", 완료와 삭제, 10분 넘는 일시정지와 꺼짐에 끝난다. 기록기를 다시 만들어도(10분 안) 유지된다 | `test_session.py` |
| 16-H | 유지 중 한 번이라도 맨 앞에 온 파일은 연결돼, 나중에 "시작" 없이도 그 할 일로 분류된다. 내내 뒤에만 있던 파일, 휴식 틱에만 앞에 온 파일, 다른 할 일 이름이 든 파일은 연결 안 됨. 두 일에 연결되면 6번에 안 씀 | `test_session.py` |
| 16-B | 틱마다 분류가 저장되고, "공부했나요?" 답으로 기록이 바뀌면 분류도 같이 바뀐다 | `test_recorder.py`, `test_idle_review.py` |
| 16-C | 네트워크, LLM 호출 없이 동작 | 기존 `no_network` |
| 20-A | 과제 틱에 맨 앞에 온 파일과, 과제 시간의 20% 이상 소리 낸 프로그램만 그 과제 환경에 들어간다. 뒤에만 있던 파일과 다른 과제 것은 안 섞인다 | `test_environment.py` |
| 20-E | "시작" 이후 맨 앞에 한 번만 온 파일도 그 일의 환경에 들어가 다음 "시작"에 열리고, 뒤에만 있던 파일은 안 열린다 | `test_environment.py`, `test_launcher.py` |
| 20-B | 파일 이름이 최근 파일 목록의 경로로 연결된다. 같은 이름이면 가장 최근 것. 못 찾으면 목록에는 남고 열기에서만 빠진다 | `test_recent_files.py` |
| 20-F | 최근 항목에 없는 파일은 `search_folders` 안에서 찾는다(하위 폴더 포함, 같은 이름이면 가장 최근 것). 최근 항목이 먼저다. 없는 폴더는 건너뛰고, 같은 이름을 틱마다 다시 찾지 않는다 | `test_recent_files.py` |
| 20-G | 유니코드(`✓`, `é`, 한자, 한글) 경로의 `.lnk`를 읽는다 (윈도우에서만) | `test_recent_files.py` |
| 20-H | `search_folders`를 안 적으면 문서, 다운로드, 바탕 화면, 적으면 그 목록, 목록이 아니면 `ConfigError` | `test_config.py` |
| 20-C | 제외 앱의 제목, 제외 단어가 걸린 창과 경로는 `.db`/`-wal` 바이트에 없다 | `test_store.py` |
| 20-D | `wipe`가 새 기록 테이블을 모두 지운다(사용 기록 취급) | `test_wipe.py` |
| 21-A | "시작" 한 번에 파일, LMS 페이지, 작업 동반 프로그램이 각 1번씩 열린다. 열린 것은 다시 안 연다 | `test_launcher.py` |
| 21-B | 실행 파일, 스크립트, 다른 호스트 URL은 안 연다. 하나가 실패해도 나머지는 연다 | `test_launcher.py` |
| 21-C | 페이지에 안 끝난 할 일 목록과 줄마다 "시작" 버튼이 있다. 제목은 HTML 이스케이프 | `test_web.py` |
| 21-D | 127.0.0.1에만 열린다. 토큰 없는 POST, GET, 다른 `Host`로는 아무것도 안 열린다. 요청으로 경로, URL을 받지 않고 할 일 key만 받는다 | `test_web.py` |
| 51-A | 조건을 만족하면 알림 콜백이 정확히 1번. 4분 휴식, 완료한 일, 닫힌 창 없음, 일시정지에는 0번 | `test_resume.py` |
| 51-B | 수락하면 닫힌 것만 연다. 수락 안 하면 아무것도 안 연다 | `test_resume.py`, `test_web.py` |
| 51-D | 수락하면 그 할 일이 시작한 일이 되어, 이후 상관없는 이름의 창도 그 일이다. 수락 전에는 아니다 | `test_resume.py` |
| 51-C | 알림 설정이 꺼져 있으면 알아채고 `status`에 경고가 나온다. 켜져 있으면 안 나온다 | `test_notify.py` |
| M-A | "시작"마다 시각, 할 일, 이미 열려 있던 항목, 우리가 연 항목(성공/실패), "다 다시 열기"였다면 열렸을 항목이 저장된다 | `test_launch_log.py` |
| M-B | 저장된 기록만으로 ① 10분 안에 직접 더 연 항목 ② 1분 안에 닫은 항목 ③ "다시 열기" 방식의 빠뜨린 것과 필요 없던 것이 계산된다. 우리가 연 것과 원래 열려 있던 것은 ①에서 뺀다. 작업 동반 프로그램은 두 방식의 "필요 없던 것"에서 뺀다 | `test_launch_log.py` |
| M-C | 10분 안에 일시정지와 기록기 중지가 있으면 "불완전"으로 표시한다 | `test_launch_log.py` |
| 수동 | 가짜 과제로 문서 2개+음악을 켜고 5분 작업 → 모두 닫기 → "시작"으로 다시 열림. 5분 자리 비움 뒤 돌아오면 알림 → 클릭 → "다시 열기" | – |

"지난번"은 누르기 전 그 과제의 마지막 작업 구간(30분 넘게 끊기면 다른 구간)이고, 그때 열려 있던 항목 전부다. 누르는 시점에 저장한다.

### 구현

| 파일 | 내용 |
|---|---|
| `session.py` (신규) | 시작한 일의 유지와 종료, 파일 연결. 순수 판단 + `state` 저장 |
| `classify.py` (신규) | 순수 함수. `todos.list_todos(store, include_done=True)`의 이름과 과목 사용 |
| `windows.py` (신규) | 창 → 항목 변환, 열림과 닫힘 추적(순수). 제외는 `privacy.redact_title`, `privacy.has_excluded_word` 재사용 |
| `recent_files.py` (신규) | `.lnk` → 경로 (`comtypes`의 `Shell.Application`), `search_folders` 검색, 이름 매칭은 순수 함수 |
| `environment.py` (신규) | 과제별 환경, "지난번 전부" 목록 계산 |
| `launcher.py` (신규) | 열기(`os.startfile`, 주입 가능)와 열기 기록. "시작"과 이어하기가 함께 씀 |
| `resume.py` (신규) | 이어하기 조건 판단 |
| `notify.py` (신규) | PowerShell로 윈도우 알림 하나. 클릭하면 로컬 주소 열기. 제목은 명령 문자열에 끼워 넣지 않고 환경 변수로 전달. 알림이 꺼졌는지 레지스트리로 확인 |
| `web.py` (신규) | 표준 라이브러리 `http.server`, 스타일 없는 페이지 |
| `launch_metrics.py` (신규) | M-B 계산 함수 (43번 평가 스크립트가 나중에 사용) |
| `winapi.py` | `window_titles()`의 `EnumWindows` 방식을 확장해 창 목록+exe 전체 경로. 도구 창과 숨은(cloaked) 창, 셸, DeskMate 페이지는 제외 |
| `models.py`, `recorder.py` | `Sample.windows` 추가, 틱에서 분류와 창 추적과 이어하기 호출 |
| `store.py` | 새 테이블(아래). `TABLES`에 추가해 `wipe` 대상 |
| `__main__.py` | `run`이 웹 서버 스레드도 띄움. `status`에 현재 분류와 페이지 주소, 알림이 꺼져 있으면 경고 |
| `config.py`, `config.example.toml` | `web_port = 8765`, `rest_words`, `search_folders` (기존 `_convert`의 tuple 처리) |

새 테이블
- `activity(ts, category, todo_key, rule)`
- `task_files(todo_key, name, linked_ts)`
- `window_spans(id, app, exe_path, title, file_name, first_ts, last_ts, closed)`
- `files(name, path, seen_ts)`
- `launches(id, ts, source 'start'|'resume', todo_key)`
- `launch_items(launch_id, set 'ours'|'already_open'|'all_previous', kind, item, result)`
- `resume_offers(break_start, todo_key, asked_ts, accepted_ts)`

`resume`로 연 것도 `launches`에 남으므로 43번의 이어하기 지표에도 쓸 수 있다.

### 순서 (각 단계 테스트 먼저)
0. 윈도우 사전 확인: 알림 클릭으로 주소 열기, `.lnk` 읽기, 창 목록 걸러내기. 안 되면 구현 전에 알린다.
1. `classify`, `session` + 저장 (16)
2. 창 추적, 최근 파일, 환경 (20)
3. `launcher`, 열기 기록, `launch_metrics` (21, 측정)
4. `web` (21)
5. `resume`, `notify` (51)

### 한계
- **사이트 주소는 다음 단계:** 22번(크롬 방문 기록으로 주소를 기억해 함께 열기)은 3단계가 끝난 바로 다음 단계로 한다. 그전까지 브라우저는 프로그램만 켠다.
- **22번은 웨일도:** 크롬 방문 기록뿐 아니라 웨일 방문 기록도 읽어야 한다.
- `search_folders` 밖에 있고 최근 항목에도 없는 파일은 경로를 못 찾는다. 같은 이름의 파일이 여럿이면 다른 파일을 고를 수 있다.
- "시작" 뒤에는 `rest_words`에 없는 창이 전부 그 일이 된다. 목록에 없는 유튜브, SNS, 게임을 해도 과제 시간으로 잡히고, 10분 종료도 걸리지 않는다. 목록은 `config.toml`에서 늘린다(기록기 재시작 필요).
- 한 번이라도 맨 앞에 온 파일은 잠깐 확인한 상관없는 파일이어도 연결된다. 반대로 뒤에 띄워 두고 보기만 한 자료는 연결되지 않는다. 연결을 지우는 화면은 아직 없다(`wipe`로만).
- 기억은 3단계 설치 뒤 기록부터 쌓인다. 이전 기록에는 열린 창 목록이 없다.
- 탭 방식 프로그램은 현재 탭의 파일만 보인다.
- 휴식 뒤에 과제 창을 전부 닫아 아무것도 앞에 안 오면 "돌아옴"을 알 수 없다(자리 비움 뒤에는 해당 없음).
- 5초 간격이라 시각 측정 오차는 약 5초.

### 확인
- `scripts/py.sh -m pytest` 전부 통과.
- 개발 중 `config.toml`, `.env`, `data/`는 읽지 않는다. 수동 확인은 사용자가 기록기를 다시 시작한 뒤 직접 한다.

---

## DeskMate 4단계 계획 — 웹 주소 기억과 다시 열기 (22)

### Context
3단계의 "시작"과 이어하기는 파일, LMS 페이지, 작업 동반 프로그램만 연다. 브라우저는 프로그램만 켜진다. 4단계는 "시작"한 일 동안 본 웨일과 크롬 탭의 주소를 그 할 일에 연결해 파일처럼 다시 연다.

이 절은 계획만이며, 구현은 별도 지시 후, 테스트 작성 → 실패 확인 → 구현 순서.

REQUIREMENTS.md 22번은 [필수]로 바꾸고 웨일 방문 기록을 넣어 고쳤다.

### 결정
1. **소리 내는 탭:** 윈도우 미디어 정보(재생 중인 제목)를 먼저 쓴다. 그 브라우저의 미디어 정보가 없으면(웨일 미지원, 패키지 없음, 오류) 자동으로 창 제목 방식으로 넘어간다. 브라우저마다 따로 판단한다.
2. **여는 범위 (확정):** 마지막 작업 구간(30분 넘게 끊기면 다른 구간)에서 합쳐 1분 이상 앞에 둔 탭을 오래 본 순으로 최대 5개, 1분 이상 소리 낸 탭 1개를 더한다.
3. **"시작한 일 동안":** 탭을 **본 시각** 기준이다. 시작 전에 열어 둔 플레이리스트도 시작 뒤에 보거나 들리면 저장한다. 휴식과 자리 비움과 제외 틱의 탭과 시작 없이 분류된 탭은 저장하지 않는다.
4. **원래 브라우저로 연다:** 웨일에서 본 주소는 웨일로 연다. 실행 파일 경로를 모르면 기본 브라우저.

### 설계

#### 탭 관찰 (`recorder.py`)
- 분류 결과의 `todo_key`가 `session.current(store)`와 같은 틱에만 남긴다.
  - `front`: 맨 앞 창이 `chrome.exe`, `whale.exe`면 그 창 제목.
  - `sound`: 소리 내는 브라우저의 재생 제목. 미디어 정보가 없으면 `AudioSource.title`(창 제목).
- 새 테이블 `web_tabs(id, todo_key, app, title, kind, first_ts, last_ts, ticks, url, tries)`. 끊김 없이 이어지면 한 행을 늘린다. `store.TABLES`에 넣어 `wipe` 대상.
- 제외 앱(`exclude_apps`)인 브라우저는 제목이 없으므로 주소도 없다.

#### 미디어 정보 (`media.py` 신규)
- `winrt-Windows.Media.Control`로 "재생 중"인 세션의 (브라우저, 제목)을 읽는다. 버전은 `requirements.txt`에 고정.
- import는 함수 안에서 한다. 별도 스레드에서 시간 제한을 두고 읽는다(멈춤 방지, comtypes와 COM 초기화 분리). 모든 예외는 빈 결과와 `events(media_error, 예외 종류만)`.
- 상태를 `state`에 남기고 `status`가 보여준다.
  - 패키지 없음과 오류: `미디어 정보 사용 불가 (창 제목 사용)`
  - 브라우저가 1분 이상 소리를 내는데 세션이 없음: 같은 문구에 브라우저 이름. 나오기 시작하면 지운다.
- `Sample.media` 추가. `Recorder._is_excluded`가 재생 제목도 검사한다(46: 걸리면 틱 전체 제외).

#### 방문 기록 읽기 (`history.py` 신규)
- 위치: `%LOCALAPPDATA%\Google\Chrome\User Data\*\History`, `%LOCALAPPDATA%\Naver\Naver Whale\User Data\*\History`. 설정 키 `browser_history_dirs`로 바꿀 수 있고 `[]`면 읽지 않는다.
- `History`(있으면 `-wal`도)를 `tempfile.mkdtemp(prefix="deskmate-history-")`에 복사 → `mode=ro`로 열기 → 연결 닫기 → `finally`에서 폴더 삭제. 강제 종료로 남은 폴더는 기록기 시작 때 지운다.
- 복사나 읽기가 실패하면 주소 없이 넘어간다.
- 찾는 제목만 조회한다. 다른 방문 기록은 저장하지 않는다.
- 제목 맞추기(순수 함수): 창 제목 끝의 브라우저 이름과 앞의 `(3) ` 알림 수를 뗀 뒤 `urls.title`과 같아야 한다. 재생 제목은 `제목` 또는 `제목 - YouTube`.
- 시각: 마지막으로 본 시각 +60초 이전의 가장 최근 방문. 처음 본 시각보다 24시간 넘게 앞선 방문은 쓰지 않는다. (`visit_time`은 1601년 UTC 기준 마이크로초 → KST)
- 언제: 주소 없는 행이 있을 때 최대 60초에 한 번, 틱을 막지 않게 워커 스레드에서. "시작"을 누를 때도 열기 전에 한 번. 3번 못 찾으면 그만둔다.
- 46번: 주소(퍼센트 인코딩을 푼 것 포함), 탭 제목, 기록의 페이지 제목 중 하나라도 걸리면 저장하지 않고 `web_tabs` 행도 지운다. `privacy.has_excluded_word` 재사용.
- `http`/`https`만 저장한다.
- DeskMate 자체 주소(호스트가 `127.0.0.1`, `localhost`, 포트 무관)는 저장하지 않고 `web_tabs` 행을 지운다.
- **저장 전 민감한 값 지우기** (`history.py`의 순수 함수 `clean_url`):
  - `#` 부분은 전부 지운다.
  - 쿼리 항목은 이름(퍼센트 인코딩을 풀고 대소문자 무시)에 `token`, `access_token`, `code`, `key`, `sig`, `signature`, `auth`, `session`, `sid`, `password`, `state`, `ticket` 중 하나가 **포함되면** 이름과 값을 지운다. 남는 항목의 순서와 표기는 그대로 둔다.
  - `아이디:비밀번호@` 형태의 앞부분도 지운다(요청 목록 외에 추가).
  - 46번 검사는 지우기 **전** 주소에 한다.
  - `web_tabs`, `launch_items`에는 지운 주소만 저장하고, 비교, 측정, 다시 열기도 모두 지운 주소를 쓴다. 원래 주소는 어디에도 남기지 않는다.

#### 작업 환경과 열기
- `environment.py`: `Environment.web`에 결정 2의 주소. 항목은 `("web", 주소)`로 LMS의 `("url", …)`와 구분. LMS 주소와 같으면 뺀다. 주소는 이미 `clean_url`을 거친 값이다. YouTube는 `v`, `list`만 남기고, 같은 `list`는 최근 것 하나만. `last_session`에 그 구간의 주소 전부를 넣는다.
- `launcher.py`: 열 때 다시 검사한다. `http`/`https`, 호스트 있음, 공백, 따옴표, 제어 문자 없음, 제외 단어 없음. `os.startfile(브라우저 exe, arguments=주소)`. `_safe_url`(LMS)은 그대로.
- 주소를 열 브라우저는 작업 동반 프로그램으로 따로 켜지 않는다. 그 브라우저로 열 주소가 하나도 없을 때만 프로그램을 켠다. 측정에서는 따로 켜지 않아도 작업 동반으로 본다.
- 이미 열림: 브라우저 창 제목이 저장한 탭 제목과 같거나 그 제목이 재생 중이면 건너뛴다. 재생 제목은 `launcher.launch(..., playing=MediaSession 목록)`으로 받고, `web.App(..., playing=)`이 "시작" 때 읽어 넘긴다. 이어하기는 브라우저가 닫힌 경우만 주소를 열므로 받지 않는다.
- `resume.py`(51): 그 브라우저의 창이 **하나도 없을 때만** 주소를 "닫힘"으로 본다. 뒤 탭은 볼 수 없어 열린 탭이 중복으로 열리는 것을 막는다.
- `web.py`: `App`에 주소 찾기 함수를 주입받아 `/start`, `/resume` 전에 부른다. 요청으로는 지금처럼 할 일 key만 받는다.

#### 측정 (합격 기준 2번, `launch_metrics.py`)
| 항목 | 주소의 규칙 |
|---|---|
| 기록 (M-A) | `launch_items`에 `web` 항목을 `ours`(ok/failed), `already_open`, `all_previous`로 저장. 소리 탭은 `companion` |
| 직접 더 연 것 | 10분 안에 합쳐 1분 이상 앞에 둔 주소 중 우리가 열지도, 이미 열려 있지도 않은 것. 검색 중 스친 페이지는 세지 않는다 |
| 필요 없던 것 | 10분 안에 한 번도 앞에 안 온 주소. 소리 탭은 두 방식 모두에서 뺀다 |
| 1분 안에 닫음 | 탭 닫힘은 알 수 없다. 우리가 연 브라우저의 창이 1분 안에 모두 닫힌 경우만 센다 |
| 불완전 (M-C) | 기존 조건에 더해, 10분 안의 탭 중 주소를 못 찾은 것이 있으면 `web_unresolved`로 개수를 따로 표시 |

우리가 주소를 열어 뜬 브라우저는 "직접 더 연 것"에서 뺀다(기존 규칙을 `web`에도).

### 합격 기준
테스트는 임시 폴더의 가짜 방문 기록 DB, 가짜 미디어 정보, 가짜 실행기만 쓴다.

| # | 기준 | 테스트 |
|---|---|---|
| 22-A | "시작" 중 앞에 온 웨일과 크롬 탭만 연결된다. 시작 전, 휴식, 자리 비움, 일시정지 탭은 없다 | `test_web_tabs.py` |
| 22-B | 제목과 시각으로 주소를 찾는다(접미사, 알림 수, 같은 제목 여러 방문, 여러 프로필). 못 찾으면 오류 없이 주소 없음 | `test_history.py` |
| 22-C | 원본이 배타적으로 잠겨 있어도 복사해 읽는다. 원본은 바뀌지 않고, 성공과 실패 모두 복사본이 남지 않는다 | `test_history.py` |
| 22-D | 소리 탭: 미디어 제목 우선, 브라우저별로 없으면 창 제목 | `test_media.py` |
| 22-E | 패키지 없음, 예외, 시간 초과에도 틱이 저장되고 `status`에 "미디어 정보 사용 불가" | `test_media.py` |
| 22-F | 제외 단어가 든 주소와 탭 제목과 재생 제목은 `.db`/`-wal` 바이트에 없다 | `test_store.py` |
| 22-I | `#` 부분과 목록의 이름이 든 쿼리(`Token`, `ACCESS_TOKEN`, `authkey`, `PHPSESSID`, 인코딩된 이름 포함)와 `아이디:비밀번호@`가 지워진다. YouTube의 `v`, `list`, 일반 `q`, `page`는 남는다 | `test_history.py` |
| 22-J | 지운 값이 `.db`/`-wal` 바이트와 `launch_items`에 없고, "시작"과 이어하기는 지운 주소를 연다 | `test_store.py`, `test_launcher.py` |
| 22-G | "시작"이 결정 2의 주소를 원래 브라우저로 연다. `file:`, `javascript:`, `chrome:`, `whale:`, 공백과 따옴표 든 값은 안 연다 | `test_launcher.py` |
| 22-H | 이어하기는 브라우저가 닫힌 경우에만 주소를 묻고 연다 | `test_resume.py` |
| M-A~C | 위 측정 표대로 | `test_launch_log.py` |
| W | `wipe`가 `web_tabs`를 지운다 | `test_wipe.py` |

### 파일
- 신규: `deskmate/history.py`, `deskmate/media.py`
- 수정: `models.py`, `recorder.py`, `store.py`, `environment.py`, `launcher.py`, `resume.py`, `launch_metrics.py`, `web.py`, `__main__.py`, `winapi.py`(프로브에 미디어), `config.py`, `config.example.toml`, `requirements.txt`
- 테스트 도구: `tests/conftest.py`의 `make_config`가 `browser_history_dirs=()`를 기본으로(실제 기록 차단), `stage3.Opener`가 브라우저 경로 인자를 받게

### 순서
0. **윈도우 사전 확인:** winrt 설치 후, 아무 영상이나 틀고 웨일과 크롬의 세션 앱 ID와 제목 유무만 출력(제목 내용은 출력하지 않음). 뒤 탭 재생도 확인. 창 제목의 브라우저 접미사 형태도 사용자가 확인해 준다. 웨일이 안 나오면 알리고 창 제목 방식으로 진행.
   - **결과 (2026-12-02):** 웨일에서 재생 중인 세션이 앱 ID `whale.exe`, 상태 재생 중, 제목 있음으로 나왔다(영상 탭을 뒤로 보내 달라고 요청한 상태, 제목 내용은 출력하지 않음). 웨일 창 제목은 ` - Whale`로 끝난다.
   - 크롬은 재생하지 않아 앱 ID를 확인하지 못했다. 앱 ID에 `chrome` 또는 `whale`이 들어 있으면(대소문자 무시) 해당 브라우저로 본다. 창 제목 접미사는 ` - Google Chrome`으로 가정(사용자 확인).
   - 설치된 버전: `winrt-runtime` 4.2.1, `winrt-Windows.Foundation`, `winrt-Windows.Foundation.Collections`, `winrt-Windows.Media.Control`, `winrt-Windows.Storage.Streams` 4!10.0.28000.2957. `requirements.txt`에는 구현할 때 고정한다.
1. `history` (가짜 DB)
2. `web_tabs` 저장, 탭 관찰, 46번
3. `media`, 대체 방식, `status`
4. 환경, 열기, 이어하기
5. 측정

### 확인
- `scripts/py.sh -m pytest` 전부 통과.
- 개발 중 실제 방문 기록 파일, `config.toml`, `.env`, `data/`는 열지 않는다.
- 수동(사용자가 직접): 가짜 할 일 "시작" → 웨일에서 페이지를 1분 이상 보고 유튜브 플레이리스트를 뒤 탭에서 재생 → 몇 분 뒤 모두 닫기 → "시작"으로 다시 열리는지. 브라우저를 켠 채로도 주소가 저장되는지.

### 한계
- 창 제목 방식에서는 소리 내는 탭이 아니라 보고 있는 탭이 "소리 탭"으로 저장될 수 있다.
- 제목이 같은 다른 페이지는 가장 최근 방문을 고른다. 시크릿 창, 방문 기록에 제목이 다르게 남는 사이트(일부 YouTube Music 등)는 주소가 없다.
- 24시간 넘게 열어 둔 탭은 주소를 못 찾는다.
- 뒤 탭이 이미 열려 있으면 "시작" 때 중복으로 열릴 수 있다.
- 목록에 있는 이름의 쿼리와 `#` 부분만 지운다. 경로에 든 접속용 값(공유 링크 등)이나 다른 이름의 값, 검색어는 `data/`에 남는다(`wipe`로 삭제).
- 이름에 포함만 돼도 지우므로 `keyword`, `zipcode`처럼 상관없는 값도 지워진다. 그런 값이나 `#`으로 화면을 정하는 사이트는 다시 열면 첫 화면이나 다른 화면, 로그인 화면이 뜰 수 있다.
- 4단계 설치 뒤의 기록부터 쌓인다.

---

## 작은 단계 — 트레이 아이콘과 페이지 열기 단축키 (39 일부)

### Context
할 일 페이지를 매번 주소를 쳐서 여는 것이 불편하다. 화면 단계 전에 여는 방법만 먼저 넣는다.

### 결정
- 트레이 아이콘은 기록기(`run`) 안에서 별도 스레드로 띄운다. 새 패키지 없이 `ctypes`의 `Shell_NotifyIconW`를 쓴다.
- 그림은 윈도우 기본 프로그램 아이콘(`IDI_APPLICATION`). 디자인은 화면 단계에서 정한다.
- 왼쪽 클릭: 할 일 페이지. 오른쪽 클릭 메뉴: "할 일 열기", "일시정지" 또는 "다시 시작"(지금 상태에 따라).
- 단축키 설정 `hotkey_open`, 기본 `ctrl+alt+shift+o`. `""`이면 등록하지 않는다. 다른 단축키와 같으면 기존 기능이 우선이다.
- 페이지 서버를 못 띄우면(포트 사용 중 등) 아이콘은 띄우되 "할 일 열기"는 끄고 단축키도 등록하지 않는다. 같은 포트의 다른 프로그램을 열지 않기 위해서다.
- 작업 표시줄이 아직 없거나 탐색기가 다시 시작되면 아이콘을 다시 등록한다. 아이콘이 실패해도 기록은 계속한다.

### 합격 기준 (`test_tray.py`, 실제 아이콘, 단축키, 브라우저 없음)

| # | 기준 |
|---|---|
| T-A | 메뉴는 두 항목이고, 일시정지 상태에 따라 이름이 바뀌며 누르면 상태가 바뀐다 |
| T-B | "할 일 열기"는 페이지를 연다. 페이지가 없으면 꺼져 있고 아무것도 열지 않는다 |
| T-C | `hotkey_open`의 기본값, 설정 변경, `""`, 겹치는 값, 페이지 없음 |
| T-D | `run`은 아이콘을 띄우고 끝날 때 없앤다. 아이콘이 실패해도 기록한다 |

수동 확인: 아이콘이 보이는지, 클릭, 메뉴, 단축키 동작, 종료(`stop`) 뒤 아이콘이 사라지는지.

### 파일
`deskmate/tray.py`(신규, 메뉴와 동작), `winapi.py`(`TrayIcon`), `__main__.py`, `config.py`, `config.example.toml`.

### 순서
테스트 작성 → 실패 확인 → 구현 → 통과.

---

## DeskMate 5단계 계획 — 반복 일과 개입, 규칙만 (32~38, 47, 48, 49, 52)

### Context
1~4단계로 기록, 할 일, 분류, "시작", 이어하기가 있다. 5단계는 DeskMate가 먼저 판단해 묻고 알리고 여는 부분이다. 반복 일을 찾고, 관리 정도를 따르고, 반응에 맞춰 기준을 조정한다. 합격 기준 4번(반복 일 맞다 비율)과 5번(제안 수락 비율, 앞 10번과 뒤 10번)을 나중에 계산할 기록을 남긴다.

이 절은 계획만이며, 구현은 별도 지시 후, 테스트 작성 → 실패 확인 → 구현 순서. REQUIREMENTS.md의 34번을 고치고 52번을 추가했다.

범위 밖: LLM(19, 6단계), 계획(26~30)과 쉬는 날과 휴식 버튼(28), 분류 학습(18), 평가 스크립트(43), 화면 디자인(39).

### 사용자 결정
1. 수업 시간은 `config.toml`의 시간표에서 읽는다.
2. 마감 위험(임시): 필요 시간 = max(30분, 2시간 − 이미 쓴 시간). 마감까지 남은 평소 작업 시간대(`work_hours`, 수업 시간 제외)가 이보다 적으면 위험.
3. "계획한 작업 시간"(임시)은 셋 중 하나: ① `work_hours`이고 안 끝난 할 일이 있음 ② 확인한 반복 일 시간 ③ "시작"을 누른 뒤 1시간 안. 이때 휴식이 15분 넘으면 알린다("빡빡하게"만).
4. 알림 버튼은 알림 클릭 → 할 일 페이지의 버튼.
5. "할 일 제안"(`next`)을 추가한다. 제안서의 "무엇부터 할지 정해 준다"에 해당한다.
6. 조정(35)은 "종류+시간대" 반응이 3개 미만이면 같은 종류 전체의 반응을 본다.

### 반복 일 (47) — `routine.py`
- **언제:** 기록기 시작 때와 날짜가 바뀔 때, 워커 스레드에서.
- **대상:** 틱마다 하나. 할 일 → 파일 → (브라우저면) 제목 끝의 사이트 이름 → 프로그램. 자리 비움, 제외 틱, 바탕 화면과 셸은 뺀다.
- **한 번:** 끊김 10분 이하로 이어지며 합쳐 10분 이상. 그 시작 시각을 쓴다.
- **비슷한 시간:** 시작 시각 차이 30분 이내(자정 넘김 포함).
- **단위:**
  - 요일(`weekly`): 최근 28일, 같은 요일 서로 다른 날 2번 이상
  - 평일(`weekdays`): 최근 14일, 월~금만, 두 요일 이상에 걸쳐 3일 이상
  - 매일(`daily`): 최근 14일, 주말을 포함해 3일 이상
  - 한 묶음이 매일과 평일에 해당하면 요일 후보는 따로 만들지 않는다.
- **중복:** 같은 대상, 단위, 요일이고 시각 차이 30분 이내면 기존 후보를 갱신한다. "아니다"라고 한 것은 다시 나오지 않는다.
- **답:** 페이지에서 "맞다" / "아니다"(지우기). 맞다고 한 것은 나중에 "그만 챙기기"가 가능하며 처음 답은 보존한다.
- 제외 단어(46)는 후보 생성과 표시 때 다시 검사한다.

### 개입 (32, 34, 36, 37, 48, 49) — `decide.py`(순수), `coach.py`(실행과 기록)
1분마다 `아무것도 안 하기 / 알림 / 먼저 묻기 / 작업 환경 열기` 중 하나를 고른다. 한 번에 하나, 우선순위는 위험 > 반복 일 > 할 일 제안 > 긴 휴식. 이어하기(51)는 돌아온 순간에 같은 통로를 지난다.

| 상황 | 조건 | 조용히 | 보통 | 빡빡하게 |
|---|---|---|---|---|
| 마감 위험 `risk` | 결정 2. 마감 전, 미완료, 미제출, 면제 아님, 일정(event) 아님 | 알림 | 알림 | 알림 |
| 할 일 제안 `next` | `work_hours`이고 수업 시간이 아니며 할 일과 공부 중이 아님. 마감이 가장 가까운 미완료 할 일(마감 전, 미제출, 일정 아님)로 "지금 ○○ 할까요?". 같은 할 일은 하루 2번까지 | 안 함 | 묻기 | 묻기, 최근 2번 연속 수락이면 바로 열기 |
| 긴 휴식 `rest` | 결정 3 | 안 함 | 안 함 | 알림 |
| 반복 일 `routine` | 확인한 후보의 시각부터 15분 안, 하루 한 번, 이미 하는 중이 아님 | 묻기 | 묻기 | 묻기, 최근 2번 연속 수락이면 바로 열기 |
| 이어하기 `resume` | 3단계 조건 | 묻기 | 묻기 | 바로 열기 |

**보내지 않는 때** (관리 정도와 무관): 자리 비움, 공부 중(분류가 할 일과 공부, 또는 공부 모드), 수업 시간, "쉴래", "그만"으로 조용한 시간, 제외 틱, 일시정지, 한 시간 상한 도달, 답을 기다리는 같은 제안이 있음.
- 상한: 최근 60분 기준. 조용히 1, 보통 3, 빡빡하게 6. 바로 열기와 이어하기도 센다.
- 이어하기만 "공부 중" 조건에서 뺀다. 돌아온 순간은 대개 다시 작업 중이라, 빼지 않으면 이어하기가 거의 동작하지 않는다.
- 관리 정도는 페이지에서 바꾼다. 기본 "조용히".
- 반복 일 대상 열기: 할 일은 `launcher.launch`, 파일과 프로그램은 저장된 경로(기존 확장자, `.exe` 검사 재사용), 사이트는 브라우저만.

**제출한 과제 (36):** `sync`가 수동이라 DB만으로는 "절대"를 지킬 수 없다. LMS 과제에 대해 보내기(또는 열기) 직전에 그 과목 과제를 GET으로 다시 읽어 갱신한다(`lms_sync`의 `_assignment` 재사용, 워커 스레드, 10분 안에 확인했으면 생략). **확인에 실패하면 보내지 않고** 이유를 기록한다.

### 버튼과 반응 (33, 35)
알림을 누르면 페이지 맨 위에 열린 제안과 버튼 5개가 보인다.

| 버튼 | 동작 | 기록 |
|---|---|---|
| 지금 시작 | 작업 환경 열기. 할 일 제안이면 그 할 일, 긴 휴식이면 마감이 가장 가까운 할 일 | `accept` |
| 30분 뒤에 | 30분 뒤 조건이 맞으면 다시 제안 | `later` |
| 지금은 쉴래 | 60분 조용히 | `refuse` |
| 이건 공부 중이야 | 이번 휴식 구간의 분류를 공부로 고치고 60분 조용히 | `correct` |
| 오늘은 그만 | 자정까지 조용히 | `refuse` |

- 15분 안에 반응이 없으면 `ignore`.
- 버튼 대신 같은 할 일의 목록 "시작"을 누르면 `accept` (경로 `start`).
- 바로 연 경우: 버튼을 안 눌렀으면, 15분 안에 연 항목을 합쳐 1분 이상 앞에 두면 `accept`, 아니면 `ignore`.
- 윈도우 알림이 꺼져 있거나 전송에 실패하면 `delivery`에 남기고 반응과 비율 계산에서 뺀다.

**"30분 뒤에"의 우선순위:** 이 버튼을 누른 제안은 30분 뒤부터 재알림 간격(할 일 제안 1시간, 위험 3시간과 조정값, 반복 일의 "하루 한 번, 15분 안"과 "한 번 건너")보다 우선해 한 번 다시 보낸다. 30분 전에는 보내지 않는다. 할 일 제안의 하루 횟수, 시간당 상한, 보내지 않는 때, 제출 확인은 그대로 지킨다. 반복 일은 30분 뒤부터 15분 안에만, 나머지는 그날 안에만 다시 보낸다.

**조정 (35):** 상황 = 종류 + 시간대(오전, 오후, 저녁, 밤), 반복 일은 후보별. 최근 5개 반응 중 `later`를 뺀 수락 비율을 쓴다. "종류+시간대"에서 이 수가 3개 미만이면 같은 종류 전체(모든 시간대, 반복 일은 모든 후보)의 최근 5개로 판단하고, 그것도 3개 미만이면 기본값.

| | 수락 20% 이하 (덜) | 기본 | 수락 60% 이상 (더) |
|---|---|---|---|
| 위험: 같은 할 일 재알림 간격 | 6시간 | 3시간 | 2시간 |
| 할 일 제안: 같은 할 일 하루 횟수 | 1번 | 2번 | 2번 |
| 긴 휴식 기준 | 30분 | 15분 | 10분 |
| 반복 일 | 한 번 건너 한 번 | 매번 | 매번 (빡빡하게는 바로 열기) |
| 이어하기: 필요한 휴식 길이 | 10분 | 5분 | 5분 |

조정은 상한, 보내지 않는 때, 관리 정도별 행동 범위를 넘지 않는다. "덜"이어도 완전히 끄지는 않는다.

### 기록 (38과 측정)
- `decisions(ts, observed, action, reason, suggestion_id)`: 1분 확인마다 한 줄("안 함" 포함). `observed`는 분류, 휴식 분, 관리 정도, 최근 알림 수 등의 JSON이며 창 제목은 넣지 않는다.
- `suggestions(id, ts, kind, situation, target, action, level, message, delivery, reaction, reaction_ts, via, launch_id)`
- `routines(id, kind, value, unit, weekday, minute, duration_min, days, found_ts, answer, answered_ts, active)`
- `settings(key, value)`: 관리 정도
- `decisions`, `suggestions`, `routines`는 `store.TABLES`(기본 `wipe` 대상), `settings`는 `TODO_TABLES`(`wipe --all`만).
- `intervention_metrics.py`: 
  - 기준 4: 답한 후보 중 "맞다" 비율, 후보 5개 미만이면 "부족"
  - 기준 5: 전달된 제안의 수락, 미루기, 무시, 거절 비율(`correct`는 거절에 넣되 따로도 셈), 20번 이상에서 수락 절반 이상인지, 앞 10번과 뒤 10번의 무시+거절 비율

### 설정
`config.py`, `config.example.toml`:
- `work_hours = ["19:00-23:00"]`
- `class_times = []` (예: `"월 09:00-10:30"`, 예시는 가짜 시간)
- `alerts_per_hour_quiet = 1`, `alerts_per_hour_normal = 3`, `alerts_per_hour_strict = 6`
- 형식이 틀리면 `ConfigError`(키 이름 포함).

### 합격 기준
자동은 pytest. 가짜 시계, 과목, 과제, 알림, 실행기, LMS 응답만 쓴다.

| # | 기준 | 테스트 |
|---|---|---|
| 32 | 5분 동안 1분마다 한 번씩만 판단하고, 결과는 네 행동 중 하나. 일시정지 중에는 판단 없음 | `test_coach.py` |
| 33 | 알림을 누른 페이지에 버튼 5개. 각 버튼이 표대로 동작과 기록. 토큰 없는 요청, 없는 id, 만료와 이미 답한 제안은 거절 | `test_web_intervene.py` |
| 33-30분 | "30분 뒤에"를 누른 할 일 제안, 위험, 반복 일은 29분에는 0번, 30분이 지나면 재알림 간격 안이어도 다시 보냄. 할 일 제안의 하루 횟수와 시간당 상한을 넘으면 0번 | `test_decide.py` |
| 34 | 조용히, 보통은 휴식이 아무리 길어도 `rest` 알림 0번, 위험하면 알림. 빡빡하게는 결정 3의 세 경우 각각 15분 초과에 1번, 15분까지와 세 경우 밖에서는 0번 | `test_decide.py` |
| 34-위험 | 결정 2의 표 기반 계산: 쓴 시간, 최소 30분, `work_hours`, 수업 시간, 마감 지남과 없음 | `test_decide.py` |
| 35 | 3번 무시하면 위 표의 "덜", 3번 수락하면 "더". 상한과 금지 조건은 그대로 | `test_decide.py` |
| 35-대체 | 같은 "종류+시간대"가 3개 이상이면 그것만 쓴다. 2개 이하면 같은 종류 전체의 최근 5개를 쓴다. 종류 전체도 2개 이하면 기본값. 다른 종류의 반응은 섞이지 않고, `later`, 전달 실패는 3개에 세지 않는다 | `test_decide.py` |
| 52-A | `work_hours`, 수업 아님, 할 일과 공부 중 아님일 때 마감이 가장 가까운 미완료 할 일로 "지금 ○○ 할까요?". 시간대 밖, 수업 시간, 할 일과 공부 중, 공부 모드, 대상 없음(완료, 제출, 면제, 마감 지남과 마감 없음과 일정)에는 0번 | `test_decide.py` |
| 52-B | 조용히 0번, 보통은 묻기, 빡빡하게는 묻기이고 최근 2번 연속 수락이면 바로 열기 | `test_decide.py` |
| 52-C | 같은 할 일은 하루 2번까지(바로 열기, "30분 뒤에" 재제안 포함), 1시간 안에는 다시 안 함. 날짜가 바뀌면 다시 가능 | `test_decide.py`, `test_coach.py` |
| 52-D | 위험과 반복 일과 할 일 제안과 긴 휴식이 겹치면 이 순서로 하나만. "지금 시작"은 그 할 일을 시작 | `test_decide.py`, `test_web_intervene.py` |
| 36 | 제출과 면제 과제는 모든 상황과 정도에서 0번. DB는 미제출인데 LMS는 제출이면 0번. 확인 실패면 0번. 열린 제안도 제출 뒤에는 버튼이 안 보임. 요청은 GET만 | `test_coach.py`, `test_lms_sync.py` |
| 37 | 상한 1/3/6, 설정 변경 반영. 자리 비움과 할 일, 공부, 공부 모드와 수업 시간, 쉴래, 그만에서 0번 | `test_decide.py`, `test_config.py` |
| 38 | 판단마다 관찰, 행동, 이유가 저장("안 함" 포함). 창 제목과 제외 단어는 `.db`/`-wal`의 이 테이블들에 없음 | `test_coach.py`, `test_store.py` |
| 47-A | 매일 3일, 평일 3일, 요일 2번은 후보. 2일, 1번, 시각 차 31분, 10분 미만은 아님. 자정 넘김 처리 | `test_routine.py` |
| 47-B | 다시 계산해도 중복 없음. "아니다"는 다시 안 나옴. 시작 때와 날짜 변경 때만 계산 | `test_routine.py`, `test_recorder.py` |
| 47-C | 페이지에서 맞다/아니다/그만 챙기기. 제목은 HTML 이스케이프 | `test_web_intervene.py` |
| 48 | 확인한 후보만, 그 시각에 하루 한 번. 정도와 이전 반응에 따라 묻기, 열기, 안 함. 이미 하는 중이면 안 함 | `test_decide.py`, `test_coach.py` |
| 49 | 기본 "조용히". 페이지에서 바꾸면 다음 판단부터 반영, 재시작과 기본 `wipe` 뒤에도 유지. 세 값 외에는 거절 | `test_web_intervene.py`, `test_wipe.py` |
| 51 | 빡빡하게는 바로 열기, 나머지는 묻기. 상한, 수업, 조용한 시간 적용. 기존 3, 4단계 테스트 통과 | `test_resume.py` |
| M-4, M-5 | 저장된 기록만으로 두 지표 계산. 부족, 전달 실패 제외, 앞뒤 10번 | `test_intervention_metrics.py` |
| W | `wipe`가 새 사용 기록 테이블을 지움 | `test_wipe.py` |

수동(사용자가 직접): 알림 → 클릭 → 버튼 5개, 관리 정도 변경, "빡빡하게"에서 가짜 할 일 "시작" 후 15분 넘게 휴식, 며칠 쓴 뒤 반복 일 후보 확인.

### 파일
- 신규: `deskmate/routine.py`, `decide.py`, `coach.py`, `intervention_metrics.py`
- 수정: `store.py`(테이블), `recorder.py`(1분 확인, 이어하기를 `coach`로, 반복 일 계산), `resume.py`(필요 휴식 길이를 인자로), `web.py`(`/react`, `/level`, `/routine`; 기존 토큰, Host 검사 그대로), `lms_sync.py`(과목 하나 갱신), `launcher.py`(대상 하나 열기), `__main__.py`(`coach` 연결, `status`에 관리 정도와 조용한 시간), `config.py`, `config.example.toml`
- 재사용: `notify.show_toast_async`, `toasts_enabled`, `launcher.launch`, `todos.list_todos`, `privacy.has_excluded_word`, `session.start`

### 순서 (각 단계 테스트 먼저)
1. 설정, 새 테이블, `wipe`
2. `routine` (47)
3. `decide` (34, 35, 37, 48, 49)
4. `coach`, 제출 확인, 이어하기 연결 (32, 36, 38, 51)
5. 페이지 (33, 47, 49)
6. `intervention_metrics`

### 가정 (바꾸려면 알려줄 것)
- 34번의 합격 기준은 긴 휴식 알림(`rest`)에만 적용한다. 할 일 제안(52)과 반복 일 질문(48)은 휴식 중에도 보낸다.
- 할 일 제안의 같은 할 일 1시간 간격은 내가 더한 것이다. 없으면 무시된 직후 바로 다시 물어 하루 2번을 15분 만에 쓴다.
- "최근 2번 연속 수락"은 할 일 제안에서는 할 일 구분 없이 `next` 전체로 본다.
- "지금은 쉴래"는 60분. 28번 버튼은 계획 단계에서 만든다.
- "이건 공부 중이야"는 그 구간만 고친다. 다음 판단에 반영하는 것은 18번 몫이다.

### 한계
- 결정 2는 작업 시간대로도 모자랄 때에야 알리므로 알림이 늦은 편이다. 26, 27번에서 바꾼다.
- 반복 단위는 매일, 평일, 요일 셋이다. 격주와 월 단위는 찾지 못한다.
- 사이트 반복 일은 제목 끝 이름으로 묶어 부정확할 수 있고, 열 때는 브라우저만 켠다.
- 기록이 며칠 쌓이기 전에는 후보가 없다. 기준 5는 제안 20번이 필요한데 "조용히"에서는 모이는 데 오래 걸릴 수 있다.
- 방해 금지 모드는 알 수 없어, 안 보인 알림이 `ignore`로 잡힌다.
- 기록기가 LMS에 접속하게 된다(제출 확인 GET만, 토큰은 지금처럼 `.env`에서).

### 확인
- `scripts/py.sh -m pytest` 전부 통과.
- 개발 중 `config.toml`, `.env`, `data/`는 열지 않는다.

## 추가: 페이지에서 할 일 추가, "그냥 공부 시작" (13, 39)

### 동작
- `POST /add` (token, title, date, time, course): 직접 넣은 일을 추가한다. 날짜와 시간은 비울 수 있고, 날짜만 있으면 23:59. 과목은 목록에서 고르거나 비운다. 목록은 수강 중인 LMS 과목과 직접 넣은 일의 과목이다.
- `POST /quick` (token, title, study): 임시 할 일(`kind="temp"`)을 만들고 바로 시작한다. 제목이 비면 "그냥 공부". 여는 창이 없고 열기 기록도 남기지 않는다(43번 수치에 섞이지 않게). `study`를 고르면 공부 모드를 켠다. 고르지 않으면 공부 모드는 그대로 둔다.
- 임시 할 일은 진행 중이거나 오늘 그 일로 기록된 시간이 있으면 목록에 남고, 그 밖에는 끝난 것으로 본다. 행은 지우지 않는다.
- 끝난 임시 할 일은 창 제목 분류에 쓰지 않는다. 임시 할 일에는 파일을 연결하지 않는다(진짜 할 일의 파일 연결을 흐리지 않게).

### 합격 기준 (`tests/test_web_add.py`)
| # | 기준 |
|---|---|
| 13-A | 제목만, 날짜, 날짜+시간, 과목을 넣어 추가된다. 목록에 보인다 |
| 13-B | 빈 제목, 잘못된 날짜와 시간, 날짜 없는 시간, 목록에 없는 과목, 토큰 없음과 틀림, GET은 거절하고 아무것도 안 생긴다 |
| 13-C | 과목 선택에는 수강 중인 과목과 직접 넣은 과목만, HTML 이스케이프 |
| 39-A | 임시 할 일이 생기고 시작된다. 빈 제목은 "그냥 공부". 여는 것과 열기 기록 없음 |
| 39-B | 공부 모드는 고를 때만 켜고, 안 고르면 켜져 있던 것을 끄지 않는다 |
| 39-C | 토큰 없음과 틀림, GET은 거절 |
| 39-D | 시작한 임시 할 일로 시간이 분류된다. 파일은 연결하지 않는다 |
| 39-E | 오늘 기록이 있으면 남고, 다음 날에는 목록에서 빠지며 창 제목이 같아도 그 일로 분류하지 않는다 |

### 파일
`todos.py`, `session.py`, `store.py`(과목 이름 목록), `web.py`. 테이블 구조는 바꾸지 않는다.

### 한계
- 페이지에는 공부 모드를 끄는 버튼이 없다. 단축키나 `hand-study off`로 끈다.
- 임시 할 일로 보낸 시간은 반복 일 찾기에서 파일과 프로그램이 아니라 그 임시 할 일로 묶여, 반복 후보가 되기 어렵다.

## 추가: "시작"의 결과 보여주기, 지금 하는 일 (21, 39)

### 확인한 원인 (가짜 데이터로 재현)
- 성공한 "시작"은 같은 화면으로 돌아와 눌렸는지 알 수 없다.
- 기록기가 다시 시작되면 토큰이 바뀌어, 전에 열어 둔 페이지의 버튼은 403 "거절"만 보이고 아무것도 안 한다.
- 토큰은 지금처럼 실행마다 새로 만든다(파일에 남기지 않는다). 대신 이유와 새로고침 링크를 보여준다.

### 동작
- 실패 화면: 상태 코드는 그대로 두고 이유와 "새로고침" 링크(`/`)를 보여준다. 오래된 페이지(403), 목록에 없는 할 일(404), 처리 중 오류(500, 예외 종류만 표시하고 `web_error`로 기록).
- 맨 위 "지금 하는 일: ○○, N분째"와 "끝내기". N은 마지막으로 "시작"을 누른 때부터. 페이지의 짧은 스크립트가 올린다. CSP는 그 스크립트의 해시만 허용한다.
- `POST /finish` (token, key): 그 일이 지금 하는 일일 때만 끝내고 공부 모드를 끈다. 완료 표시는 하지 않는다. 다른 일이면 아무것도 바꾸지 않고 알려준다.
- 공부 모드가 켜져 있으면 맨 위에 "공부 모드 켜짐"과 "끄기"(`POST /study_off`). 하던 일은 그대로 둔다.
- 목록의 "시작" 뒤에는 다음 화면에 한 번만 알림 문구를 보인다.
  - 연 것이 있으면 "○○ 시작! 파일 2개, 페이지 3개를 열었어요" (프로그램은 "프로그램 N개", 0개인 종류는 생략)
  - 열지 못한 것이 있으면 몇 개인지와 가능한 이유를 덧붙인다.
  - 기억한 것이 모두 이미 열려 있으면 "○○ 시작! 필요한 건 이미 열려 있어요"
  - 기억한 것이 없으면 "처음이라 열 게 없어요. 이제부터 기억할게요"
  - 기록이 일시정지 중이면 시간이 기록되지 않는다고 덧붙인다.
- 지금 하는 일 줄은 `<mark>`와 "▶"로 구분한다.

### 합격 기준 (`tests/test_web_now.py`)
| # | 기준 |
|---|---|
| N-1 | 오래된 토큰, 없는 할 일, 처리 중 오류에 이유와 `/` 링크가 보인다. 오류 문구의 내용은 화면과 DB에 없다 |
| N-2 | 시작한 일과 지난 분이 맨 위에 보이고 제목은 이스케이프. 없으면 안 보인다. 스크립트 해시가 CSP와 같다 |
| N-3 | "끝내기"는 그 일을 끝내고 공부 모드를 끄며 완료 표시를 하지 않는다. 다른 key, 토큰 오류는 아무것도 안 바꾼다 |
| N-4 | 공부 모드 표시와 "끄기" |
| N-5 | 위의 다섯 문구. 알림은 한 번만 |
| N-6 | 지금 하는 일 줄 하나만 표시 |

수동: 실제 브라우저에서 시간이 올라가는지, "시작" 문구, "끝내기".

### 한계
- 다른 곳(휴식 10분 초과 등)에서 일이 끝나도 열어 둔 페이지는 새로고침 전까지 그대로다. 입력 중인 칸을 지우지 않으려고 자동 새로고침은 넣지 않는다.
- 같은 일의 "시작"을 다시 누르면 분은 0부터 다시 센다.
- 기록기가 꺼져 있으면 페이지가 열리지 않아 이유를 보여줄 수 없다.

## DeskMate 6단계 계획 — 작업 동반, 되묻기, LLM (17, 18, 19)

### Context
1~5단계는 규칙만 쓴다. 규칙 7, 8("공부"/"휴식" 추측)은 어떤 할 일인지 모르고, 작업 동반 표시와 되묻기가 없고, 개입도 규칙뿐이다. 6단계에서 17, 18, 19를 더한다. 나중에 합격 기준 1번(200개 정답 대비 70% 이상, 규칙만보다 높음)을 계산할 수 있게 기록한다.

이 절은 계획만이며, 구현은 별도 지시 후, 테스트 작성 → 실패 확인 → 구현 순서. REQUIREMENTS.md의 19번 문장을 실제 동작에 맞게 고쳤다.

### 사용자 결정
1. 정리한 제목을 보낸다. 제외 앱(`exclude_apps`), 제외 단어 창은 정리해도 보내지 않는다.
2. 개입 결정에도 LLM. **막기만** 할 수 있고, 키 없음과 오류면 규칙 결정 그대로. **마감 위험 알림은 검토에서 빼며 막을 수 없고 항상 규칙대로 보낸다**(문장 다듬기만 허용). 규칙 결정, LLM 결정, 이유를 모두 남긴다. 알림 문장도 LLM이 짧게 쓴다(실패하면 기본 문장).
3. 되묻기는 애매하면 보낸다(추측뿐인 "공부" 중에도). 하루 5번, 같은 정리 제목은 한 번만, 답은 그 제목에 기억한다.

4. (수정) 기본 LLM은 내 컴퓨터의 Ollama(`http://127.0.0.1:11434`, `gemma3:4b`)다. `llm_provider`로 `"anthropic"`을 고르면 아래의 Claude API 방식을 쓴다.
5. (수정) 분류 답에는 확신 정도(`confidence`)를 받고, `low`면 그 답을 쓰지 않는다.
6. (수정) 나중에 합격 기준 1번에서 모델끼리 비교하도록 LLM 답에 모델 이름을 함께 저장한다.

### 설계

#### 개인정보
- 기본값(Ollama)에서는 LLM에 넣는 내용이 내 컴퓨터의 127.0.0.1 밖으로 나가지 않는다.
- `llm_provider = "anthropic"`이면 아래 정리와 제외 규칙을 거친 내용이 외부 API로 나간다.
- 정리와 제외 규칙은 제공자와 상관없이 똑같이 적용한다. 보낸 내용이 `llm_calls`와 `/decisions`에 남기 때문이기도 하고, 설정만 바꿔도 안전하게 하기 위해서다.
- 이 절의 "보낸다"는 고른 제공자의 LLM에 넣는다는 뜻이다.

#### 정리와 전송 (`sanitize.py`, 순수)
- 먼저 원문의 프로그램 이름, 제목, 파일을 `has_excluded_word`와 `exclude_apps`로 검사한다. 걸리면 그 항목은 통째로 뺀다(프로그램 이름도). 맨 앞 창이 걸리면 호출하지 않는다. 설정이 바뀌었을 수 있어 **보내는 시점에** 다시 검사한다.
- 주변 창, 소리 내는 프로그램, 할 일 제목, 과목명, 예전 답 예시, 반복 일 이름에도 같은 검사와 가리기를 적용한다.
- 가리기: 주소 → `[주소]`, 경로 → 폴더를 `[경로]`로 바꾸고 파일 이름만, 이메일 → `[이메일]`, 전화번호 → `[전화]`, 6자리 이상 숫자(-, 공백, 점으로 나뉜 것 포함) → `[숫자]`. 80자로 자른다.
- 할 일은 실제 key 대신 `T1`, `T2`…로 보낸다.

#### LLM (`llm.py`)
- 설정: `llm_provider = "ollama" | "anthropic"`(기본 `"ollama"`, 다른 값은 `ConfigError`), `llm_model = ""`(비우면 제공자 기본값: Ollama `gemma3:4b`, Anthropic `claude-haiku-5-5`), `ollama_url = "http://127.0.0.1:11434"`, `ollama_keep_alive = "30s"`.
  - `ollama_keep_alive`는 Ollama 요청의 `keep_alive`로 보낸다. 답한 뒤 그 시간이 지나면 모델이 메모리에서 내려간다(메모리 8GB 노트북에서 브라우저가 끊기지 않게). `"0"`(바로 내림)이나 `숫자+ms|s|m|h`만 받고, 다른 값은 `ConfigError`.
- **Ollama (기본):** 새 패키지 없이 `urllib`로 `POST /api/chat`. `stream: false`, `format`에 JSON 스키마, `options`에 `temperature: 0`과 짧은 `num_predict`. 제한 시간 60초. 키는 읽지도 보내지도 않는다.
  - 주소는 `http://127.0.0.1:<포트>`만 허용한다(`localhost`, 다른 IP, https, 사용자 정보, 경로가 있으면 `ConfigError`). 리다이렉트는 따라가지 않고, 시스템 프록시를 쓰지 않는다.
  - 서버가 안 켜져 있음, 시간 초과, 200이 아닌 응답(모델 없음 포함), `done_reason`이 `stop`이 아님, 형식이 틀림 → "LLM 없음".
- **Anthropic:** 공식 `anthropic` SDK(`requirements.txt`에 버전 고정, 늦게 import). 기본 모델 `claude-haiku-5-5`(100만 토큰당 입력 $0.10 / 출력 $0.50). JSON 스키마 출력, thinking 끔, 짧은 `max_tokens`, 제한 시간 20초, `max_retries=0`(상한이 실제 요청 수가 되게).
  - 키: `envfile.load_token`을 키 이름을 받는 함수로 넓혀 `.env`의 `ANTHROPIC_API_KEY`를 읽고 SDK에 직접 넘긴다. 없으면 클라이언트를 만들지 않는다(환경 변수나 다른 로그인은 쓰지 않음). 키를 넣으면 기록기를 다시 시작해야 한다.
- 설정 `llm_daily_limit = 100`: 분류와 개입을 합친 하루 요청 수(실패 포함). 두 제공자에 똑같이 적용한다.
- 실패(위의 Ollama 실패, 패키지 없음, 네트워크, 인증, 거절, 잘린 응답, 스키마 밖 답, 모르는 `T`번호)는 모두 "LLM 없음"으로 처리해 규칙만 쓰고 10분 동안 다시 부르지 않는다. 오류는 종류만 남긴다.
- 호출은 워커 스레드에서. 틱을 막지 않는다.

#### 분류 (`judge.py`; 18, 19)
- **확실(안 보냄):** 제외와 자리 비움, 규칙 2~6(이름 일치, 시작한 일, `rest_words`, 파일 연결), 공부 모드, `reading`, 제목 없음.
- **애매:** 규칙 7(그 밖의 추측 "공부") 중 후보 할 일이 있는 것, 규칙 8("휴식" 추정) 중 `rest_words`에 안 걸린 것.
- 애매한 틱은 이 순서:
  1. 내가 그 제목에 답한 것
  2. 앞뒤: 직전과 직후(각 5분 안)의 확실한 분류가 같은 할 일이면 그 할 일
  3. 기억한 LLM 답
  4. LLM: 같은 제목이 60초 이상 쌓였고, 2번이 불가능해졌을 때(5분 넘게 지속, 또는 다른 것으로 넘어감)
  5. 그래도 애매(LLM이 모르겠다 함, 확신이 낮음, LLM 없음, 상한)하면 되묻기
- 결과는 그 구간의 지난 틱에도 반영하고, 같은 제목의 다음 틱에는 바로 쓴다.
- 분류 답은 `{choice, confidence, reason}`. `choice`는 `T`번호, `study`, `rest`, `unknown`, `confidence`는 `high`, `medium`, `low`. `high`와 `medium`은 쓰고, `low`는 `choice`가 무엇이든 `unknown`과 똑같이 처리한다(결과에 반영하지 않고, 되묻기로 넘기고, 되묻기의 추측으로도 쓰지 않는다). `confidence`가 없거나 다른 값이면 형식 오류다.
- 프롬프트에 "확실한 근거가 없으면 unknown"을 넣는다.
- LLM 답의 기억(`title_cache`) 키는 (프로그램, 정리한 제목, 모델 이름). 모델을 바꾸면 같은 제목도 새 모델로 다시 판단한다. 내 답(`title_answers`)의 키는 (프로그램, 정리한 제목)이고 모델과 상관없이 쓴다. 같은 키는 다시 보내지 않는다("모르겠다"와 `low`도 기억). 가리킨 할 일이 끝났거나 없어지면 그 답은 쓰지 않고 다시 물을 수 있다. 실패한 호출은 기억하지 않는다.
- LLM 입력: 맨 앞 프로그램과 제목, 앞뒤 창, 소리 내는 프로그램, 입력 유무, 창 전환 횟수, 후보 할 일, 예전에 고친 예시.
- 규칙 7, 8은 시작한 일이 없을 때만 나오므로 "시작" 상태는 바뀌지 않는다. LLM, 앞뒤로 정한 틱은 파일 연결과 작업 환경(20)에 쓰지 않는다.

#### 규칙만의 결과 (합격 기준 1번)
- `judgments(ts, rules_category, rules_todo_key, rules_rule, source)`: 모든 틱에 저장. `source`는 `rules|answer|neighbor|llm`. `activity`는 최종 결과.
- 규칙만의 값은 지금 `classify()` 결과 그대로이며, 나중의 답, LLM, 정정으로 바꾸지 않는다.

#### 작업 동반 (17)
- `companions(ts, app, reason)`: 분류와 별도.
- 최종 분류가 할 일과 공부이고 작업이 이어질 때, 맨 앞이 아니면서 (a) 소리를 내는 프로그램, 또는 (b) 잠깐(60초 이하) 앞에 왔다가 작업으로 돌아간 일이 반복(10분 안 2번 이상)되는 프로그램.
- 그 프로그램이 맨 앞이고 작업이 멈춘 때는 표시하지 않고, 위의 분류 절차로 "공부"/"휴식"을 정한다.
- 내가 그 창을 "휴식"으로 답했으면 (b)에서 뺀다.
- 20번의 "소리 20% 이상" 임시 규칙은 이번에 바꾸지 않는다.

#### 되묻기 (18)
- 5단계와 같은 통로(윈도우 알림 → 페이지, `suggestions`의 `kind="classify"`)이며 시간당 상한에 포함. 위험과 반복 일과 할 일 제안과 긴 휴식보다 뒤.
- 조건: 애매한 같은 제목이 2분 이상, 지금도 맨 앞. 일시정지, 자리 비움, 수업, 조용한 시간, 공부 모드, 확실한 할 일 중, 답 대기 중에는 안 보냄.
- 설정 `ask_daily_limit = 5`. 같은 정리 제목은 답이 없어도 한 번만.
- 문구는 추측("○○ 하는 중인가요?" / "공부 중인가요?" / "쉬는 중인가요?"). 페이지에 정리한 제목과 버튼:
  - **맞다**: 추측을 그 제목에 기억 (`accept`)
  - **아니다**: 그 추측은 버리고 규칙 결과를 둠. 다시 묻지도 LLM에 보내지도 않음 (`refuse`)
  - **다른 할 일**: 할 일, 공부, 휴식 중 골라 기억 (`correct`)
- 15분 무응답은 `ignore`. 답은 해당 구간에도 반영한다.
- 5단계 "이건 공부 중이야"도 그 구간 제목들에 "공부"로 기억한다.
- 되묻기는 35번 조정과 합격 기준의 "개입 결과" 비율에서 뺀다(제안이 아니라 확인 질문).

#### 개입 검토 (19) — `coach.py`
- **마감 위험(`risk`)은 막기 검토를 하지 않는다.** LLM에는 `{message}`(문장)만 요청하고, 답에 다른 값이 있어도 보낼지, 행동, 대상, 시점은 규칙 그대로다. 보류와 `review_outcomes`의 대상이 아니다. 실패, 상한, 잘못된 문장이면 기본 문장으로 바로 보낸다. 36번 확인과 5단계의 보내지 않는 때와 상한은 지금 그대로다.
- 그 밖의 종류는 규칙이 "안 함"이 아닌 결정을 낸 뒤(36번 확인 후) LLM에 묻는다: `{send, reason, message}`. 규칙이 "안 함"이면 부르지 않으므로 LLM이 늘릴 수 없다. 행동과 대상도 바꾸지 못한다. "바로 열기"도 막을 수 있다.
- 내가 "30분 뒤에"로 직접 요청한 재알림은 검토 없이 보낸다.
- LLM 을 기다린 뒤에는(마감 위험의 문장 요청, 실패 포함) 보내기 직전에 "보내지 않는 때"(일시정지, 제외, 자리 비움, 공부 중, 수업, 조용한 시간, 시간당 상한)를 새 상황으로 다시 확인한다. 걸리면 보내지 않고 이유를 남기며, `review_outcomes`의 보낸 수에 세지 않는다.
- 보내는 것: 종류, 관리 정도, 시각, 마감까지 시간, 휴식 분, 쓴 시간, 최근 반응 수, 정리한 할 일/반복 일 이름. 창 제목은 안 보낸다.
- 막으면 같은 (종류, 대상)은 60분 보류(`decide.Context`에 보류 목록 추가, 다시 부르지 않고 다음 순위 상황은 볼 수 있음). 시간당 상한에는 세지 않는다.
- 문장: 한 줄 60자 이하이고 대상 자리 `{todo}`를 포함해야 한다. 실제 이름은 내 컴퓨터에서 채운다. 아니면 기본 문장.
- `reviews(ts, kind, target, rule_action, llm_send, reason, message, suggestion_id)`. 위험 알림은 `llm_send`를 비워 두고 문장만 남긴다.
- `intervention_metrics.review_outcomes`: 막은 수, 그리고 막은 것과 보낸 것 각각 **15분 안에 그 일을 실제로 한 비율**(같은 잣대: 할 일은 그 할 일로 1분 이상, 긴 휴식은 할 일과 공부로 1분 이상, 반복 일은 그 대상 1분 이상).

#### 기록과 화면 (38)
- `llm_calls(id, ts, purpose, model, sent, received, reason, outcome)`: LLM에 넣은 JSON, 받은 답, 이유, 모델 이름.
- `title_answers`(내 답), `title_cache`(LLM 답, `model` 열 포함).
- `GET /decisions`: 최근 결정, 개입 검토(규칙 결정 / LLM 결정 / 이유), LLM 호출(보낸 것 / 받은 것). 모두 HTML 이스케이프, 기존 Host 검사.
- 새 테이블은 모두 `store.TABLES`(기본 `wipe` 대상).
- `status`: LLM 제공자와 모델, (Anthropic이면) 키 없음, 오늘 호출 수/상한, 마지막 오류 종류.

### 합격 기준
pytest만. 가짜 LLM 응답(가짜 Ollama 전송 함수, 가짜 SDK), 시계, 키, 과목, 단어만 쓴다. 실제 Ollama, 실제 API, 네트워크, 8765 포트, 실제 `.env`는 쓰지 않는다.

| # | 기준 | 테스트 |
|---|---|---|
| 19-정리 | 주소, 경로, 이메일, 전화, 긴 숫자가 보낸 내용에 없음. 80자 제한 | `test_sanitize.py` |
| 19-제외 | 제외 단어와 제외 앱 항목은 맨 앞, 주변, 소리, 할 일과 예시 어디서도 보낸 내용에 없음. 맨 앞이 걸리면 호출 0번. 저장 뒤 추가한 단어도 적용 | `test_sanitize.py`, `test_judge.py` |
| 19-확실 | 확실한 경우 호출 0번 | `test_judge.py` |
| 19-상한 | 분류+개입 합쳐 상한까지만, 날짜가 바뀌면 다시. 설정 반영 | `test_llm.py`, `test_config.py` |
| 19-기억 | 같은 제목은 재시작 뒤에도 1번만 호출. 끝난 할 일을 가리키는 기억은 안 씀 | `test_judge.py` |
| 19-대체 | Ollama 꺼짐, 60초 시간 초과, 200 아님, 형식 틀림 / Anthropic 키 없음, 패키지 없음, 예외, 거절, 잘못된 답: 규칙 결과와 규칙 개입 그대로, 10분 대기. 키와 오류 내용은 DB, 화면에 없음 | `test_llm.py`, `test_envfile.py` |
| 19-요청 | 가짜 Ollama 전송 함수로 주소, 모델, 스키마, `stream: false`, 60초, 키 없음 확인. 가짜 SDK 객체로 모델, 스키마, 재시도 0, 키 전달 확인 | `test_llm.py` |
| 19-설정 | 기본은 `ollama`, `gemma3:4b`. 제공자와 모델 변경 반영. `127.0.0.1`이 아닌 주소와 모르는 제공자는 `ConfigError` | `test_config.py`, `test_llm.py` |
| 19-확신 | 분류 요청의 스키마에 `confidence`, 프롬프트에 "확실한 근거가 없으면 unknown". `low`는 반영하지 않고 되묻기, 다시 부르지 않음. `medium`은 씀 | `test_judge.py`, `test_ask_back.py` |
| 19-모델 | `llm_calls`와 `title_cache`에 모델 이름이 남음. 모델을 바꾸면 다시 판단하고, 내 답은 그대로 씀 | `test_llm.py`, `test_judge.py` |
| 18-앞뒤 | 같은 할 일 사이(5분 안)는 그 할 일, 호출 0번. 다르면 적용 안 함 | `test_judge.py` |
| 18-질문 | 애매하고 2분 이상일 때 1번. 하루 5번, 시간당 상한에 포함, 같은 제목 1번, 금지 조건에서 0번, 추측 "공부" 중에는 보냄 | `test_ask_back.py` |
| 18-답 | 세 답이 표대로 기록되고 구간과 다음 분류에 반영, 다시 묻거나 보내지 않음. 토큰 오류, 만료, 없는 할 일은 거절 | `test_ask_back.py`, `test_web_ask.py` |
| 17 | 소리 (a)와 전환 (b)에 표시되고 시간은 할 일로 남음. 작업이 멈추면 표시 없음. 휴식으로 답한 창은 (b) 제외. 프로그램 목록을 미리 정하지 않음(임의의 가짜 이름) | `test_companion.py` |
| 개입-막기만 | (위험 알림 제외) 규칙 "안 함"이면 호출 0번. 막으면 알림과 열기 없음, 60분 보류, 상한에 안 셈. "30분 뒤에" 재알림은 검토 안 함 | `test_review.py` |
| 개입-위험 | LLM이 막으라고 답해도, 키 없음, 오류, 상한이어도 위험 알림은 규칙대로 1번 보내고 보류가 안 생김. 문장만 유효하면 바뀜. `review_outcomes`의 막은 수와 보낸 수에 안 셈 | `test_review.py`, `test_intervention_metrics.py` |
| 개입-기록 | 규칙 결정, LLM 결정, 이유가 남고 `review_outcomes`가 계산됨 | `test_review.py`, `test_intervention_metrics.py` |
| 개입-문장 | 유효하면 사용, 길거나 여러 줄이거나 `{todo}` 없으면 기본 문장 | `test_review.py` |
| 1번 준비 | 모든 틱에 규칙 결과 저장. LLM, 답, 정정 뒤에도 안 바뀜. 지금 `classify()`와 같음 | `test_judge.py` |
| 38 | `/decisions`에 보낸 것과 받은 것과 이유가 보이고 이스케이프됨 | `test_web_ask.py` |
| 작업 환경 | LLM, 앞뒤로 정한 틱의 파일은 작업 환경에 안 들어감 | `test_environment.py` |
| W | `wipe`가 새 테이블을 지움 | `test_wipe.py` |
| 회귀 | 기존 테스트 전부 통과 | 전체 |

수동(사용자): Ollama를 켜고 `gemma3:4b`를 받은 뒤 `status` 확인, 되묻기 알림과 버튼, `/decisions`에서 넣은 내용에 개인정보가 없는지, 응답이 60초 안에 오는지 확인. 개발 중 실제 Ollama와 API는 호출하지 않는다.

### 파일
- 신규: `deskmate/sanitize.py`, `llm.py`, `judge.py`, `companion.py`
- 수정: `session.py`(규칙 결과 저장, 답과 기억 덮어쓰기), `recorder.py`(judge 연결), `coach.py`, `decide.py`(보류, 되묻기 순위), `store.py`, `web.py`, `intervention_metrics.py`, `environment.py`, `envfile.py`, `config.py`, `config.example.toml`, `__main__.py`, `requirements.txt`, README가 있으면 설치 안내
- 재사용: `privacy.has_excluded_word`, `redact_title`, `classify.classify`, `coach.open_suggestions`, `_send`, `decide._blocked`, `recent_count`, `todos.list_todos`
- `judge`와 `llm`은 `Recorder`, `Coach`에 주입한다. 없으면 지금과 똑같이 동작해 기존 테스트가 그대로 돈다.

### 순서 (테스트 먼저 쓰고 실패 확인 후 커밋, 그다음 구현)
설정, 키, 테이블 → `sanitize` → `llm` → `judge`(규칙 결과, 앞뒤, 기억) → 되묻기와 페이지 → 작업 동반 → 개입 검토와 지표 → `/decisions`, `status`

### 가정 (바꾸려면 알려줄 것)
- 앞뒤 규칙과 되묻기는 키가 없어도 동작한다(18번은 LLM과 별개). 키가 없을 때 "규칙만"은 LLM 없이 규칙과 내 답으로 동작한다는 뜻이다.
- 5분, 60초, 2분, 60분 보류, 10분 대기, 60자, 하루 100번은 내가 정한 값이다.
- `localhost`는 이름 풀이에 따라 다른 곳을 가리킬 수 있어 허용하지 않는다.
- 모델을 되돌리면 그 모델의 예전 답을 다시 쓴다.
- 마감 위험 알림의 문장 요청도 하루 호출 수에 센다.

### 한계
- 사람 이름처럼 형식이 없는 개인정보는 가려지지 않는다. 막으려면 제외 단어나 제외 앱에 넣는다.
- 제목으로만 기억하므로, 같은 제목이 상황에 따라 다른 일이면 틀린다. 새 할 일이 생겨도 "공부", "휴식" 기억은 다시 묻지 않는다.
- 소리도 창 전환도 없이 옆에 둔 것은 작업 동반으로 못 찾는다. 작업 동반 표시를 직접 고치는 화면은 없다.
- 개입 검토가 상한을 함께 써서, 많이 쓴 날은 뒤의 분류가 규칙만으로 간다.
- Ollama가 모델을 처음 올릴 때 60초를 넘기면 "LLM 없음"이 되고 10분 뒤에 다시 시도한다.
- 작은 로컬 모델의 `confidence`는 정확하다는 보장이 없다.
- 43번 평가 스크립트와 라벨링 도구(42)는 이번 범위 밖이다.

### 확인
- `scripts/py.sh -m pytest` 전부 통과.
- 개발 중 `config.toml`, `.env`, `data/`는 열지 않고 실제 Ollama와 API는 호출하지 않는다.

## DeskMate 7단계 계획 — 정답 붙이기, 평가, 데모, /verify (40, 42, 43, 44)

### Context
합격 기준 번호는 제안서 순서다: 1 분류, 2 작업 환경, 3 이어하기, 4 반복 일, 5 제안. 순서는 42 → 43 → 40 → 44. 캘린더, 스크린타임, 계획(23~31, 39 일부)은 아직 없어 데모에도 넣지 않는다.

### 42. 정답 붙이기 (`labels.py`, `GET/POST /label`)
- "표본 만들기"를 누르면 200개를 한 번 뽑아 `labels`에 저장한다. 조건에 맞는 틱으로 200개를 못 채우면 만들지 않는다.
- 시간대 4개(0, 6, 12, 18시) × 최종 분류 4개의 칸을 돌아가며 하나씩 뽑아 고르게 하고, 모자란 칸의 몫은 다른 칸이 채운다. 칸 안에서는 날짜를 돌아가며 뽑는다. 같은 (프로그램, 제목)은 10분 안에 두 번 뽑지 않는다.
- 제외 틱, 지금 제외 단어에 걸리는 틱, 규칙 결과(`judgments`)가 없는 틱은 뺀다.
- 화면: 시각, 프로그램, 제목, 앞뒤 2분의 창, 소리. 시스템의 분류는 보이지 않는다.
- 선택: 당시에 열려 있던 할 일 / 공부 / 휴식 / 자리 비움 / 모르겠음(같은 칸에서 대체). 직전 답은 고칠 수 있다.
- 정답은 분류에 되먹이지 않는다. `labels`는 `wipe` 대상이다.

### 43. 평가 (`python -m deskmate eval [--models a,b] [--allow-api]`, `evaluate.py`)
| 기준 | 계산 | 충분 / 합격 |
|---|---|---|
| 1 분류 | 규칙만 / 모델별 / 최종 / 프로그램 이름 고정 목록 | 정답 200개 / 최종 70% 이상이고 규칙만보다 높음. 표본 정확도로 판정하고 시간 비율로 가중한 값도 보인다 |
| 2 작업 환경 | "시작"(목록과 알림 버튼) 뒤 10분: 빠뜨린 창, 필요 없던 창, 1분 안에 닫은 창. "지난번 창 전부"와 비교 | 문턱이 정해져 있지 않아 숫자만 비교 |
| 3 이어하기 | 다시 연 창 중 10분 안에 앞에 둔 비율 | 10번 이상 / 80% 이상 |
| 4 반복 일 | 답한 후보 중 "맞다" | 5개 이상 / 70% 이상 |
| 5 제안 | 수락, 미루기, 무시, 거절, 앞과 뒤 10번, 개입 검토 결과 | 20번 이상 / 수락 절반 이상이고 뒤 10번의 무시와 거절 비율이 앞 10번보다 낮음 |
- 10분이 아직 안 지났거나 일시정지와 중지가 낀 "시작", 이어하기는 뺀다. 하나도 열지 않은 이어하기는 세지 않는다.
- 기준 2의 "시작"은 목록 버튼과 알림 버튼으로 연 것이다. 저절로 연 것(관리 정도에 따른 열기)과 이어하기는 뺀다.
- 기준 3의 비율은 전체 이어하기를 합쳐 (다시 앞에 둔 수 / 연 수)이다. 앞에 왔는지 알 수 없는 LMS 과제 페이지와 열기에 실패한 것은 뺀다.
- 프로그램 이름 고정 목록: 설정의 `study_programs`와 문서와 코드 프로그램은 "공부", 자리 비움 기록은 "자리 비움", 나머지는 "휴식".
- 모델 호출이 3번 잇달아 실패하면 그 모델은 그만두고, 답을 받지 못한 수를 표에 적는다.
- 모델별: `--models`를 주면 정답이 붙은 애매한 틱을 그 모델에 다시 넣어 `eval_answers`에 저장한다. 후보 할 일과 예시는 그 틱 시점 기준이고, 정리와 제외 규칙은 같다. `low`, `unknown`, 실패는 규칙 결과. 하루 상한에 세지 않는다. Claude 모델은 `--allow-api`가 있어야 한다.
- 출력: 터미널 표와 `data/eval/<날짜-시각>.md`. 제목은 넣지 않는다. 부족하면 "아직 판단하기 이름".

### 40. 데모 모드 (`python -m deskmate demo [--ollama] [--port N]`, `demo.py`)
- 새 임시 폴더만 쓰고 끝나면 지운다. `config.toml`, `.env`, `data/`를 읽지 않는다. 데이터 폴더가 `data/` 안이면 거부한다. 기본 포트 8766.
- 윈도우 관찰, 방문 기록, 최근 파일, 실제 LMS, 단축키, 트레이를 쓰지 않는다. "열기"와 알림은 화면에 목록으로만 보인다. LLM은 가짜 답이 기본이다.
- 고정 씨앗으로 오늘 기준 3주치 가짜 기록, 과목, 과제를 만든다. 분류와 반복 일 찾기는 실제 코드를 쓴다.
- 조작판: 장면(과제/영상/강의/자리 비움), N분 돌리기, 반복 일 시각으로 이동, 평가 보기. 실제 `Recorder`, `Coach`가 가짜 시계와 장면으로 돈다.
- 화면에 현재 분류, 상황별 개입 정도(덜/기본/더)를 보인다.

### 44. /verify (`.claude/skills/verify/SKILL.md`, `scripts/verify.py`)
- 데모를 빈 포트(0)로 띄워 HTTP로 확인하고 종료한다.
- 확인: 할 일 추가와 시작, 분류, 반복 일 답, 제안과 반응, 이어하기, 되묻기, `/decisions`, 정답 하나, 평가. 단계마다 통과/실패, 실패가 있으면 0이 아닌 코드.

### 합격 기준 (pytest, 가짜 데이터만. 네트워크, 8765, 실제 `data/` 없음)
| # | 기준 | 테스트 |
|---|---|---|
| 42 | 200개, 칸이 고름, 다시 열어도 같은 표본, 제외 틱 없음, 시스템 분류가 화면에 없음, 토큰, Host 검사, 이스케이프, wipe | `test_labels.py` |
| 43 | 손으로 계산한 작은 데이터와 다섯 기준의 숫자 일치, 부족 표시, 가짜 LLM으로 모델별 비교, 파일에 제목 없음 | `test_evaluate.py` |
| 40 | `config.toml`, `.env`, `data/` 접근 없음, 실제 열기 없음, 반복 일 후보 5개 이상, 반응에 따라 개입 정도가 바뀜 | `test_demo.py` |
| 44 | 정상 데모에서 모든 확인 통과, 망가뜨리면 실패 | `test_verify.py` |
| 회귀 | 기존 테스트 전부 통과 | 전체 |

## DeskMate 8단계 계획 — MCP 서버 (41, 작게)

### Context
요구사항 41: DeskMate를 MCP 서버(로컬, stdio)로도 실행해 Claude Code 같은 클라이언트가 할 일을 보고 시작하게 한다. 개인 기록 원본은 내보내지 않는다.

### 범위
- 실행: `python -m deskmate mcp` (stdio만. 포트를 열지 않고 `run`과 따로 돈다)
- 도구 4개, 리소스 1개. 프롬프트, 요구사항 41의 다른 리소스(오늘 계획, 과제별 요약, 작업 조건)는 이번에 하지 않는다.

| 이름 | 종류 | 입력 | 출력 |
|---|---|---|---|
| `list_todos` 남은 할 일 | 읽기 | 없음 | key, 이름, 마감 |
| `today_summary` 오늘 한 일 | 읽기 | 없음 | 분류별 초 (과제, 공부, 휴식, 자리 비움, 기록 제외) |
| `add_todo` 추가 | 쓰기 | 이름, 마감(선택) | key |
| `start_todo` 시작 | 쓰기 | key | 이름, 연 개수, 실패 개수, 일시정지 여부 |
| `deskmate://deadlines/week` | 리소스 | — | 이번 주(일요일 23:59까지) 마감인 미완료 할 일: key, 이름, 마감 |

### 개인정보
- 출력은 위 표의 항목만 새로 만들어 담는다. 저장소의 행을 그대로 넘기지 않는다. 과목명, 창 제목, 프로그램 이름, 파일 경로, 주소는 넣지 않는다.
- `key`(`lms:12`, `my:3`)는 "시작"에 필요한 식별 번호라 함께 낸다.
- 할 일 이름에 제외 단어가 있거나 주소와 파일 경로 모양이 있으면 이름 대신 "(가린 이름)".
- 오류는 정해 둔 문구만 돌려준다. 예외 문구(경로와 제목이 섞일 수 있음)와 입력값을 되돌려주지 않는다. 기록에는 예외 종류만 남긴다.
- 표준 출력에는 MCP 메시지만 쓴다. 설정 오류 같은 문구는 표준 오류로 낸다.

### 쓰기 도구
- 설정 `mcp_write_tools = true`(기본). `false`면 `add_todo`, `start_todo`를 등록하지 않아 목록에도 없고 부를 수도 없다. `config.py`의 `_convert`에 참/거짓 처리를 더한다.
- 읽기 도구는 `readOnlyHint=True`, 쓰기 도구는 `False`.
- `start_todo`는 **작업 환경도 연다** (결정함). 웹 "시작"과 같이 `history.resolve` → `coach.accept_by_start` → `launcher.launch(..., source="mcp")`. 남은 할 일의 key만 받고, 열 대상은 저장된 기록에서만 정한다.
- 평가 기준 2는 지금처럼 목록과 알림 버튼만 센다. `evaluate.py`에서 `source="mcp"`를 뺀다.

### 파일
- 신규 `deskmate/mcp_server.py`: 출력 만들기(순수 함수)와 서버 등록. `store, cfg, clock, opener, list_windows, resolve, playing`을 주입받는다(`web.App`과 같은 방식).
- 수정: `__main__.py`(`mcp` 명령, `_com_open`, `winapi.list_windows(web.PAGE_TITLE)`, `media.MediaReader` 재사용), `config.py`, `evaluate.py`, `requirements.txt`(`mcp==2.3.0`), `config.example.toml`
- 재사용: `todos.list_todos`, `todos.add`, `store.activity_between`, `privacy.has_excluded_word`, `control.is_paused`, `store.launch_items`
- 공식 `mcp` SDK를 쓴다. 2.x의 서버 클래스와 테스트용 연결 방법은 설치한 뒤 확인하고 테스트를 쓴다. 설치는 `.venv`에 한다(`scripts/setup_dev.sh`).

### 연결 방법 (`config.example.toml` 주석)
- WSL의 Claude Code: `claude mcp add deskmate -- /경로/deskmate/scripts/py.sh -m deskmate mcp`
- 윈도우의 Claude Code: `claude mcp add deskmate --env PYTHONPATH=C:\경로\deskmate -- C:\경로\deskmate\.venv\Scripts\python.exe -m deskmate mcp`
- 쓰기 도구를 끄는 법과, 할 일 이름이 연결한 AI(외부 서비스일 수 있음)에게 전달된다는 안내도 적는다.

### 합격 기준 (`tests/test_mcp.py`, 가짜 데이터만)
1. 도구는 정확히 4개, 리소스는 1개. 읽기/쓰기 표시가 맞다.
2. `mcp_write_tools=false`면 도구는 읽기 2개뿐이고, 쓰기 도구를 불러도 거절되며 DB와 열기에 변화가 없다. 설정 파일의 참/거짓을 읽고, 다른 값은 오류.
3. 창 제목, 파일 경로, 주소, 프로그램 이름, 과목명에 가짜 표식을 넣은 DB에서 모든 도구, 리소스, 오류 응답에 표식이 없다. 응답의 항목 이름은 표와 같다.
4. 제외 단어, 주소, 경로가 든 할 일 이름은 "(가린 이름)"으로 나간다.
5. 남은 할 일: 끝난 일은 없고 마감 순. 오늘 요약: 손으로 계산한 초와 같고 어제 기록은 빠진다.
6. 추가: 목록에 나타난다. 빈 이름과 틀린 날짜는 거절되고 아무것도 늘지 않는다.
7. 시작: 지금 하는 일이 바뀌고, 가짜 opener가 저장된 대상으로만 불리며, 기록의 source는 `mcp`. 없는 key는 거절. opener가 실패해도 개수만 알린다.
8. 리소스: 이번 주 마감만 있고 다음 주, 마감 없음, 완료는 빠진다.
9. 평가 기준 2는 `mcp` 시작을 세지 않는다.
10. stdio: 가짜 설정과 임시 폴더로 띄운 하위 프로세스가 초기화와 도구 목록에 답하고, 표준 출력에 다른 글이 없다.
11. 기존 테스트 전부 통과.

- 실제 네트워크, 8765 포트, `config.toml`, `.env`, `data/`는 쓰지 않는다. 윈도우의 asyncio는 이벤트 루프를 만들 때 내부 소켓을 연결하므로, 네트워크 차단 fixture보다 먼저 루프를 만든다.

### 순서 (CLAUDE.md)
1. 이 계획을 `PLAN.md` 끝에 붙이고 커밋.
2. SDK 설치, `tests/test_mcp.py` 작성, 실패 확인 후 커밋.
3. 구현(`tests/`는 고치지 않음). 커밋 전에 `/verify`, 그다음 커밋.
- 기계적 테스트 오류는 따로 커밋하고 마지막에 보고. 기대값을 바꿔야 하면 멈추고 묻는다.

### 확인
- `scripts/py.sh -m pytest` 전부 통과, `/verify` 통과.
- 수동(사용자): `claude mcp add` 후 `/mcp`에서 연결 확인, 할 일 보기와 시작을 한 번씩 해 본다. 실제 데이터를 쓰므로 내가 대신 하지 않는다.

### 한계
- 이름과 성적처럼 형식이 없는 내용이 할 일 이름에 있으면 가려지지 않는다.
- 오늘 요약은 `run`(기록기)이 남긴 분류만 센다.

## DeskMate 9단계 계획 — 자동 시작(53)과 누적 시간(54)

### 53. 자동 시작 (`session.py`)
- 지금 하는 일이 없을 때, 규칙 3(제목에 할 일 이름)이나 6(연결된 파일)로 같은 남은 할 일이 된 틱이 이어져 5분을 **넘으면** 그 일을 "지금 하는 일"로 잡는다 (5초 간격이면 61번째 틱).
- 근거는 `session.process`의 규칙 결과뿐이다. LLM, 앞뒤 규칙, 되묻기 답은 뒤에 적용되므로 들어가지 않는다.
- 다른 틱(다른 일, 공부, 휴식, 자리 비움, 제외)이 하나라도 끼거나 틱이 3간격 넘게 비면 처음부터 센다. 진행 상태는 `state`에 두어 재시작에도 남는다.
- "N분째"는 이어지기 시작한 시각부터 센다 (잡힌 순간 5분째).
- 이미 시작한 일이 있으면 바꾸지 않는다. "끝내기"나 "시작" 뒤에는 처음부터 다시 센다. 끝낸 뒤에도 같은 화면이 5분 넘게 이어지면 다시 잡힌다.
- 잡힌 뒤의 동작은 "시작"한 일과 같다(유지와 종료, 파일과 탭 기억). 아무것도 열지 않고, 열기 기록과 제안 반응을 남기지 않는다. 그래서 평가 기준 2와 5에 들어가지 않는다.
- 페이지에 "자동으로 시작됨"을 보이고 "끝내기"는 같다. 목록의 "시작"을 다시 누르면 표시가 없어진다.

### 54. 누적 시간 (`totals.py`, `web.py`)
- `activity`에서 `category='task'`인 틱을 할 일별로 세어 `interval_sec`를 곱한다. 오늘 0시부터, 이번 주 월요일 0시부터, 전체. LLM, 앞뒤 규칙으로 정한 틱도 `activity`에 있으므로 센다.
- 표기: "1시간 40분", "8시간", "12분", "0분" (분 아래는 버림, 날 단위로 바꾸지 않음).
- 지금 하는 일: `이름, N분째, 오늘 …, 이번 주 …, 총 …`
- 목록 각 줄: 작게 `이번 주 …, 총 …`. 기록이 없는 줄에는 보이지 않는다.
- 누적은 화면을 새로 고칠 때 갱신된다.

### 합격 기준 (`tests/test_auto_start.py`, `tests/test_totals.py`, 가짜 데이터만)
1. 제목으로 60틱은 그대로, 61틱에 잡힌다. 연결된 파일로도 잡힌다. "분째"의 기준은 첫 틱이다.
2. 중간에 휴식과 다른 화면과 긴 빈틈이 끼면 다시 센다. 규칙 7, 8 틱을 판단기(가짜 LLM, 앞뒤)가 할 일로 바꿔도 잡히지 않는다.
3. 이미 시작한 일은 그대로다. 끝낸 직후에는 잡히지 않고 다시 5분이 지나야 한다. 기록기를 새로 만들어도 이어 센다.
4. 페이지에 "자동으로 시작됨"과 "끝내기". 직접 시작하면 표시가 없다. 열기 기록이 없고 평가 기준 2의 수가 0이다.
5. 손으로 계산한 오늘과 이번 주와 총과 같다. 휴식과 자리 비움과 다른 할 일은 빠진다.
6. "시작"을 다시 눌러도, 저장소를 다시 열어도 누적은 같고 "분째"만 0부터다.
7. 목록 각 줄의 표기, 기록 없는 줄은 없음.
8. 기존 테스트 전부 통과.

### 한계
- `wipe`는 `activity`를 지우므로 누적도 0이 된다.
- `interval_sec`를 바꾸면 지난 누적도 새 간격으로 계산된다.
- 잠깐 다른 창을 봐도 자동 시작은 처음부터 다시 센다.

## DeskMate 9단계 보완 — 자동 시작의 끊김과 "끝내기" 뒤 (53)

위 9단계의 "다른 틱이 하나라도 끼면 처음부터", "끝낸 뒤에도 5분 넘게 이어지면 다시 잡힌다"를 아래로 바꾼다.

- 이어지는 구간: 그 할 일의 확실한 틱 사이에 다른 틱이 1분 이하(5초 간격이면 12틱)면 이어진 것으로 본다. 13틱부터는 처음부터 센다. 끼어든 틱은 5분에 넣지 않는다. 확실한 틱의 합이 5분을 넘으면 잡는다.
- "N분째"는 지금처럼 구간의 첫 틱부터 센다 (끼어든 시간 포함).
- 일시정지와 기록기 꺼짐으로 틱 자체가 3간격 넘게 비면 지금처럼 처음부터 센다. 절전 빈칸을 채운 틱은 다른 틱이다.
- "끝내기"를 누른 할 일은 30분 동안 세지도 잡지도 않는다. 30분이 지나면 처음부터 5분을 센다.
- 30분 안이라도 그 할 일이 아닌 것(다른 할 일, 휴식, 공부, 자리 비움, 제외, 꺼짐)이 5분 넘게 이어진 뒤 돌아오면 풀리고, 돌아온 틱부터 센다 (결정함). 그 사이 그 할 일의 틱이 하나라도 있으면 5분을 다시 잰다.
- 다른 할 일은 막지 않는다. 막힌 할 일도 "시작" 버튼은 그대로 되고, 누르면 풀린다.

### 합격 기준 (`tests/test_auto_start.py`)
1. 12틱 끼임은 이어지고 13틱은 처음부터. 끼어든 틱을 빼고 61번째 확실한 틱에 잡힌다.
2. 끝낸 뒤 30분 동안 같은 화면이면 잡히지 않고, 그 뒤 5분이 넘어야 잡힌다.
3. 끝낸 뒤 휴식과 자리 비움, 공부, 다른 할 일 61틱 뒤에는 다시 61틱에 잡힌다. 60틱이면 잡히지 않는다.
4. 막힘은 기록기를 새로 만들어도 남고, 다른 할 일은 잡힌다.
- 기존 기대값 중 이번 요청과 어긋나는 둘을 바꾼다: "1틱 끼면 처음부터"(→ 13틱), "끝낸 뒤 61틱이면 다시 잡힘"(→ 합격 기준 2).

## 화면 다시 만들기 (39, `DESIGN.md`)

### 범위와 순서
1. ① 메인 창, 설정, 질문 표시, 글꼴, 트레이 아이콘, 앱 창
2. ② 작업 환경 창 빼기 (①, ②는 2026-12-04까지)
3. ③ 캘린더와 스크린타임 창, ④ 아이콘 보기: 시간이 남으면. **따로 계획해서 다시 묻는다.**

①, ②는 각각 테스트 커밋(실패 확인) → 구현 커밋으로 한다.

### 하지 않는 것
- 오늘 계획과 실제로 한 일, 작업 시간 배치, 작업 조건 화면.
- 알림 설정 화면(`config.toml`에 두고 "설정 파일 열기"로 고친다).
- ③이 생기기 전에는 맨 아래 "캘린더, 스크린타임"을 넣지 않는다.

### ① 메인 창
- 위 칸: 하는 일이 있으면 이름("자동"), `00:11:01` 타이머(1초마다), 오늘과 이번 주와 총, [끝내기]. 없으면 "지금 하는 일 없음", 지금 상태, 오늘과 이번 주 공부 시간. 공부 모드면 "공부 모드 중"과 [끄기]. "시작" 결과 문구와 일시정지 상태도 여기.
- 목록: 이름, 설명 줄(D-n, "아까 하던 것", "직접 추가", 과목, [임시], 이번 주와 총), 버튼 하나. 순서는 이어할 일 → 마감 가까운 순 → 나머지. 하루가 안 남은 D-n은 빨강. 지금 하는 일은 연한 민트. 목록만 스크롤.
- 줄마다 완료 체크(`POST /done`, `/undo`). 오늘 직접 체크한 일은 목록 맨 아래에 체크된 채 남아 해제할 수 있고 [시작]은 없다. 지금 하는 일을 체크하면 끝내기도 한다. LMS 제출로 끝난 일은 보이지 않는다.
- 이어할 일은 [이어하기]이고 지금처럼 `/resume`(닫힌 창만)을 보낸다. 나머지는 `/start`.
- 줄에 마우스를 올리거나 키보드 초점이 가면 열릴 항목 칩. 없으면 "아직 배운 창 없음". 제외 단어가 든 항목은 안 보인다.
- 아래: [+ 추가], [그냥 공부 시작]. 누르면 지금의 입력 칸(제목, 마감, 과목 / 제목, 공부 모드)이 펼쳐진다.
- 맨 아래: "관리: 보통". 누르면 셋 중에 고른다.
- 질문: 타이머 자리에 "제안" 또는 "물어볼 게 있어요". 버튼은 지금과 같다. 답할 때까지 남는 반복 일 후보(하나씩)와 "다시 열기"는 타이머를 가리지 않고 그 아래에 둔다.
- 열린 창은 `/state`를 주기적으로 읽어 바뀐 때만 새로 고친다. 입력 칸을 쓰는 중에는 새로 고치지 않는다.
- 스타일과 스크립트는 해시로만 허용한다. 글꼴과 `/state`는 자기 주소만(`font-src`, `connect-src 'self'`). 바깥 주소는 없다.

### ① 설정 (`/settings`, [← 돌아가기])
- 관리 정도, 일시정지/다시 기록, 반복 일 목록([맞다], [아니다], [그만 챙기기]).
- 설정 파일 열기: `config.toml`을 메모장으로 연다. 화면은 내용을 읽지 않는다. 파일이 없으면 알려준다.
- LMS 마지막 동기화 시각, 로컬 AI 상태(보기만, 키는 표시하지 않는다).
- 결정 기록, 정답 붙이기.
- 글만 있는 화면: 단축키 안내(설정값), 무엇을 기록하나요, DeskMate 정보(버전, 글꼴 라이선스).
- 기록 전부 지우기: 빨강, 확인 화면 한 번 더. CLI `wipe`와 같다(할 일과 LMS 내용은 남는다). 일시정지 상태는 남는다.

### ① 글꼴, 트레이, 앱 창
- Neo둥근모 woff2/ttf와 OFL 라이선스를 `assets/fonts/`에 넣고 서버가 준다.
- 트레이: 일시정지 `tray_pause` > 공부 모드 `tray_study` > `tray_rec`. 단축키, CLI로 바꿔도 몇 초 안에 따라간다. 파일을 못 읽으면 기본 아이콘.
- 앱 창: Edge `--app=` 360×600. 트레이와 단축키가 연다. 제목이 정확히 `DeskMate 할 일`인 창이 있으면 앞으로 가져온다. Edge가 없으면 기본 브라우저.
- 창 제목은 그대로여서 기록과 학습에서 지금처럼 빠진다.
- 알림 클릭: `HKCU\Software\Classes\deskmate`에만 등록한다. `install-autostart`가 등록하고 `uninstall-autostart`가 지운다. 명령은 `pythonw scripts/open_window.pyw`이고 주소의 글자는 넘기지 않는다. 등록이 없으면 지금처럼 브라우저 탭. 복잡해지면 등록을 빼고 알린다.

### ② 창 빼기
- 뺀 항목은 `env_removed` 테이블(할 일, 종류, 항목, 직접/자동, 뺀 시각, 되돌린 시각)에 남긴다. 되돌려도 행은 지우지 않는다. `wipe`는 지운다.
- 빠진 항목은 `launcher.targets`에서 걸러 [시작], [이어하기], 알림, MCP 모두에서 열지 않는다. 학습 기록과 "지난번 창 전부"(평가 기준 2의 비교 대상)는 그대로다.
- 직접 ✕: 모든 칩(파일, 프로그램, 웹 탭, LMS 페이지). 누른 직후 그 자리에 "뺐어요 ↺"가 남아 되돌릴 수 있고, 10초가 지난 뒤 화면을 새로 그리면 사라진다.
- 알아서 빼기: 파일과 프로그램만. 그 할 일에서 그 항목을 DeskMate가 연 최근 "시작"(목록과 알림 버튼) 3번 중 2번을 1분 안에 닫았으면 뺀다. 닫힘 판단은 `launch_metrics`와 같다. 일시정지와 중지가 낀 것, 이어하기, 저절로 연 것은 세지 않는다.
- 자동으로 뺀 칩은 그 할 일의 다음 "시작"까지 흐리게 "자동으로 뺐어요 ↺". ↺로 되돌리면 그 뒤의 "시작"부터 다시 센다.
- 웹 탭은 지금 방식 그대로다.

### 합격 기준 (가짜 데이터, 네트워크, 8765, 실제 레지스트리, 브라우저, 트레이 없음)
| # | 기준 |
|---|---|
| U-1 | 위 칸의 세 상태, 타이머 형식, 자동 표시, 누적, 끝내기, 끄기, 결과 문구 한 번 |
| U-0 | 완료 체크와 해제, 지금 하는 일 체크, 토큰 검사 |
| U-2 | 설명 줄, 순서, 빨강, 지금 하는 일 표시, [시작]/[이어하기]와 보내는 주소, 이스케이프 |
| U-3 | 지금 있는 모든 POST의 버튼이 메인 창이나 설정에 있다 |
| U-4 | 질문 표시와 버튼, 답하면 사라짐, `/state`는 바뀔 때만 달라지고 제목을 담지 않음 |
| U-5 | CSP: `unsafe` 없음, 해시 일치, 바깥 주소 없음. 글꼴 제공, 라이선스 파일 있음 |
| U-6 | 설정의 각 항목. 지우기는 확인 없이는 안 지움. POST는 토큰, Host 검사 |
| U-7 | 상태별 트레이 아이콘 |
| U-8 | 앱 창: 있으면 앞으로, 없으면 열기, Edge 없으면 기본 브라우저 |
| U-9 | 등록과 삭제가 HKCU만. 등록 여부에 따른 알림 주소 |
| X-1 | 직접 ✕: 모든 종류가 빠지고 [시작], [이어하기]에서 안 열림. 기록이 남음 |
| X-2 | 3번 중 2번이면 빠짐. 1번, 웹, LMS, 세지 않는 "시작"으로는 안 빠짐 |
| X-3 | 흐린 칩은 다음 "시작"까지, ↺ 뒤에는 다시 셈 |
| 회귀 | 전체 테스트와 `/verify` |

수동 확인: 실제 화면 모양, 앱 창 크기와 앞으로 가져오기, 트레이 아이콘, 알림 클릭.

### 표시 형식만 바꾸는 기존 테스트 (승인됨, 확인 내용은 그대로)
- `test_web_now.py`: "지금 하는 일: …", "N분째", `data-sec`, "공부 모드 켜짐", `<ul>` 앞 위치, `<mark>`.
- `test_totals.py`: 지금 하는 일 줄의 문구와 "N분째".
- `test_web_intervene.py`: [그만 챙기기]를 확인하는 화면이 설정으로 바뀜.
- 그 밖에 깨지는 것이 나오면 형식 문제만 고치고, 기대값이 바뀌면 묻는다. 보고에 전부 적는다.

### 질문 유지
- 지금대로 15분 안에 창을 열면 다시 보이고, 지나면 무시로 센다.

## 표시 다듬기 (39, 새 기능 없음)

| # | 기준 (`tests/test_ui_display.py`) |
|---|---|
| D-1 | 과목 이름에서 앞의 학기와 캠퍼스 표시, "(영강)", 괄호 안 영어 이름, "-NN분반"을 뗀다. 화면 표시만이고 저장값과 분류는 그대로다 |
| D-2 | 줄의 설명은 "D-6  과목" 한 줄(마감 날짜와 시각은 뺀다) |
| D-3 | 이번 주와 총이 모두 0분이면 그 줄을 숨긴다 |
| D-4 | 하는 일이 없으면 위 칸에 항상 지금 상태 |
| D-5 | 제목 "DeskMate", 파비콘 `tray_rec.ico`. 창 목록에서 빼는 것은 브라우저의 DeskMate 화면만 |
| D-6 | 새로 연 앱 창은 360×600으로 맞춘다(Edge 가 `--window-size`를 무시할 수 있다) |

## 6. 할 일 목록 세 칸 (39, 표시)
- "오늘": 마감이 오늘과 내일(지난 것 포함), 오늘이 차례인 확인된 반복 일, 오늘 추천이 있는 일, 이어할 일, 오늘 체크한 일. 순서는 이어할 일 → 마감순과 반복 일 → 추천을 채운 일 → 체크한 일.
- "이번 주": 마감이 2~7일 뒤. "길게 하는 일": 나머지. 한 일은 한 칸에만, 겹치면 "오늘".
- 칸마다 제목과 개수. "이번 주"와 "길게 하는 일"은 접고 펼 수 있고(`POST /fold`) 설정에 저장한다.
- 할 일이 아닌 반복 일(파일, 프로그램, 사이트)은 [시작]이 있는 줄(`POST /routine/start`). 사이트는 주소를 저장하지 않아 브라우저만 켠다. 할 일 반복 일은 그 할 일 줄이 "오늘"에 온다.
- 기존 기대값 변경(승인): `test_ui.py::test_check_and_uncheck`의 줄 순서.

합격 기준 (`tests/test_ui_groups.py`): G-1 칸 나누기와 개수, 겹치면 오늘. G-2 접기가 다시 열어도 유지. G-3 반복 일 줄과 [시작], 오늘이 아니거나 확인 전이면 없음, 토큰 검사.

## 7. 목표 시간과 오늘 추천 (LLM 없음)
- 비슷한 코드 확인: 마감 위험(`decide.at_risk`)은 고정 2시간 기준이라 쓰지 않는다. 누적 시간은 `totals`를 쓴다.
- 목표 시간(선택, 시간 단위)은 [+ 추가]에서 넣고, 줄의 "목표"에서 고치거나 비워 지운다. `todo_goals` 테이블(할 일 내용이라 기본 `wipe`는 남긴다).
- 추천 = (목표 − 어제까지 누적) ÷ 남은 날(오늘과 마감일 포함), 30분 단위로 올림. 어제까지로 계산해 하루 동안 값이 바뀌지 않는다.
- "오늘 1시간 추천, 20분 함". 채우면 "오늘" 칸의 아래(체크한 일 위)로.
- 마감이 없으면 추천하지 않고 "목표 N, 누적 M"만. 마감이 지났거나 목표를 이미 채웠으면 추천 없음.

합격 기준 (`tests/test_goal.py`): P-1 계산. P-2 넣기, 고치기, 지우기와 잘못된 값 거절. P-3 문구, 칸, 순서. P-4 `wipe`.

## 8. 색 테마
- 설정에서 넷 중 하나(`POST /theme`): 민트회색(기본, 지금 색), 애쉬그레이, 블랙+라임, 크림. 설정에 저장한다.
- 색만 바꾼다(CSS 변수). 모든 화면이 같은 틀(`_document`)을 쓰므로 나중의 캘린더와 스크린타임 창에도 적용된다. 새 창은 이 틀을 써야 한다.
- 마감 빨강은 테마마다 바탕과 강조 칸에서 대비 4.5 이상.

합격 기준 (`tests/test_theme.py`): C-1 고르고 유지, 잘못된 값과 토큰 거절. C-2 모든 화면에 적용. C-3 지정한 색. C-4 빨강 대비. C-5 배치와 글꼴 규칙은 테마별로 다르지 않음, CSP 해시.

## DeskMate 창이 맨 앞인 시간 제외

### 확인: 기존 기록 제외를 재사용할 수 있다
제외 틱은 시각과 "기록 제외"만 저장하고, 분류가 비어 이어하기와 반복 일, 누적, 정답 표본과 평가에서 빠지며 그동안 제안을 보내지 않는다. 새 방식을 만들지 않고 `Recorder.tick`의 제외 조건에 `windows.is_own_window`(맨 앞 창)를 더한다.

- 화면 표시를 위해 그 틱의 `reason`만 `own`으로 남긴다(프로그램과 제목은 저장하지 않는다). 위 칸 상태는 `own` 틱을 건너뛰고 직전 상태를 보여준다. 제외 단어에 걸린 틱은 지금처럼 "기록 제외".
- 기존 제외와 같아서 생기는 것: 이어지던 휴식 시간은 DeskMate를 보면 다시 0부터 센다. DeskMate를 맨 앞에 둔 채 자리를 비우면 "자리 비움"이 아니라 "기록 제외"로 남는다.

| # | 기준 (`tests/test_own_window.py`) |
|---|---|
| O-1 | DeskMate 창 틱은 프로그램, 제목, 소리, 분류를 저장하지 않는다. 같은 제목의 편집기 창은 기록한다 |
| O-2 | 하던 일은 유지되고 누적에 더하지 않는다. 휴식 판단과 제안이 없다 |
| O-3 | 위 칸은 직전 상태 |

## DeskMate 창은 "투명" (앞의 "기록 제외" 방식을 대신한다)
DeskMate 창이 맨 앞인 틱은 프로그램, 제목, 소리를 저장하지 않지만 흐름을 끊지 않는다.

- 입력이 있는 틱: 분류를 비우고 `reason="own"`. 입력이 없는 틱: 보통의 "자리 비움".
- 판단(`judge`), 작업 동반과 정답 표본과 누적에 넣지 않는다. 맨 앞인 동안 제안과 알림을 보내지 않는다.
- 이어지던 휴식은 계속 센다. 자동 시작의 이어지는 구간, 자리 비움 확인 질문(1시간)도 끊지 않는다.
- 열린 창 추적을 계속한다(1분 안에 닫음, 알아서 빼기, 기준 2).
- 자리 비움 뒤 첫 입력이 DeskMate이면 돌아온 것으로 보고 창에만 [이어하기]를 띄운다. 윈도우 알림은 보내지 않는다(결정).
- 쉬기 시작한 뒤 이미 그 할 일을 [시작], [이어하기] 했으면 이어하기를 다시 만들지 않는다.
- 크림 테마 버튼은 `#b06026`(흰 글자 대비 4.5 이상).
- 기존 기대값 변경(요청에 따름): `test_own_window.py`의 저장되는 presence, `test_theme.py`의 크림 버튼 색.

| # | 기준 (`tests/test_own_window.py`) |
|---|---|
| W-1 | 휴식과 자리 비움이 DeskMate를 사이에 두고 이어진다. 자리 비움 질문 |
| W-2 | 앞이 DeskMate인 채 [시작]: 새로 연 창, 이미 열려 있던 창, 1분 안에 닫음, 알아서 빼기 (기준 2) |
| W-3 | 자리 비움과 휴식 뒤 [이어하기]가 뜨고, 눌러 연 것이 기준 3에 잡히며 다시 묻지 않는다 |
| W-4 | 판단과 정답 표본에 없고 제안이 없다 |

## ③ 캘린더와 스크린타임 창 (39 [선택])

### 공통
- 맨 아래 줄 왼쪽에 "캘린더, 스크린타임". 누르면 `POST /window`가 앱 창을 연다(이미 있으면 앞으로, 360×600).
- 주소 `/calendar`, `/screentime`. 제목 "DeskMate 캘린더", "DeskMate 스크린타임". 같은 화면 틀(`_document`)이라 테마가 적용된다.
- `windows.is_own_window`가 두 제목도 DeskMate 화면으로 본다(투명 처리, 창 목록에서 뺌).
- 자바스크립트 그림 도구나 바깥 자원 없이 HTML과 CSS로 그린다. 막대 길이는 CSP를 지키게 인라인 style 대신 정해 둔 클래스(1% 단위)를 쓴다.

### 캘린더
- 이번 달만, 월요일 시작. 오늘 칸은 테마의 버튼 색으로 채운다.
- 칸에 마감 있는 할 일과 확인한 반복 일의 짧은 이름. 두 개를 넘으면 "+N"을 눌러 펼친다.
- 마감을 누르면 `/start`와 같다. 끝낸 일은 취소선이고 누를 수 없다. 반복 일은 보기만 한다.
- 제외 단어가 든 이름은 보이지 않는다.

### 스크린타임
- [일|주]: 오늘 / 이번 주 월요일부터.
- 분류별(할 일, 공부, 휴식, 자리 비움, 기록 제외)과 프로그램별(상위 8개와 "그 밖") 막대, 시간 표시. 휴식은 회색.
- 자리 비움은 프로그램별에 넣지 않는다. 기록 제외는 이름 없이 "기록 제외"만.
- LLM이나 앞뒤로 정한 분류도 저장된 최종 분류를 그대로 쓴다.

### 합격 기준 (`tests/test_calendar.py`, `tests/test_screentime.py`)
| # | 기준 |
|---|---|
| K-1 | 이번 달 칸, 오늘 표시, 마감과 확인한 반복 일, "+N", 이스케이프, 제외 단어 |
| K-2 | 마감을 누르면 시작. 끝낸 일은 못 누름. 토큰, Host 검사 |
| S-1 | 손으로 계산한 작은 데이터의 일과 주 분류별, 프로그램별 시간 |
| S-2 | 제외 틱의 이름 없음. 창 제목은 화면에 없음 |
| W-1 | 창 열기: 앞으로 가져오기, 새로 열기, 두 제목의 DeskMate 화면 판별 |
| 공통 | 테마 적용, CSP, 전체 회귀와 `/verify` |

### 정할 것
1. 스크린타임에서 DeskMate를 보던 시간(프로그램과 분류가 비어 있음)을 어떻게 보일지.
2. 매일과 평일 반복 일을 캘린더 칸마다 보일지.
3. 지난달과 다음 달 넘기기를 넣을지(`DESIGN.md`에는 이번 달만).

## 써 보고 고치기 (가, 나, 다)

### 가. 할 일 편집
- 줄의 제목 부분(제목과 설명)을 누르면 그 줄 아래에 편집 칸이 열린다(`<details>`). 마우스를 올려 펼치는 방식은 없앤다.
- 편집 칸: 이름(`POST /rename`), 목표 시간, "시작하면 열리는 창"(✕, ↺), [삭제], [닫기]. 편집 칸에서 누른 뒤에는 그 줄이 열린 채 돌아온다.
- LMS 이름 바꾸기는 `todo_names`에 저장해 동기화해도 남는다. 분류는 바꾼 이름과 원래 이름을 모두 비교한다.
- 삭제(`POST /delete`)는 확인 화면을 거친다. LMS는 `todo_hidden`에 숨김으로 기억하고, 직접 넣은 일은 지운다. 작업 시간과 분류 기록은 남는다. 하던 일이면 끝낸다. 그 할 일의 반복 일은 보이지 않는다.

### 나. 목록 모양
- 칸 제목은 제목 줄 색의 띠, 개수는 오른쪽. 줄 제목은 한 줄에서 "…". 둘째 줄은 "D-n  과목"만(승인: "직접 추가", "아까 하던 것" 삭제). 누적과 추천 줄은 그 아래에 남는다.
- "길게 하는 일"은 처음에 접혀 있다. 기존 테스트는 `conftest`에서 펼친 상태로 둔다(승인).

### 다. 과목 이름
- 괄호 안에 한글이 없고 영문자가 있으면 뗀다. 전각 괄호, 특수 공백, 따옴표, 대시도 포함한다. `(II)` 같은 로마 숫자만은 지금처럼 남긴다.

| # | 기준 |
|---|---|
| 가 | `tests/test_edit.py`: 편집 칸, 이름 유지, 삭제 확인, 숨김, 기록 보존, 토큰 검사, 열린 채 돌아옴 |
| 나 | `tests/test_ui_list.py`: 띠와 개수, 말줄임, 둘째 줄, 처음 접힘 |
| 다 | `tests/test_course_name.py` |

## ③ 결정 (2026-12-05)
1. 스크린타임에서 DeskMate를 보던 시간은 뺀다.
2. 요일 반복 일만 칸에 넣고, 매일과 평일 반복 일은 달력 아래에 한 줄.
3. ◀ ▶로 지난달과 다음 달을 넘긴다(`/calendar?month=YYYY-MM` 대신 `/calendar/YYYY-MM`).

## 강제 종료 뒤 자동 복구와 감시 로그 (9)

감시 프로그램까지 밖에서 종료되면(최적화 프로그램 등) 로그온 전까지 다시 켜지지 않았다.

- 작업 `DeskMate`(로그온, `supervise`)는 그대로 둔다.
- 작업 `DeskMate-revive`를 더한다: 5분마다 `supervise --revive`. 이미 떠 있으면 아무것도 하지 않는다.
- `stop`은 "사용자가 중지함"을 저장한다. `--revive`는 이 표시가 있으면 아무것도 하지 않는다. `--revive` 없는 `supervise`(로그온, 수동)와 `run`은 표시를 지운다.
- `data/supervisor.log`에 시각과 함께 감시 시작, 기록기 시작, 종료 코드, 재시작 대기를 남긴다. 창 제목, 경로, 오류 문구는 남기지 않는다.
- `install-autostart`는 두 작업을 만들고 `uninstall-autostart`는 둘 다 지운다.

### 합격 기준 (`tests/test_revive.py`, 실제 작업과 프로세스 없음)
1. 복구 작업 XML: 5분(`PT5M`) 반복 트리거, 인자 `-m deskmate supervise --revive`.
2. 설치는 두 작업을 만들고, 제거는 둘 다 지운다.
3. 중지한 뒤 `--revive`는 기록기를 띄우지 않는다. `supervise`는 표시를 지우고 띄운다.
4. 로그에 기록기 시작, 종료 코드, 대기 시간이 남는다.

## 비슷한 이름 이어서 학습 (써 보고 바꾸기 가)

- 앞부분: 이름에 "-", "_"가 있으면 첫 번째 것 앞까지(그 안의 숫자는 둔다). 없으면 끝에 붙은 숫자를 뗀다. 대소문자는 무시하고, 두 글자 미만이면 찾지 않는다.
- 대상: 배운 창(파일, 프로그램, 웹)이 없는 할 일. 후보: 앞부분이 같고 배운 창이 있는 다른 할 일(끝낸 일 포함, 임시 제외). LMS 과제는 같은 과목 안에서만. 여럿이면 가장 최근에 작업한 것.
- 화면의 [시작]에서만 "○○은 △△와 비슷해 보여요. 같은 창으로 열까요?" [맞아] [아니야]. 답하기 전에는 시작하지 않는다. 알림, 이어하기, MCP는 묻지 않는다.
- 맞아: 그때의 후보 창 목록(뺀 항목 제외, LMS 페이지 제외)을 복사해 두고 시작한다. 파일과 프로그램은 새로 배운 것과 합친다. 웹은 새 할 일에 작업 구간의 탭이 생기면 그것만 쓴다. 후보가 나중에 배운 것은 넘어오지 않는다.
- 아니야: 그냥 시작하고 다시 묻지 않는다. 답 없이 닫으면 다음 [시작]에서 다시 묻는다.
- 기록: 표 `similar_asks`(물은 시각, 할 일, 후보, 답, 답한 시각, 물려받은 목록). 기록 지우기에 포함된다.

### 합격 기준 (`tests/test_similar.py`)
1. 앞부분: "과제-1"→"과제", "영어공부-day1"→"영어공부", "Homework 12"→"homework", "week14"→"week", "CS101-과제"→"cs101".
2. [시작]이 질문을 보이고 시작하지 않는다. 맞아면 후보의 파일이 열리고 답이 남는다.
3. 아니야면 시작하고 다시 묻지 않는다.
4. LMS 과제는 다른 과목의 후보를 찾지 않는다.
5. 배운 창이 있는 할 일은 묻지 않는다. 맞아 뒤 후보가 배운 것은 넘어오지 않는다.

## 메인 창의 탭 (써 보고 바꾸기 나)

- 맨 아래 줄의 왼쪽을 [할 일] [캘린더] [스크린타임] 탭으로 바꾼다. 관리 정도는 같은 줄 오른쪽에 둔다.
- 탭은 `POST /tab`으로 고르고 설정에 저장한다. `/`는 고른 탭을 보인다. 창 제목은 모두 "DeskMate".
- 위 칸, 목록, [+ 추가], [그냥 공부 시작]은 할 일 탭에만 있고 모양은 그대로다. `/calendar…`, `/screentime…` 주소도 같은 창 틀(탭 포함)로 보인다.
- 따로 뜨던 창(`POST /window`)은 없앤다.

### 합격 기준 (`tests/test_tabs.py`)
1. `/`에 세 탭이 있고 `/window`는 404.
2. 캘린더 탭을 고르면 `/`가 달력이고, 다시 열어도 유지된다. 할 일로 돌아오면 목록과 추가가 보인다.
3. 없는 탭은 400.
- 기존 기대값 변경(승인): 캘린더와 스크린타임의 창 제목은 "DeskMate".

## 할 일별 스크린타임 (써 보고 바꾸기 다)

- [일|주] 아래에 할 일별 막대(긴 시간 순, 긴 이름은 "…").
- 그 아래에 "그냥 공부", "휴식", "자리 비움", "분류 못 함"을 한 줄씩(0이면 생략). "기록 제외"는 보이지 않는다.
- "그냥 공부"는 분류 `study`와 제목이 "그냥 공부"인 임시 할 일을 합친다. 할 일을 알 수 없는 `task` 틱은 "분류 못 함".
- 지운 할 일은 "지운 할 일", 제목에 제외 단어가 있으면 "그 밖의 할 일".
- 프로그램별은 맨 아래 접힌 "▸ 프로그램별 보기".

### 합격 기준 (`tests/test_screentime.py`, 기대값 변경 승인)
1. 할 일별 `data-kind="todo"`, 나머지 줄 `data-kind="category"`. "기록 제외" 없음.
2. "공부"는 "그냥 공부" 줄. 프로그램별은 `<details>` 안.

## 자동 분류가 "할 일"일 때의 위 칸 (써 보고 바꾸기 라)

- [시작]을 누르지 않았는데 최근 분류가 할 일이면, "지금 하는 일 없음"과 00:00:00 대신 "○○ 하는 중인 것 같아요"와 [이걸로 시작](그 할 일의 [시작]과 같은 `POST /start`).
- 할 일을 특정할 수 없으면(없거나 끝남과 지움) "할 일 중인 것 같아요"만, 버튼 없이.
- 공부 시간 줄(오늘, 이번 주)은 남긴다.

### 합격 기준 (`tests/test_guess.py`)
1. 특정되면 문구와 버튼, 00:00:00 없음. 버튼의 요청으로 시작된다.
2. 특정 못 하면 문구만.
- 기존 기대값 변경(요청): `test_ui_display`의 "할 일 하는 중".

## ④ 아이콘 보기와 DeskMate 아이콘 바꾸기

공통: png, jpg만, 5MB 이하(4천만 화소 이하). 다시 저장해 부가 정보(EXIF)는 버린다. `data/icons/`에만 두고 `.gitignore`에 적는다. 이미지 처리는 Pillow(새 의존성, 설치 확인 필요).

### 1. 아이콘 보기
- 설정의 보기 방식 [목록]/[아이콘](`POST /view`), 설정에 저장.
- 세 칸과 접기는 그대로. 칸마다 아이콘 격자: 그림, 이름(길면 "…"), 짧은 상태(하는 중 / D-n / 끝남). 누르면 [시작](이어할 일은 [이어하기])과 같다. 반복 일도 같은 모양.
- 칸 아래 "⋯"를 열면 목록과 같은 편집 칸(아이콘 보기에서도 편집 칸에 닿게).
- 편집 칸의 [아이콘 바꾸기](`POST /icon`, "원본 그대로" 선택), [기본으로 되돌리기](`POST /icon/reset`). 가운데를 정사각형으로 자르고 기본은 32×32.
- 할 일을 지우거나 `wipe --all`이면 그 아이콘도 지운다.

합격 기준 (`tests/test_icon_view.py`): 보기 유지, 세 칸, 시작 요청, 자르기, 32×32, 원본, 되돌리기, 거절(그림 아님, 5MB 초과, GIF, 토큰), 삭제 때 파일 정리.

### 2. DeskMate 아이콘
- 설정에서 사진 한 장(`POST /appicon`), [기본으로 되돌리기](`POST /appicon/reset`).
- 상태 3가지의 .ico(16, 32)를 만든다. 오른쪽 아래 점: 기록 중 #7a828b, 일시정지 #a39c95, 공부 모드 #8fb8aa. 일시정지가 우선.
- 트레이는 2초 안에 따라간다. 파비콘 주소에 상태와 버전을 넣어 새로 읽게 한다. 기본일 때는 지금 그대로.

합격 기준 (`tests/test_app_icon.py`, 실제 트레이 없음): 파일 크기와 점 색, 파비콘이 상태를 따름, 트레이가 읽을 파일, 되돌리기, 거절.

## 쓴 프로그램도 작업 환경에 (20)

소리를 낸 프로그램만 넣어서, 소리 없이 계속 쓴 프로그램이 빠졌다.

- 최근 작업 구간(30분 넘게 끊기면 다른 구간) 3번에서 그 할 일로 분류된 틱의 10% 이상이고 합쳐서 2분 이상 맨 앞이었던 프로그램을 넣는다.
- 파일이 앞에 있던 틱은 프로그램 시간으로 세지 않는다(전체에는 센다). 추측(LLM, 앞뒤) 틱은 지금처럼 뺀다.
- 윈도우 기본 창(탐색기, 시작과 검색, 잠금 화면, 앱 틀)과 DeskMate(`pythonw.exe`)는 뺀다.
- 소리 조건(전체 틱의 20%)은 그대로. "작업 동반"으로 치는 것은 지금처럼 소리 낸 것만이다.
- 보이는 창이 이미 있으면 다시 열지 않는다. 편집 칸 항목에 ", 열려 있음", [시작] 안내에 "열려 있음: 이름".

### 합격 기준 (`tests/test_used_programs.py`)
1. 10%, 2분을 모두 넘어야 들어간다. 파일 틱, 추측 틱, 기본 창, 4번째 전 구간은 세지 않는다.
2. 소리 없이 쓴 프로그램은 작업 동반으로 기록하지 않는다.
3. 열려 있으면 열지 않고 칩과 안내에 보인다.

## 반복 일 자동으로 켜기 (47, 48)

- 휴식 활동도 후보: 지금 코드는 자리 비움과 기록 제외만 빼므로 바꾸지 않고 테스트로 고정한다.
- 확인된 반복 일마다 "시간 되면 물어보기(기본) / 자동으로 켜기"(`POST /routine/mode`). 반복 일 줄의 편집 칸, 할 일 반복은 그 할 일의 편집 칸, 설정의 반복 일 목록.
- 자동: 그 시각부터 15분 안, 해당 요일에 하루 한 번만 판단한다. 관리 정도와 알림 상한과 공부 중과 조용한 시간과 무관하다. 일시정지면 하지 않는다.
- 수업 시간(`class_times`)이면, 또는 이미 켜져 있으면 열지 않고 그날은 끝낸다.
- 켠 것과 켜지 않은 것 모두 결정 기록에 이유(제목 없이)를 남긴다. 켠 것은 알림 "○○ 켰어요"와 제안 기록(`open`)도 남긴다.
- 자동인 반복 일은 묻지 않는다. 휴식 활동이라고 다르게 표시하지 않는다.

### 합격 기준 (`tests/test_routine_auto.py`, 실제 실행 없음)
1. 휴식으로 분류된 반복이 후보가 된다.
2. 기본은 묻기. 자동이면 그 시각에 한 번 열고 결정 기록이 남는다.
3. 수업 시간, 이미 켜짐, 일시정지, 다른 시각에는 열지 않는다.
4. 화면에서 고르고 되돌릴 수 있다. 확인 전 반복 일은 고를 수 없다. 기록 지우기에 포함된다.

## 주소 모양의 창 제목, 자동 켜기 중 하는 일 (46, 48)

### 주소 제목
- 창, 소리, 탭 제목에 든 주소(`http(s)://`, `file://`, `ftp://`, `www.`, 제목 전체가 `호스트/경로`)는 "(주소)"로 바꿔 저장한다. 뒤의 " - 브라우저 이름"은 남긴다. 제외 단어 검사는 바꾸기 전 제목으로 한다.
- 이미 저장된 것: `clean-titles`(미리 보기만), `clean-titles --yes`(적용). `records`, `audio`, `window_spans`, `web_tabs`의 제목만 바꾸고 행은 지우지 않는다. 적용 뒤 WAL을 비운다.

### 자동 켜기
- [시작]한 할 일(저절로 잡힌 것 포함)이 있거나 공부 모드면 켜지 않고 "○○ 시간이에요. 켤까요?"로 묻는다. 수업 시간, 이미 켜짐이 먼저다. 결정 기록에 이유를 남긴다.

### 합격 기준 (`tests/test_address_titles.py`, `tests/test_routine_auto.py`에 추가)
1. 주소 모양은 "(주소)", 보통 제목은 그대로. 기록에 주소가 남지 않는다.
2. 미리 보기는 바꾸지 않는다. 적용은 제목만 바꾸고 행 수와 시각은 같다.
3. 하는 일과 공부 모드면 열지 않고 묻는다. "지금 시작"을 누르면 열린다.

## 오늘 계획 (써 보고 바꾸기 ⑤-1)

LLM 없이 규칙으로 만든다. 평가 기준 1~5는 `suggestions`, `routines`, `launches` 등을 읽으므로, 계획은 전용 표 `day_plans`와 `decisions`에만 남기고 `suggestions`에는 넣지 않는다.

- 언제: 하루 처음 메인 창(할 일 탭)을 열 때, 그리고 수업이 끝난 뒤 처음 열 때(계획을 지금부터 다시 만든다). 닫은 날은 다시 만들지 않는다. 항목이 없으면 보이지 않는다.
- 재료: 할 일(7일 안 마감이거나 목표 시간의 오늘 추천이 남은 일, 끝난 일과 일정 제외), 확인된 반복 일과 그 시각(고정), `class_times`(피함), `work_hours`(이 안에만 놓는다).
- 시간 길이: 오늘 추천에서 오늘 한 시간을 뺀 값(30분~3시간, 5분 올림). 목표가 없으면 1시간. 항목 사이 10분. 남는 곳에 안 들어가면 30분 이상은 줄여 넣고, 아니면 뺀다. 지금 이전 시각에는 놓지 않는다. 최대 4개, 마감 순.
- 화면(위 칸): `15:00 이산구조 기말 1시간` 줄마다 [왜?](한 줄: `마감 4일, 오늘 추천 1시간, 지난 3일 이 시간에 함`), [이대로 하기] [닫기]. 이대로 한 뒤에는 접힌 "오늘 계획"으로 남는다.
- 이대로 하기: 할 일 항목의 시각(15분 안)마다 알림 "○○ 할 시간이에요". 시각이 되면 위 칸에 같은 문구와 [지금 시작](= `/start`). 이미 그 일을 하고 있거나 수업 중이거나 일시정지면 보내지 않는다. 반복 일 항목은 표시만 한다(알림은 반복 일 쪽이 한다).
- 결정 기록(`decisions`): 이대로 함 / 닫음 / 알림 보냄 / 항목 시간이 지난 뒤 `계획 15:00 my:3 60분, 실제 42분`.

### 합격 기준 (`tests/test_day_plan.py`, 가짜 데이터)
1. 수업과 반복 일과 작업 시간을 피해 마감 순으로 놓고, 안 들어가면 줄이거나 뺀다. 지난 시각에는 놓지 않는다.
2. 이유 문구. 3. 처음 열 때 한 번 만들고, 수업이 끝나면 다시, 닫으면 다시 안 만든다.
4. 알림은 시각에 한 번, `suggestions`는 비어 있다. 5. 결과가 결정 기록에 남는다.

## "왜?"와 이번 주에 배운 것 (써 보고 바꾸기 ⑤-2)

둘 다 이미 있는 데이터와 결정 기록을 꺼내 보이기만 한다. 평가 기준 1~5가 읽는 표는 바꾸지 않는다.

### 왜?
- 제안(자동으로 켜기 포함), 자동 시작, 알아서 뺀 창, 오늘 계획 옆에 작은 [왜?]. 누르면 결정 기록의 이유를 한 줄로 보인다. 꾸밈 없이 사실만.
- 제안: 그 제안의 결정 기록(`suggestion_id`)의 이유. 자동 시작과 알아서 빼기는 결정 기록이 없으므로 새로 남긴다:
  `auto_start` "5분 넘게 같은 할 일로 분류됨", `auto_remove` "최근 3번 중 2번 1분 안에 닫음". 찾을 때는 `observed`(할 일, 종류, 항목)로 찾는다.

### 이번 주에 배운 것 (지난 7일)
- 설정(⚙)에 줄로 보인다. 없는 줄은 뺀다.
  1. `새로 배운 작업 환경: 할 일 N개, 창 M개` (그 할 일에서 전에 연 적 없는 항목)
  2. `반복 일: 찾음 N, 확인 M`
  3. `제안 수락 A/B (P%), 관리 정도 덜|그대로|더` (답한 것 중 "나중에" 제외, 최근 5개로 `decide`와 같은 기준)
  4. `비슷한 이름 물려받기: N`
- 월요일에 처음 창을 열면 위 칸에 같은 줄을 보이고 [닫기]로 닫는다. 그날만, 보일 줄이 없으면 안 보인다.

### 합격 기준 (`tests/test_why_weekly.py`)
1. 위 네 곳에서 [왜?]를 누르면(요약을 펼치면) 결정 기록의 이유가 보인다.
2. 자동 시작과 알아서 빼기가 결정 기록을 남긴다.
3. 이번 주 줄이 위 정의대로 나오고, 7일 밖의 것은 세지 않는다.
4. 월요일에만 위 칸에 한 번 보이고, 닫으면 다시 안 보인다.

## 창 크기, 미니 아이콘, 오늘 계획 고치기 (⑥)

### ⑥-1 창 크기
- 원인: 이미 켜져 있는 Edge에 `--app`을 넘기면 새 프로세스가 아니라 켜져 있는 쪽이 받아서 `--window-size`를 무시하고 저장된 크기(1313×995)로 띄운다. 나중에 `resize_window`로 맞추려 해도 Edge가 저장 크기를 다시 적용해 처음엔 크게 떴다가 바뀐다(측정: 기본 프로필 1313×995, 전용 프로필 첫 화면부터 450×750 = 360×600 @125%).
- 고침: `data/edge-profile`(전용 사용자 데이터 폴더)로 연다. 전용 프로필이면 `--window-size`, `--window-position`이 처음부터 먹는다. 이때는 `resize_window`를 부르지 않는다. 전용 프로필 인자가 없으면 지금과 똑같이 연다(기존 테스트 그대로).
- 기억: DeskMate가 3초마다 창 크기와 위치를 읽어 같은 값이 두 번 이어지면 `data/window.json`에 저장한다(논리 픽셀. 최소화와 화면 밖과 너무 작거나 큰 값은 저장하지 않는다). 다음에 열 때 그 값으로 연다. 없으면 360×600.

### 합격 기준 (`tests/test_window_size.py`)
1. 전용 프로필이면 인자에 프로필, 크기, 저장된 위치가 있고 `resize`를 부르지 않는다. 저장값이 없으면 360×600에 위치 없음.
2. 저장과 읽기가 되고, 망가진 파일이나 범위 밖 값은 기본값.
3. 값이 두 번 이어질 때만 저장, 최소화(None)와 범위 밖은 저장하지 않는다.

### ⑥-2 미니 아이콘
확인한 것(새 설치 없음): 이 컴퓨터의 파이썬에 tkinter 8.6과 Pillow(ImageTk)가 있고, 테두리 없는 창과 항상 맨 앞과 화면 위치 지정이 된다. 브라우저 앱 창은 `IsIconic`(최소화)을 0.5초마다 읽어 알아챈다. 최소화를 알리는 이벤트는 없어 읽기로 한다.

- 별도 프로세스(`python -m deskmate.mini`, 기록기가 시작할 때 띄움, 기록기가 끝나면 따라 끝남)가 0.5초마다 DeskMate 창의 상태를 읽는다: 없음 / 보통 / 최소화 / 숨김.
  - 최소화되면 그 창을 숨겨 작업표시줄에서 없애고(SW_HIDE) 미니 아이콘을 띄운다. 최소화를 알아채고 숨기기까지 최대 0.5초는 작업표시줄에 보일 수 있다.
  - 미니 아이콘을 누르면 창을 다시 보이게 하고 앞으로 가져오고, 아이콘은 숨는다. 트레이 클릭과 단축키도 숨은 창을 되살린다(`focus_window`가 숨은 창도 찾는다).
- 모양: 내가 고른 DeskMate 아이콘(없으면 기본 트레이 아이콘) 56px, 상태 점 색은 트레이와 같다(`app_<rec|pause|study>.ico`). 아래에 지금 하는 일 타이머 `00:11:11`를 작게(하는 일이 없으면 없음). 테두리 없음.
- 끌어서 옮기고 위치는 `data/mini.json`에 기억한다(범위 밖이면 기본 위치). 끌기와 누르기는 3px로 가른다.
- 설정: "미니 아이콘 항상 맨 앞에" 켜기/끄기(기본 켜짐, `POST /mini/top`). 끄면 다른 창 뒤로 갈 수 있다.
- 기록에서 투명: 제목 "DeskMate 미니"인 python 창은 DeskMate 창처럼 기록과 작업 환경 학습에서 뺀다.
- 기존 "아이콘 보기"는 그대로 둔다.

### 합격 기준 (`tests/test_mini_icon.py`)
1. 상태별 동작(숨길지, 아이콘을 띄울지). 2. 상태 점(기록 중/일시정지/공부 모드), 타이머 문구, 아이콘 경로.
3. 위치 저장과 읽기와 범위 밖 처리. 4. 설정 켜기/끄기, 기본 켜짐. 5. 기록에서 투명. 6. 띄우는 명령.

### ⑥-3 오늘 계획 고치기
- 계획 아래에 [고치기](계획을 보이는 동안, 확정한 뒤에도). 누르면 줄마다 [↑] [↓] [✕], 길이 고르기(30분 단위, 30분~4시간), 시작 시각 칸이 나온다. 반복 일 줄은 고칠 수 없다. [+ 넣기]는 할 일 목록에서 아직 계획에 없는 일을 골라 맨 뒤에 넣는다(1시간).
- 순서나 길이를 바꾸면 시작 시각을 다시 계산한다: 순서대로, 수업과 반복 일과 직접 정한 줄을 피해, 작업 시간 안의 가장 이른 빈 곳에(앞 줄 끝 + 10분 뒤부터). 자리가 없으면 "자리 없음"으로 두고 알림은 보내지 않는다. 시작 시각을 직접 고치면 그 줄은 그 시각에 고정(↑ ↓ ✕ 길이를 바꾸면 고정이 풀린다).
- 다 고치면 [이대로 하기]로 확정(알림은 확정한 시각 기준, 바뀐 줄의 알림 표시는 새로 한다). 확정한 뒤에도 [고치기]로 다시 바꿀 수 있다.
- 기록: 표 `plan_versions(day, seq, ts, source, items)`에 DeskMate가 처음 짠 계획(`auto`, 수업이 끝나 다시 짠 것도 새 줄)과 내가 확정한 계획(`user`, 확정할 때마다 한 줄)을 모두 남기고, 결정 기록에 "계획 고침 확정: 처음 N개 → 고친 뒤 M개"를 남긴다. `suggestions` 등 평가 기준이 읽는 표는 그대로.

### 합격 기준 (`tests/test_plan_edit.py`)
1. 보이는 동안 [고치기]가 있고, 누르면 ↑ ↓ ✕ 길이 시작 시각 [+ 넣기]가 나온다. 2. ↑↓, 길이, 빼기, 넣기, 직접 시각이 위 규칙대로 다시 계산된다(잘못된 값은 400, 바뀌지 않음). 3. 고치기 중이 아니면 고칠 수 없다(409). 4. 확정하면 알림이 새 시각에 오고, 처음 계획과 고친 계획이 둘 다 남는다. 5. 확정한 뒤에도 다시 고칠 수 있다.

### ⑦ 미니 아이콘에 질문 알림
- 읽기만 한다. 미니 아이콘은 반응(받아들임과 무시 등)을 기록하지 않는다. 아이콘에서 본 것은 "봤다"로 세지 않고, 답하지 않고 15분이 지나면 지금처럼 "무시"로 센다(평가 기준 5 그대로).
- 숫자: 답을 기다리는 제안과 질문 수(`coach.open_suggestions`, 15분 규칙). 오른쪽 위에 작은 원, 색 `#9a4f47`, 10 이상은 `9+`. 답하거나 15분이 지나면 줄어든다.
- 한 줄: 타이머 자리에 가장 최근 제안의 문구를 24자까지(넘으면 `…`). 관리 정도에 따라 — 조용히: 한 줄 없이 숫자만 / 보통: 제안이 온 뒤 10초 동안 / 빡빡하게: 답할 때까지(15분 안). 한 줄이 없으면 타이머.
- 아이콘을 누르면 원래 창이 열리고, 위 칸에 질문이 먼저 뜬다(지금 동작 그대로).

### 합격 기준 (`tests/test_mini_ask.py`)
1. 숫자가 늘고(질문 생김), 답하거나 15분이 지나면 준다. 2. 관리 정도별 한 줄(조용히 없음, 보통 10초, 빡빡하게 유지). 3. 긴 문구 자르기, 숫자 문구(`9+`). 4. 미니 아이콘 쪽 함수를 불러도 제안과 결정 기록과 평가 기준 5 집계가 그대로. 5. 창을 열면 위 칸 맨 앞에 질문.

### ⑧ 트레이 아이콘과 미니 아이콘 따로 바꾸기
- 설정의 "DeskMate 아이콘"을 "트레이 아이콘"(지금 동작 그대로: `/appicon`, `/appicon/reset`, 파일 `app_<상태>.ico`)과 "미니 아이콘"(새로: `/miniicon`, `/miniicon/reset`, 파일 `data/icons/mini_<상태>.png`) 두 칸으로 나눈다. 칸마다 파일 선택, [바꾸기], [기본으로 되돌리기]. 다시 고르기와 되돌리기는 서로 다른 쪽을 건드리지 않는다.
- 미니 아이콘을 따로 고르지 않았으면 트레이 아이콘(없으면 기본 아이콘)을 따라간다. 고르면 미니만 그 그림이다.
- 미니 아이콘은 56px 그대로(화면 배율로 키우지 않는다). 올린 png의 투명한 부분은 보존해 56px로 줄이고(가장자리 색이 번지지 않게 곱한 알파로 줄인다), 상태 점은 지금과 같은 색과 자리로 그린다. 창에서는 절반 미만으로 투명한 점은 비워 두고 나머지는 불투명하게 하여 그림 모양대로 뜬다. 가장자리가 거칠면 윈도우의 점마다 투명도 창(UpdateLayeredWindow)으로 바꾸는 방법을 제안한다.
- 합격 기준 (`tests/test_mini_icon_files.py`): 1. 올리면 `mini_<상태>.png` 세 개(56px, 투명 보존, 상태 점 색), 트레이 파일은 그대로. 2. 되돌리기는 미니 파일만 지운다(트레이도 마찬가지). 3. 아이콘 고르기: 미니 파일 > 트레이 사용자 아이콘 > 기본. 4. 설정에 두 칸. 5. 잘못된 파일과 토큰 거절, 올리기 크기 제한. 6. 창에 올릴 그림 만들기(`mini.flatten`): 투명한 곳은 키 색, 나머지는 색 그대로.

## ⑨ 캘린더를 작은 창에 맞게 (③ 캘린더의 모양 바꾸기)
- 달력 칸에는 날짜와 작은 네모 점만. 점 하나가 할 일 하나(마감이 그날인 일). 마감까지 하루가 안 남은 일은 탁한 빨강(테마의 `--urgent`), 완료는 흐린 회색, 나머지는 보통 색. 4개가 넘으면 "+n". 칸 안에 이름, 버튼, 폼은 없다.
- 날짜를 누르면(`/calendar/YYYY-MM-DD`) 달력 아래에 그날 목록이 크게 나온다. 줄 모양은 할 일 탭과 같다: 제목 한 줄, "D-n  과목", [시작](완료한 일은 [시작] 없이 흐리게 줄). 요일 반복 일은 그날 목록 아래쪽에 "반복 일, 이름"으로 보인다(칸에는 점을 찍지 않는다). 매일과 평일 반복 일은 지금처럼 달력 아래 한 줄. 처음엔 오늘이 선택돼 있다(다른 달이면 그달 1일).
- 위에 "완료 보기: 켜짐/꺼짐"(`POST /calendar/done`, on=0|1, 기본 켜짐, 유지). 켜면 완료한 일(체크한 일, 낸 LMS 과제)이 점(회색)과 목록(흐리게 줄)에 보이고, 끄면 점과 목록에서 모두 빠진다.
- 오늘 칸은 지금처럼 강조색(`.today`)으로 채우고, 선택한 날은 테두리(`data-pick`)로 표시한다. ◀ ▶ 달 넘기기는 그대로.
- 제외 단어가 든 제목은 그대로 빼고, 모든 마감과 반복 일 이름은 선택한 날 목록에만 나온다.
- 바꾸는 기존 기대값(승인 받음): `test_other_months`, `test_entries`, `test_routines`, `test_press_deadline_starts` — 칸 안의 이름, "+n 펼침", `<s>`, [시작], 반복 일 이름을 위 모양으로. `test_month` 등 나머지는 그대로.

### 합격 기준 (`tests/test_calendar.py`)
1. 칸에는 날짜와 점만(이름과 폼 없음). 점 색: 하루 안 남음=urgent, 완료=done, 4개 넘으면 `+n`. 2. 날짜 링크로 그날 목록(제목, D-n, [시작], 완료는 줄)이 나오고 처음엔 오늘, 선택 칸에 `data-pick`. 3. 완료 보기 끄면 점과 목록에서 빠지고 값이 유지된다. 4. [시작]은 `back=calendar/YYYY-MM-DD`로 돌아온다. 5. 반복 일은 선택한 날 목록에, 제외 단어는 어디에도 없다.

## ⑩ 설정 화면, 켜기/끄기, 지금 하는 일 표시 (⑩-1~7, 8은 아래 별도)
승인받은 기존 기대값 변경: 시작 결과 문구, 하는 일 줄 버튼 개수, 켜기/끄기 글자, 아이콘 줄 제목.

1. **스위치**: 켜기/끄기는 `<button class="switch [on]" role="switch" aria-checked="true|false"><span class="name">이름</span><span class="track"><i class="knob"></i></span></button>` 한 덩어리 폼(이름이나 스위치 어디를 눌러도 바뀜). 각진 모양(2px 숯색 테두리), 켜짐은 테마 버튼 색+손잡이 오른쪽, 꺼짐은 `#c9c3bc`+왼쪽. 대상: 캘린더 "완료 보기", 설정 "미니 아이콘 항상 맨 앞에", 설정 "기록"(켜짐=기록 중, 끄면 일시정지).
2. **칸 버튼 줄**: 관리 정도(조용히/보통/빡빡하게), 보기 방식(목록/아이콘)은 `<div class="row"><span class="name">이름</span><span class="seg">버튼 줄</span></div>`, 고른 칸은 `class="seg on"`(테마 버튼 색). "관리 정도: 보통" 같은 위 글자는 없다.
3. **색 견본**: 테마마다 버튼 하나(`class="swatch [on]"`): 바탕과 제목 줄과 버튼 색 세 줄 띠(`<i class="band b1|b2|b3">`) 아래에 이름, 고른 것은 진한 테두리. 색은 `--<테마>-bg/-title/-button` 변수로만(인라인 스타일 없음).
4. **아이콘 줄**: "트레이 아이콘", "미니 아이콘" 줄마다 지금 아이콘 미리보기(`/preview/tray`, `/preview/mini`), [바꾸기](라벨 안의 숨은 파일 칸, 고르면 바로 올림 `data-auto`), [되돌리기].
5. **묶음**: 색 띠 제목(`<div class="group">`) 순서 "관리"(관리 정도, 기록, 반복 일), "보기"(색 테마, 보기 방식, 미니 아이콘 항상 맨 앞에), "아이콘", "기타"(이번 주에 배운 것, 설정 파일, 연결 상태, 안내 링크, 기록 지우기).
6. **하는 중 버튼**: 지금 하는 일 줄의 버튼은 `하는 중`(`class="go on"`, 테두리, 강조칸 색), 누르면 `/finish`(끝내기와 같음). ▶ 표시는 그대로.
7. **시작 결과 문구** 사실만 짧게: `열 창 없음, 이번부터 기억` / `○○ 시작, 열음: 파일 2개, 페이지 3개` / `○○ 시작, 이미 열려 있음` / `○○ 시작` + `, 못 연 것 N개` / `, 일시정지 중, 시간 기록 안 함` / `, 열려 있음: 이름`. 반복 일 열기: `이름 열음`, `이름: 열려 있거나 못 엶`.

### 합격 기준 (`tests/test_settings_ui.py` + 바꾼 기존 테스트)
각 번호의 위 모양과 동작(눌러서 값이 바뀜), 바뀐 기존 기대값은 `test_calendar`(완료 보기), `test_mini_icon`(맨 앞에), `test_ui`(일시정지 글자), `test_mini_icon_files`(아이콘 줄 제목), `test_web_now`(문구 5곳, 시작 버튼 수).

### ⑩-8 시작 취소
- [시작]이나 [이어하기]로 시작한 지 5분이 안 됐으면 위 칸 [끝내기] 옆에 [취소](`POST /cancel`, key). 5분이 지나면 [취소]는 사라지고 [끝내기]만 남는다. 규칙으로 자동 시작한 일(DeskMate가 연 창 기록이 없는 것)에는 [취소]가 없다.
- 누르면 그 시작은 없던 일: 하던 일을 끝내고(바로 다시 자동 시작하지 않게 막음), 시작한 뒤의 분류를 풀어 누적(오늘과 이번 주와 총)에 넣지 않고(`activity`의 할 일과 분류 비움), 그 시작 때 만든 웹 탭 학습과 파일 연결을 지우고, 그 열기 기록(`launches`)은 `launch_cancelled`에 올려 작업 환경 학습, 알아서 빼기, 평가 기준 2(`source` 시작), 기준 3(`resume`) 집계에서 뺀다(`store.launches()`가 취소된 것을 돌려주지 않는다). 결정 기록에는 action `cancel_start`, 이유 "시작 취소".
- DeskMate가 연 창은 닫지 않는다. 이전 시작과 다른 할 일의 기록은 그대로.

### 합격 기준 (`tests/test_start_cancel.py`)
1. [취소]는 시작 5분 안에만, 열기 기록이 있을 때만. 2. 취소하면 하던 일이 없어지고 누적에서 시작 뒤 시간만 빠진다(그 전 시간은 그대로). 3. 열기 기록이 `store.launches()`, 기준 2, 3 집계에서 빠지고 이전 시작은 남는다. 4. 웹 탭 학습과 파일 연결이 지워진다. 5. 결정 기록에 "시작 취소". 6. 창은 닫지 않는다. 7. 토큰 없음 403, 다른 할 일, 5분 뒤는 409.

### ⑩-9 제안 [지금 시작] 뒤 취소
- 제안의 [지금 시작]이나 목록 [시작]으로 수락한 제안은, 5분 안에 [취소]하면 그 제안 반응에 "수락 후 취소" 표시(`suggestion_cancelled`)를 남긴다. 반응(accept) 글자는 그대로 둔다.
- 기준 5 집계(`suggestion_outcomes`)에서는 표시된 제안을 수락에도 거절에도 넣지 않고 전체와 앞 10번과 뒤 10번에서도 뺀다. 결과에 `cancelled`(뺀 개수)를 따로 돌려주고, eval 보고서 5번 표에 "수락 후 취소(뺌)" 칸으로 보인다.
- 합격 기준(`tests/test_cancel_suggestion.py`): 1. 취소하면 그 제안에 표시. 2. 취소하지 않은 제안과 5분 지난 시작은 표시 없음. 3. outcomes 의 total, accept 에서 빠지고 cancelled 가 센다. 4. 보고서에 개수. 

### ⑩-10 아이콘 [바꾸기]를 DeskMate가 여는 "열기" 창으로
- 증상: 설정의 트레이와 미니 아이콘 [바꾸기], 할 일 편집 칸의 [아이콘 바꾸기]를 눌러도 파일 고르는 창이 뜨지 않는다.
- 원인(실제 Edge 앱 창, 전용 프로필에서 재현): Edge 콘솔에 `File chooser dialog was suppressed because the top-level window size is smaller than the minimum required size (400x300).` 앱 창 너비가 360(논리 픽셀)이라 Edge가 모든 파일 칸의 창을 막는다. 숨은 파일 칸을 라벨로 누르는 방식도, 보이는 파일 칸을 직접 누르는 방식도 같다. 스크립트 오류와 새로 고침은 없었다(클릭은 파일 칸까지 전달됨). 같은 페이지를 너비 420으로 띄우면 지금 방식 그대로 창이 뜬다.
- 고침: 창 크기와 상관없게, 파일 칸을 쓰지 않는다. [바꾸기]는 보통 버튼 폼이고 누르면 DeskMate(서버)가 윈도우 "열기" 창(png, jpg 거르개, 주인 창은 DeskMate 앱 창)을 띄워 고른 파일을 읽어 지금과 같은 방법으로 저장한다. 창을 닫으면(취소) 아무것도 바꾸지 않는다.
  - `POST /appicon/pick`, `POST /miniicon/pick` (token) → 설정으로 돌아옴.
  - `POST /icon/pick` (token, key, original=1 선택) → 목록으로, 그 할 일 편집 칸이 열린 채.
  - `web.App(..., pick=)`: `pick()` → 고른 파일 내용(bytes) 또는 `None`(취소). 없으면 503. 토큰이 틀리거나 모르는 할 일이면 창을 띄우지 않는다.
  - 화면에 `type="file"`이 없다. 자동 올림 스크립트(`data-auto`)는 뺀다. 기존 multipart 올리기 주소(`/appicon`, `/miniicon`, `/icon`)는 그대로 둔다.
- 바꾸는 기존 기대값(이번 요청에서 방식 변경을 맡김): `test_ui_iconrow`(라벨 안 숨은 파일 칸, `data-auto` → [바꾸기] 버튼 폼), `test_mini_icon_files::test_settings_two_sections`(`type="file"` 2개 이상 → 없음, 액션 이름), `test_app_icon::test_settings_forms`(액션 이름).

#### 합격 기준 (`tests/test_icon_pick.py` + 바꾼 기존 테스트)
1. 설정 두 줄과 할 일 편집 칸의 버튼이 `/appicon/pick`, `/miniicon/pick`, `/icon/pick` 폼이고 화면에 파일 칸이 없다. 2. 누르면 `pick`이 한 번 불리고 고른 그림이 저장된다(트레이 `app_rec.ico`, 미니 `mini_rec.png`, 할 일 아이콘과 원본 그대로). 3. 취소(`None`)면 파일이 생기지 않고 303. 4. 그림이 아니면 400, 5MB 넘으면 413. 5. 토큰 틀림 403, 모르는 할 일 404이고 그때 `pick`을 부르지 않는다. 6. `pick`이 없으면 503. 7. *수동:* 실제 360 너비 앱 창에서 [바꾸기] → "열기" 창이 뜨고, 고르면 미리보기가 바뀐다.

## 정답 붙이기 다시 뽑기와 빠른 입력 (제출 준비, 42)

지난번 뽑은 200틱은 날짜가 퍼져 있어 기억으로 답하기 어렵다. 최근 3일에서 다시 뽑고, 숫자 키로 빠르게 붙인다. 분류와 평가 계산 방식은 바꾸지 않는다.

- 기간: 표본을 만드는 날 포함 3일. 그 전전날 0시부터 만든 시각까지(예: 12/19에 만들면 12/17 00:00 ~ 12/19 지금). 기간은 `state`의 `label_since`, `label_until`에 남기고, "모름" 뒤 채우기도 같은 기간에서 한다.
- 뽑는 방법은 그대로다: 6시간대 × 최종 분류 칸에 고르게, 칸 안에서는 날짜를 돌아가며 무작위(시드 0), 같은 창은 10분 이상 떨어져야 다시 뽑는다. 빈 칸이 있으면 다른 칸에서 채운다. 가중치(칸 크기 / 뽑은 수)도 그대로다.
- 빼는 틱: 기록 제외(`excluded`, 제외 단어)와 DeskMate 자기 창 틱(`records.reason = "own"`).
- 예전 표본: 기간 기록이 없고 정답이 하나도 없으면 버리고 새로 뽑는다(화면에서 [최근 3일에서 새로 뽑기]). 정답이 있는 예전 표본은 그대로 둔다. 기간 기록이 있는 표본은 다시 눌러도 바뀌지 않는다.
- 화면(`GET /label`): 맨 위에 "정답 있는 수 / 200". 틱마다 날짜, 요일, 시각, 그 앞뒤 5분의 창 흐름(같은 프로그램과 제목이 이어지면 한 줄, `시작–끝 프로그램, 제목`, 제목 60자, 그 틱의 줄은 굵게). 기록 제외 줄은 "(기록 제외)". DeskMate가 판단한 분류, 그때 [시작]한 할 일, 칸 이름은 보이지 않는다. 선택지 순서는 시작 상태와 상관없다.
- 키: 1 공부, 2 휴식, 3 자리 비움, 4~9 그때 끝나지 않은 할 일(10번째부터는 버튼만), 0, 스페이스 모르겠음. 누르면 바로 저장하고 다음 틱. 백스페이스는 바로 전에 답한 틱을 다시 보인다(`GET /label?back=1`, 또 누르면 그 전, `back=2`…). 다시 고르면 다음 안 붙인 틱으로 간다. 키 처리는 공통 스크립트에 넣고 CSP 해시는 하나다.
- "모름"(`skip`)은 정답에서 빠지고 같은 기간과 같은 칸(없으면 다른 칸)에서 하나를 더 뽑는다.
- 보고서(`deskmate eval`의 1 분류): 기간, 뽑는 방법(6시간대 × 분류 칸, 무작위 시드 0, 같은 창 10분), 칸별 뽑힘, 정답, 모름 수, 모름 개수. 정확도 계산은 그대로다.

### 합격 기준 (`tests/test_labels.py`)
1. 최근 3일(전전날 0시 ~ 지금) 틱만 뽑고, 그 안에서 칸에 고르게 200개. 3일 밖과 기록 제외와 제외 단어, DeskMate 자기 창 틱은 없다.
2. 빈 칸이 있어도 다른 칸에서 채워 200개.
3. 기간 기록이 없고 정답이 없는 예전 표본은 새로 뽑힌다. 정답이 있으면 그대로. 새 표본은 다시 만들어도 같다.
4. "모름" 뒤 채우기는 시계가 지나도 표본의 기간 안에서 뽑는다.
5. 화면: 요일, 앞뒤 5분 흐름(6분 전은 없음), 제외 줄 가림, 1, 2, 3, 0 키 폼, "N / 200". 분류와 시작 상태를 바꿔도 화면이 같다.
6. `back=1`은 바로 전에 답한 틱, `back=2`는 그 전 틱을 보인다.
7. 보고서에 기간, "무작위", 칸별 개수, 모름 개수가 나오고 창 제목과 할 일 이름은 없다.
- 바꾸는 기존 기대값(사용자 허락): `test_sample_200_evenly`(4일 → 기간 안 2일, 기간 밖 틱 없음), `test_same_title_not_twice_within_10_minutes`(가짜 데이터를 5일 전 → 1일 전, 확인은 그 데이터의 틱만).

## 틀려도 손해 없는 일은 바로 하기 (써 보고 바꾸기 ⑪-1)

관리 정도가 "보통", "빡빡하게"일 때만 바꾼다. "조용히"는 5분 자동 시작과 "○○ 켰어요"까지 지금과 같다.

- 오늘 계획: 확정한 줄의 시각이 되면 작업 환경을 열고 타이머를 켠다(`launches.source = "plan"`, 제안 기록은 남기지 않는다). 수업 중, 하는 일이나 공부 모드가 있음, 끝났거나 제출한 일, 일시정지면 지금처럼 알림만 보내거나 아무것도 하지 않는다.
- 확인된 반복 일: "자동으로 켜기"를 고르지 않아도 켠다. 수업 중, 이미 켜져 있음, 하는 일 있음(묻기), 일시정지 조건은 그대로다.
- 규칙 3, 6의 확실한 틱이 1분을 넘으면 자동 시작한다. 끼어듦 1분, 끝내기 뒤 30분 규칙은 그대로다.
- 켤 때마다 윈도우 알림 "○○ 켰음 [취소]"(버튼: `deskmate-cancel:`)와 미니 아이콘 30초 표시(눌러서 취소, 창이 어떤 상태든 30초 동안 뜬다). 알림이 화면에 떠 있는 시간은 윈도우가 정한다(약 25초).
- [취소](`session.cancel`, `autos.cancel`)는 5분 안에 된다. 시작 취소와 같이 누적, 학습, 평가에서 빼고 연 창은 닫지 않는다. 자동으로 켠 반복 일의 제안은 반응 `cancelled`로 두고 "취소" 표시를 해서 기준 5와 개입 정도 조정에서 뺀다. 할 일이 아닌 반복 일은 타이머가 없으므로 표시와 기록만 남긴다.
- 결정 기록: 켠 것은 이유와 함께(`auto_start`, `open`), 취소는 `cancel_start` "자동으로 켠 것 취소: 대상".
- 평가: 기준 2의 제외 목록에 `plan`을 더한다("저절로 연 것은 뺀다"는 정의 그대로, 계산식은 그대로).

### 합격 기준 (`tests/test_auto_act.py`, 실제 실행과 알림 없음)
1. 보통과 빡빡하게: 계획 시각에 열고 타이머가 켜지고 "○○ 켰음 [취소]"와 결정 기록이 남는다. 하는 일이 있거나 조용히면 "○○ 할 시간이에요"만.
2. 보통: 고르지 않은 확인된 반복 일도 켠다. 조용히는 묻는다. 같은 일을 다시 묻지 않는다.
3. 보통: 확실한 틱 13번째에 자동 시작하고 알림은 한 번. 조용히는 60틱에도 시작하지 않는다.
4. 취소: 세 경우 모두 타이머가 꺼지고 누적 0, 열기 기록과 학습에서 빠지고 기준 2, 5 집계에 없다. 조정(`tendency`)에도 들지 않는다. 5분이 지나면 안 된다.
5. 미니 아이콘 문구는 30초 동안 "… 켰음 [취소]"(24자 안), 그 뒤 사라진다.
6. 알림의 취소 버튼 주소는 인자를 받지 않는 별도 등록이고 `deskmate cancel`을 부른다.
7. 계획으로 연 것은 기준 2의 "시작"으로 세지 않는다.

## 분류 규칙 고치기와 시험용 표본 (써 보고 바꾸기 ⑫)

정답 200개(12/18~12/20)에서 본 약점을 고친다. 그 200개는 고치기용으로 보관하고, 성적은 12/3~12/16에서 새로 뽑은 시험용 200개로 잰다. 평가 기준의 계산식과 "프로그램 이름만"의 목록은 바꾸지 않는다.

1. 입력 없이 `idle_away_sec`(900) 이상이면 공부 모드여도, 문서가 떠 있어도 자리 비움.
2. 공부 모드인데 프로그램이 읽히지 않고, 직전에 읽힌 프로그램이 게임이면 휴식.
3. 입력 중이고 "시작"한 일이 없고 할 일 이름이나 연결 파일로 정해지지 않으면: 게임(`game_programs`)은 휴식(규칙 9), 문서와 코딩(`work_programs`)은 공부(규칙 10). 게임만 확정한다. 문서와 코딩과 흐름의 "공부"는 LLM, 앞뒤 흐름과 되묻기가 할 일로 좁힐 수 있다.
4. 같은 조건의 브라우저는 직전 10분에 마지막으로 쓴 게임이나 문서와 코딩을 따른다(규칙 11). 없으면 지금처럼 규칙 7, 8. 휴식 단어가 든 제목은 공부 흐름을 따르지 않는다.

- 시험용 뽑기: `deskmate label-test --since --until --seed`. 지금 표본은 `tune_labels`로 옮기고, 그 틱은 다시 뽑지 않는다. 방법(시간대 4 × 분류, 같은 창 10분, 기록 제외, DeskMate 창 빼기, 빈 칸 채우기)은 같다.
- eval: 시험용의 기준 1은 지금 계산 그대로(기록 당시 판단). 아래에 "고친 규칙으로 다시 판단"(규칙만, DeskMate)과 방법별 틀린 방향 개수, 고치기용 한 줄. 다시 판단은 저장된 기록으로 계산만 하고 바꾸지 않는다. 당시의 AI, 답으로 바뀐 틱은 새 규칙(1~4)에 걸리지 않으면 그대로 둔다.

### 합격 기준 (`tests/test_rules2.py`)
1. 위 규칙 1~4의 표(경계 899초, 900초, 흐름 10분 안팎, 연결 파일과 할 일 이름이 먼저).
2. 시험용 뽑기: 기간 안 200개, 고치기용과 겹치지 않음, 고치기용 정답 보존, 시드 기록, 다시 실행해도 안 바뀜.
3. 다시 판단: 저장된 기록을 바꾸지 않고, 규칙 1~4에 걸린 틱만 달라진다. eval 출력에 두 판단과 틀린 방향, 고치기용 한 줄이 있고 제목과 할 일 이름이 없다.

## 로컬 AI 실패 줄이기 (써 보고 바꾸기 ⑬)

218번 중 176번 실패: 연결 실패 105(Ollama 꺼짐으로 추정), 60초 초과 71(CPU에서 새로 불러오면 약 79초).

- Ollama 제한 시간 180초. Claude API는 그대로.
- 한 번에 하나만 부른다. 분류(`classify`, `eval`)는 앞 호출을 기다리고, 알림 검토와 문장은 바쁘면 기다리지 않고 규칙대로 한다(알림이 밀리지 않게).
- 연결 실패는 원인 종류까지 남긴다(`URLError ConnectionRefusedError`). 내용은 남기지 않는다. 설정의 "연결 상태"에 "Ollama가 꺼져 있는 것 같아요"를 보인다.

### 합격 기준 (`tests/test_llm_queue.py`, 실제 네트워크 없음)
1. 두 분류를 동시에 부르면 겹치지 않고 둘 다 끝난다. 바쁠 때의 알림 검토는 바로 "없음"이고 호출로 세지 않는다.
2. 앞 호출이 실패하면 기다리던 호출은 부르지 않는다.
3. 연결 실패의 기록과 설정 화면 문구.

## 공부 모드 알아서 끄기 (써 보고 바꾸기 ⑭, `study_off.py`)

12/15부터 켜진 채였고, 그동안 입력 없는 시간이 공부로 쌓이고 AI와 되묻기가 멈췄다.

- 끄는 때: 입력 없이 30분, 휴식 앱(게임, 휴식 단어)이 맨 앞에 10분 이어짐(창이 안 읽히는 틱은 끊지 않음), 기록이 2분 넘게 끊겼다 이어짐(꺼짐이나 잠듦, 일시정지는 빼고), 날짜가 바뀜.
- 끊겼다 이어진 경우 그 빈칸은 공부가 아니라 자리 비움으로 채운다.
- 알림 "공부 모드 껐음 [다시 켜기]"(`deskmate-study:` → `deskmate hand-study on`), 미니 아이콘, 위 칸에 [다시 켜기]와 [왜?]. 처음 입력부터 10분 동안 보인다. 직접 끈 것은 알리지 않는다.
- 결정 기록(action `study_off`): "공부 모드를 끔: 이유", 다시 켜면 "공부 모드를 다시 켬".
- 평가 기준의 계산은 바꾸지 않는다.

### 합격 기준 (`tests/test_study_off.py`, 실제 알림 없음)
1. 네 경우마다 꺼지고 이유가 남는다. 29분, 9분, 일시정지, 같은 날은 켜져 있다.
2. 잠든 빈칸은 자리 비움이다.
3. 알림은 한 번, 미니 아이콘과 위 칸의 문구, [왜?]의 이유, [다시 켜기](주소, 명령, 화면)로 켜진다.

## 처음 하는 일도 열어 주기 (써 보고 바꾸기 ⑮, `estimate.py`)

[시작] 51번 중 26번은 아무것도 열리지 않았다.

- 배운 파일, 프로그램, 웹이 없고 물려받은 것도 없을 때만 "추정 환경"을 만든다. LMS 과제 페이지는 지금처럼.
- 파일: 최근 파일(Recent), 다운로드 폴더, `search_folders` 에서 이름에 과목의 짧은 이름이나 과제 이름의 핵심 단어(2글자 이상, "과제", "보고서" 같은 흔한 말과 숫자 제외)가 든 열 수 있는 파일을 최근 것부터 3개.
- 같은 과목의 다른 할 일이 배운 프로그램과 웹 페이지(파일 제외).
- [시작]과 알림의 [지금 시작]에서만. 계획 시각처럼 묻지 않고 켜는 것에는 쓰지 않는다(개인 파일을 누르지 않았는데 열지 않게).
- 편집 칸 칩에 작게 "추정", ✕로 뺀다. 결과 문구 "○○ 시작, 추정으로 3개 열음".
- 열기 기록: `launch_guessed(launch_id, kind, item)`. 결정 기록, 오류 기록, AI, MCP 에는 파일 이름을 넣지 않는다.
- 평가 기준의 계산은 바꾸지 않는다.

### 합격 기준 (`tests/test_estimate.py`, 실제 폴더를 읽지 않음)
1. 이름이 맞는 최근 파일 3개, 같은 과목의 프로그램과 웹이 열리고 문구와 추정 표시가 남는다.
2. 배운 것이 있거나 맞는 것이 없으면 지금과 같다.
3. 칩의 "추정"과 ✕, 제외 단어와 열 수 없는 형식은 빠진다.
4. 파일 이름이 결정 기록과 오류 기록에 없다.

## 말 거는 타이밍 (써 보고 바꾸기 ⑯)

제안 무시 12번이 모두 15분 동안 화면을 보지 않은 것이었다.

- "조용히"와 "보통"에서 할 일 제안(`next`), 반복 일 질문(`routine`)은(긴 휴식 `rest` 는 빡빡하게에서만 나와 바로 간다) 고른 뒤 모아 둔다(state `waiting_suggestion`, 한 번에 하나).
- 바로 보냄: "빡빡하게", 마감 위험, 되묻기, 이어하기, "30분 뒤에"의 다시 알림. 계획 시각 알림과 자동으로 켠 알림은 제안이 아니라 지금처럼.
- 보내는 틈: 자리 비움 뒤 첫 입력, 휴식에서 다른 것으로 30초 넘게 넘어감(게임 닫기 포함), DeskMate 창이 맨 앞이 됨, [끝내기] 직후. 30분 안에 없으면 그때(자리에 없으면 돌아올 때).
- 보내기 전에 다시 확인해 버림: 일시정지, 기록 제외, 수업, 조용한 시간, 이미 시작한 일이 있음, 끝난 할 일, 한 시간 상한, 날짜가 바뀜, 쉬라던 제안인데 이미 그 일을 하는 중.
- 제안 기록은 실제로 보낸 때에 남긴다. 그래서 15분 무시 판단은 보낸 때부터다. 기준 5의 정의는 그대로.
- 결정 기록: "틈을 기다림: …", "기다렸다가 ○○ 때 보냄 (…)" 또는 "30분을 기다려 보냄 (…)", "기다리다 보내지 않음: …".

### 합격 기준 (`tests/test_timing.py`)
1. 고른 때에는 보내지 않고, 네 가지 틈마다 보낸다. 30분 뒤에도 보낸다. 보낸 때가 제안 시각이다.
2. 빡빡하게와 마감 위험은 바로.
3. 기다리는 동안 상황이 바뀌면 버리고 이유를 남긴다. 기다리는 동안 AI 검토를 다시 부르지 않는다.

## 영상용 데모 (써 보고 바꾸기 ⑰)

`python -m deskmate demo --video`. 진짜 기록과 할 일은 읽지도 보이지도 않는다.

- 폴더는 공용 폴더의 `DeskMate-demo`(경로에 사용자 이름이 없다). 그 안의 `data`, `파일`만 쓰고 `config.toml`, `data/`, 최근 파일, 다운로드 폴더는 보지 않는다.
- 가짜 파일(PDF, 워드, 메모장)과 할 일 4개. 둘은 파일과 공개 웹 페이지를 배운 상태.
- [시작]은 실제로 연다. 열 수 있는 것은 데모 `파일` 폴더의 파일과 정해 둔 공개 주소뿐. PDF와 웹은 데모 전용 Edge 프로필로 연다.
- 조작판(따로 뜨는 창)의 장면 버튼은 누를 때마다 처음 상태에서 다시 만든다: 계획 시각, 쉬다 돌아오기, 반복 일 질문, 비슷한 이름, 끝낸 틈의 제안, 처음 하는 일.
- 미니 아이콘, 트레이, 알림도 데모 데이터로. 켜는 동안 진짜 DeskMate 는 꺼 두고 끄면 다시 켠다.
- `--mcp`: 데모 데이터를 보는 MCP(stdio) 서버.

### 합격 기준 (`tests/test_video.py`)
1. 파일과 할 일이 만들어지고 실제 data/ 는 거부한다.
2. 장면마다 말한 상황이 만들어지고, 두 번 눌러도 같다.
3. 데모 밖의 파일과 주소는 열지 않는다.
4. 설정, 토큰, data/ 를 건드리지 않는다.

## 단서 없는 화면은 LLM 에 맡기지 않기 (써 보고 바꾸기 ⑱)

평가에서 Claude 앱, 탐색기, 빈 한글 문서처럼 창 제목에 할 일과 이어지는 말이 없는 화면을 LLM 이 후보 20개 넘는 중 맨 첫 번째로 골랐고(확신 높음), 36번 답에 휴식과 모름이 한 번도 없었다. 그 답이 제목별 기억에 남아 같은 오답이 반복됐다.

- 단서: 창 제목, 파일 이름과 경로, 그 제목의 탭 주소 중 한 곳에 할 일 이름(분류 규칙 3과 같은 기준)이나 과목 이름이 들어 있다. 새 모듈 `clue.py`의 `has_clue(store, title, file, todos)`.
- 단서가 없으면 LLM 을 부르지 않는다. 틱은 규칙이 정한 분류 그대로(휴식 또는 공부 추측)이고 "모름"으로 둔다. 되묻기는 LLM 답을 기다리지 않고 지금처럼 2분 뒤 대상이 된다. 하루 상한, 같은 제목 한 번, 답 대기 중 제한은 그대로.
- 단서가 있어 부를 때: 후보 번호의 순서에 뜻이 없고 휴식과 모름이 맞는 경우가 많다고 프롬프트에 쓴다. 스키마와 파싱은 이미 study, rest, unknown 을 받는다(확인).
- 기억 처리(데이터는 고치지 않는다): 기억을 읽을 때 단서 없는 제목의 답은 쓰지 않는다. 그래서 이미 쌓인 오답 기억은 그대로 두고 더는 쓰이지 않는다. 사용자가 직접 한 답(`title_answers`)은 그대로 쓴다. 단서 없는 제목은 새로 기억하지도 않는다(부르지 않으므로).
- 평가의 "고친 규칙으로 다시 판단"에도 같은 규칙을 적용한다: 출처가 LLM 인 틱 중 단서가 없던 것은 규칙 결과로 되돌려 센다. 기록된 당시 판단과 공식 결과는 그대로.

### 합격 기준 (`tests/test_clue.py`)
1. 단서 판단: 제목에 과목, 파일 이름이나 경로에 할 일 이름, 탭 주소에 과목이 있으면 참. 없으면 거짓.
2. 단서 없는 화면은 LLM 을 부르지 않고 규칙 분류 그대로. 단서 있는 화면은 지금처럼 부른다.
3. 단서 없는 화면의 되묻기는 LLM 답을 기다리지 않고 2분 뒤 나가며 하루 상한을 따른다.
4. 단서 없는 제목의 기억된 "할 일" 답은 쓰지 않고, 단서 있는 제목의 기억은 쓴다.
5. 프롬프트에 순서 안내와 휴식, 모름 안내가 있고 스키마가 둘을 받는다.
6. 다시 판단: LLM 출처이고 단서 없던 틱은 규칙 결과로 센다.

## 메신저는 "시작"한 일로 치지 않기 (써 보고 바꾸기 ⑲)

"시작"한 일이 있으면 휴식 단어에 안 걸린 모든 화면이 그 일(규칙 5)이라서, 평가에서 Discord와 KakaoTalk 화면이 할 일로 분류됐다(10개 중 4개).

- 설정 `messenger_programs`(기본 discord.exe, kakaotalk.exe, 대소문자 무시). config.example.toml 에 설명을 적는다. 기본값에는 흔한 것만 둔다.
- "시작"한 일이 있어도 메신저 화면에는 규칙 5를 쓰지 않고 원래 규칙으로 분류한다(제목에 할 일 이름이 있으면 3, 연결 파일 6, 그 밖에 보통 8 휴식). 규칙 3은 그대로라서 제목에 다른 할 일 이름이 있으면 지금처럼 전환된다.
- "시작"한 일 중 메신저 화면은 쉬는 시간처럼 센다(규칙 2, 4, 9와 같이 `session_break`). 그래서 잠깐 봐도 시작한 일은 이어지고 다른 틱이 오면 쉬는 시간이 풀리며, 10분을 넘기면 끝난다.
- 자동 시작 세기: 메신저 틱은 확실하지 않은 틱(규칙 8)이라 지금의 "1분까지 봐주기"를 그대로 받는다. 1분 안이면 세던 시간이 이어지고 넘으면 처음부터.
- 평가의 "고친 규칙으로 다시 판단"도 같은 설정을 쓴다(`classify`가 하므로 별도 변경 없음).

### 합격 기준 (`tests/test_messenger.py`)
1. 기본 messenger_programs 는 discord.exe, kakaotalk.exe. config.example.toml 에 항목이 적혀 있다.
2. 시작한 일이 있어도 메신저 화면은 휴식(규칙 8)이고 시작한 일은 이어진다. 메신저가 아닌 프로그램은 지금처럼 규칙 5.
3. 메신저 제목에 할 일 이름이 있으면 규칙 3.
4. 설정을 바꾸면 그 목록을 따른다.
5. 메신저를 10분까지 보면 시작한 일이 이어지고, 넘기면 끝난다. 사이에 다른 일을 하면 시간이 다시 센다.
6. 자동 시작 세기 중 1분 안으로 메신저를 보면 이어서 세고 시작 시각도 그대로. 1분을 넘기면 처음부터.

## 기록기가 느려서 생긴 빈틈은 자리 비움으로 채우지 않기 (써 보고 바꾸기 ⑳)

원인: 틱 사이가 15초(3틱)를 넘으면 `Recorder._fill_gap`이 "절전"으로 보고 그 사이를 전부 `away/sleep` 으로 채운다. 그런데 틱이 늦는 이유는 절전만이 아니다. 창 목록을 읽는 호출이나 무거운 화면(게임)에서 한 틱이 수십 초에서 수 분 걸려도(`slow_tick` 기록) 같은 일이 벌어진다. 평가에서 휴식을 자리 비움으로 본 12개 중 8개가 이런 채움이었고, 앞뒤 틱은 모두 입력이 있는 틱이었다.

구분 방법: 기록기가 돌아가는 동안 1초마다 뛰는 심장 박동 스레드(`heartbeat.py`)가 벽시계 시각을 남긴다. 절전이면 프로세스가 멈추므로 박동도 끊기고, 느린 틱이면 박동은 계속된다. 빈틈 안에서 박동이 가장 길게 끊긴 시간이 30초 이상이면 절전(그대로 away/sleep 으로 채움), 아니면 기록기 지연이다. 박동이 없으면(테스트나 스레드 실패) 예전처럼 절전으로 본다.

지연이면:
- 앞 기록과 지금 틱의 프로그램, 제목, 자리(presence)가 같으면 앞 기록의 상태를 빈칸에 이어서 채운다.
- 다르면 채우지 않고 빈틈으로 둔다(기록 없음). 둘 다 `lag_gap` 이벤트를 남긴다(분량 포함).
- 실제 자리 비움(15분 입력 없음, 화면 잠금, 절전)은 틱 자체의 자리 판단과 박동 끊김으로 그대로 잡힌다.

### 합격 기준 (`tests/test_lag_gap.py`)
1. 박동이 끊긴 빈틈은 지금처럼 away/sleep 으로 채운다. 박동 없는 기록기도 같다.
2. 박동이 이어진 빈틈에서 앞뒤 창이 같으면 앞 기록 상태로 채우고 sleep 행이 없다.
3. 앞뒤 창이 다르면 행을 만들지 않는다.
4. 박동이 중간에 30초 넘게 끊겼으면 절전.
5. 지연 빈틈에도 `lag_gap` 이벤트가 남고, 일시정지와 재개가 낀 빈틈은 전과 같이 채우지 않는다.
6. 앞이 자리 비움이고 뒤도 같으면 자리 비움이 그대로 이어진다.
7. Heartbeat: 가장 길게 끊긴 시간 계산.
