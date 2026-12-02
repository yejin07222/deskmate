"""파일 이름 -> 경로. 윈도우 "최근 파일"이 먼저, 없으면 search_folders 에서 찾는다."""
import os
from datetime import datetime
from pathlib import Path

from .models import KST
from .windows import DOCUMENT_EXTENSIONS, OTHER_EXTENSIONS

_KNOWN = {"." + e for e in DOCUMENT_EXTENSIONS + OTHER_EXTENSIONS}
_HIDDEN, _SYSTEM = 0x2, 0x4


def _basename(path: str) -> str:
    return path.replace("/", "\\").rsplit("\\", 1)[-1]


def _same(name: str, filename: str) -> bool:
    """name 에 확장자가 없으면 파일의 이름 부분과 비교한다."""
    name, filename = name.casefold(), filename.casefold()
    if os.path.splitext(name)[1] in _KNOWN:
        return name == filename
    return name in (filename, os.path.splitext(filename)[0])


def match(name: str, entries) -> str | None:
    """entries: (경로, 수정 시각). 같은 이름이면 가장 최근 것."""
    found = [(mtime, path) for path, mtime in entries if _same(name, _basename(path))]
    return max(found)[1] if found else None


def _is_hidden(entry_path: str, name: str) -> bool:
    if name.startswith("."):
        return True
    try:
        attributes = getattr(os.lstat(entry_path), "st_file_attributes", 0)
    except OSError:
        return True
    return bool(attributes & (_HIDDEN | _SYSTEM))


def search(name: str, folders) -> str | None:
    """folders 아래(숨김 폴더 제외)에서 같은 이름의 가장 최근 파일."""
    best = None
    for folder in folders:
        for root, directories, files in os.walk(folder):
            directories[:] = [d for d in directories
                              if not _is_hidden(os.path.join(root, d), d)]
            for filename in files:
                if not _same(name, filename):
                    continue
                path = os.path.join(root, filename)
                try:
                    found = (os.path.getmtime(path), path)
                except OSError:
                    continue
                best = max(best, found) if best else found
    return best[1] if best else None


def default_recent_folder() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Recent"


_cache = {}  # .lnk 경로 -> (수정 시각, 대상). 바뀐 바로가기만 다시 읽는다.


def read_recent(folder) -> list[tuple[str, datetime]]:
    """.lnk 폴더에서 (대상 파일 경로, 바로가기 수정 시각). 윈도우 전용."""
    import comtypes
    import comtypes.client

    comtypes.CoInitialize()
    shell = None
    entries = []
    for link in Path(folder).glob("*.lnk"):
        try:
            mtime = link.stat().st_mtime
            cached = _cache.get(str(link))
            if cached is None or cached[0] != mtime:
                if shell is None:
                    shell = comtypes.client.CreateObject("Shell.Application", dynamic=True)
                    namespace = shell.NameSpace(str(Path(folder).resolve()))
                target = namespace.ParseName(link.name).GetLink.Path
                cached = _cache[str(link)] = (mtime, target)
            if cached[1] and os.path.isfile(cached[1]):
                entries.append((cached[1], datetime.fromtimestamp(mtime, KST)))
        except Exception:
            continue  # 깨진 바로가기 하나 때문에 나머지를 버리지 않는다
    return entries


class Resolver:
    """창 제목의 파일 이름과 경로를 정한다. 폴더 검색은 이름마다 한 번만 한다."""

    def __init__(self, folders, recent=None):
        self.folders = folders
        self.recent = recent
        self._searched = {}
        self.entries = []

    def refresh(self):
        self.entries = list(self.recent()) if self.recent else []

    def path_of(self, name: str) -> str | None:
        path = match(name, [e for e in self.entries if os.path.isfile(e[0])])
        if path:
            return path
        if name not in self._searched:
            self._searched[name] = search(name, self.folders)
        return self._searched[name]
