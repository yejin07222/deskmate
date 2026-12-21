"""제외 목록에 있는 프로그램의 창 제목 지우기, 기록 제외 단어 찾기."""
import re


def _normalize(app: str) -> str:
    return app.lower().removesuffix(".exe")


# 주소에는 계정과 대화 번호와 파일 이름이 들어 있을 수 있다. 뒤의 " - 브라우저"는 남긴다.
_ADDRESS = re.compile(r"(?i)(?:(?:https?|file|ftp)://|\bwww\.).*?(?= - |$)"
                      r"|^(?:[\w-]+\.)+[a-z]{2,}/\S*?(?= - |$)")


def mask_address(title: str | None) -> str | None:
    return _ADDRESS.sub("(주소)", title) if title else title


def redact_title(app: str, title: str | None, exclude_apps) -> str | None:
    """저장해도 되는 제목. 제외 앱은 지우고, 주소는 가린다."""
    if _normalize(app) in {_normalize(e) for e in exclude_apps}:
        return None
    return mask_address(title)


# 방문 기록에서 주소를 찾는 브라우저
WEB_BROWSERS = ("chrome.exe", "whale.exe")


def has_excluded_word(text: str | None, words) -> bool:
    """한글이 든 단어는 포함만 되면, 나머지는 단어 단위로 일치. 대소문자 무시."""
    folded = (text or "").casefold()
    for word in words:
        if not word.strip():
            continue  # 빈 단어는 모든 기록을 제외해 버린다
        needle = word.casefold()
        if re.search("[ㄱ-ㅎㅏ-ㅣ가-힣]", needle):
            if needle in folded:
                return True
        elif re.search(f"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", folded):
            return True
    return False
