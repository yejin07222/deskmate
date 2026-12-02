"""요구사항 9 — 작업 스케줄러 XML. 실제 작업은 등록하지 않는다."""
import re
import xml.etree.ElementTree as ET


def test_task_xml():
    from deskmate.autostart import build_task_xml

    xml = build_task_xml(r"C:\Py\pythonw.exe", r"C:\proj\deskmate", r"PC\user")
    root = ET.fromstring(re.sub(r"^\s*<\?xml.*?\?>", "", xml))
    ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}

    assert root.find(".//t:Triggers/t:LogonTrigger", ns) is not None
    assert root.findtext(".//t:RestartOnFailure/t:Interval", namespaces=ns) == "PT1M"
    assert root.findtext(".//t:Exec/t:Command", namespaces=ns).endswith("pythonw.exe")
    assert root.findtext(".//t:Exec/t:Arguments", namespaces=ns) == "-m deskmate supervise"
    assert root.findtext(".//t:Exec/t:WorkingDirectory", namespaces=ns) == r"C:\proj\deskmate"
