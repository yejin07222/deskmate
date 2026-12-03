---
name: verify
description: DeskMate를 데모 모드(가짜 데이터)로 실제로 띄워 주요 흐름이 되는지 확인한다. 코드를 고친 뒤 동작을 확인할 때 쓴다.
---

# DeskMate 확인

1. 저장소 루트에서 실행한다.

   ```
   scripts/py.sh scripts/verify.py
   ```

   임시 폴더에 가짜 3주치 기록을 만들고 빈 포트에 서버를 띄워 HTTP로 확인한 뒤 종료한다.
2. 단계마다 `통과`/`실패`가 나오고, 실패가 있으면 종료 코드가 0이 아니다.
3. 결과를 그대로 알린다. 실패가 있으면 설명과 함께 원인을 코드에서 찾는다.

## 지킬 것

- `config.toml`, `.env`, `data/`는 열지 않는다.
- 실제 기록기(`python -m deskmate run`)와 8765 포트는 쓰지 않는다.
- 눈으로 볼 때는 `scripts/py.sh -m deskmate demo` (http://127.0.0.1:8766/).
