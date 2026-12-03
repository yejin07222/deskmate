"""화면의 모양과 스크립트 (DESIGN.md). 바깥 주소에서는 아무것도 불러오지 않는다."""
import base64
import hashlib

STYLE = """
@font-face{font-family:neodgm;src:url(/font) format("woff2")}
*{box-sizing:border-box;font-family:neodgm,monospace}
html,body{height:100%;margin:0}
body{display:flex;flex-direction:column;background:#fcfdfc;color:#302c29;font-size:15px;
border:2px solid #3a3532;box-shadow:4px 4px 0 #3a3532;height:calc(100% - 4px);
width:calc(100% - 4px)}
header{display:flex;justify-content:space-between;align-items:center;background:#7a828b;
color:#fcfdfc;padding:4px 8px}
h1,h2,h3,b,strong,th{font-weight:normal}
header h1{font-size:15px;margin:0}
header a{color:#fcfdfc;text-decoration:none}
main{overflow:auto;padding:8px;flex:1}
a{color:#302c29}
#top{background:#dfece7;text-align:center;padding:8px;max-height:55%;overflow:auto}
#top p{margin:4px}
#timer,.clock{font-size:32px}
.sub,.note,small,.chips{color:#8f8780;font-size:13px}
.notice{text-decoration:underline}
#todos{flex:1;overflow:auto;margin:0;padding:0;list-style:none;min-height:60px}
.todo{display:flex;gap:6px;align-items:flex-start;padding:6px 8px;border-bottom:1px solid #e3ece8}
.group{padding:3px 8px;font-size:13px;color:#8f8780;border-bottom:1px solid #e3ece8}
.group form{margin:0}
button.head{border:0;background:none;padding:0;font-size:13px;color:#8f8780}
.todo:hover{background:#f1f5f3}
.todo.current{background:#dfece7}
.todo.done .title{text-decoration:line-through;color:#8f8780}
.info{flex:1;min-width:0;overflow-wrap:anywhere}
.note,small{display:block}
.urgent{color:#9a4f47}
.chips{display:none}
.todo:hover .chips,.todo:focus-within .chips,.chips.open{display:block}
.goaledit{display:none;font-size:13px}
.todo:hover .goaledit,.todo:focus-within .goaledit{display:block}
.goaledit summary{display:inline-block;font-size:13px}
.goaledit input{width:6em}
.chip.gone{opacity:.6}
button.x{border:0;background:none;font-size:13px;padding:0 2px}
.chip{display:inline-block;border:1px solid #e3ece8;padding:0 4px;margin:2px 2px 0 0;
background:#fcfdfc}
form{display:inline-block;margin:2px}
button,summary,input,select{font-size:15px;color:#302c29;background:#fcfdfc;
border:2px solid #3a3532;border-radius:0;padding:2px 8px}
button,summary{cursor:pointer}
button.go{background:#8fb8aa;color:#12302a}
button.check{border:0;background:none;padding:0 2px}
.danger{color:#9a4f47}
.actions{display:flex;flex-wrap:wrap;gap:6px;justify-content:center;align-items:flex-start;
padding:6px;border-top:1px solid #e3ece8;max-height:45%;overflow:auto}
summary{list-style:none}
label,.actions input,.actions select{display:block;margin:4px 0}
label input[type=checkbox]{display:inline}
footer summary{display:inline-block}
footer{border-top:1px solid #e3ece8;padding:4px 8px;text-align:right;font-size:13px}
table{border-collapse:collapse;font-size:13px}
pre{white-space:pre-wrap;font-size:13px}
"""

# 타이머는 서버와 브라우저의 시계 차이를 타지 않게 지난 초에서 이어 센다.
# /state 가 바뀌면 새로 그린다. 입력 중이거나 펼친 칸이 있으면 기다린다.
SCRIPT = """
const t=document.getElementById("timer");
if(t){const b=Date.now()-t.dataset.sec*1000;setInterval(()=>{
const n=Math.floor((Date.now()-b)/1000);
t.textContent=[n/3600,n/60%60,n%60].map(v=>String(Math.floor(v)).padStart(2,"0")).join(":")},1000)}
const s=document.body.dataset.state;
if(s)setInterval(async()=>{
if(document.querySelector("details[open]")||/^(INPUT|SELECT)$/.test(document.activeElement.tagName))return;
try{const r=await fetch("/state");if(r.ok&&await r.text()!==s)location.reload()}catch(e){}},5000)
"""


def _hash(text):
    return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


POLICY = (f"default-src 'none'; script-src 'sha256-{_hash(SCRIPT)}'; "
          f"style-src 'sha256-{_hash(STYLE)}'; font-src 'self'; img-src 'self'; connect-src 'self'; "
          "form-action 'self'; frame-ancestors 'none'")
