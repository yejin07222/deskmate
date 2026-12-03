"""deskmate: 주소로 불린다. 인자는 보지 않고 DeskMate 창만 연다."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deskmate.__main__ import main  # noqa: E402

main(["open"])
