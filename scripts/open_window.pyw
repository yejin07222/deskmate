"""deskmate:, deskmate-cancel:, deskmate-study: 주소로 불린다. 주소의 글자는 받지 않는다."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deskmate.__main__ import main  # noqa: E402

known = {"cancel": ["cancel"], "study-on": ["hand-study", "on"]}
main(known.get(" ".join(sys.argv[1:]), ["open"]))
