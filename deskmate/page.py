"""화면의 모양과 스크립트 (DESIGN.md). 바깥 주소에서는 아무것도 불러오지 않는다."""
import base64
import hashlib

# 색만 다르다. 배치와 글꼴은 같다. 새 창도 같은 틀을 쓰면 그대로 적용된다.
_KEYS = ("bg", "text", "sub", "title", "title_text", "button", "button_text", "panel", "line",
         "hover", "border", "shadow", "urgent", "off")
THEMES = {name: (label, dict(zip(_KEYS, colors.split()))) for name, label, colors in (
    ("mint", "민트회색", "#fcfdfc #302c29 #8f8780 #7a828b #fcfdfc #8fb8aa #12302a #dfece7 "
                         "#e3ece8 #f1f5f3 #3a3532 #3a3532 #8e463f #c9c3bc"),
    ("ash", "애쉬그레이", "#efefec #302c29 #77746f #6b6b68 #fcfdfc #8f9e98 #151d1a #e0e2de "
                          "#d9dbd7 #e6e7e3 #3a3a38 #3a3a38 #8a3f38 #c9c3bc"),
    ("lime", "블랙+라임", "#232323 #e4e4e2 #a5a5a1 #0d0d0d #e4e4e2 #a9b27c #1c1c1b #30332a "
                          "#3a3a38 #2d2d2c #77776f #000000 #ff9a8f #c9c3bc"),
    ("cream", "크림", "#fffaf3 #302c29 #87796c #8a7563 #fffaf3 #b06026 #ffffff #f8ead9 "
                      "#f0e4d6 #fbf1e5 #4a3d33 #4a3d33 #a3362b #c9c3bc"))}


def _variables(values):
    return "".join(f"--{key}:{value};" for key, value in values.items())


_LAYOUT = """
@font-face{font-family:neodgm;src:url(/font) format("woff2")}
*{box-sizing:border-box;font-family:neodgm,monospace}
html,body{height:100%;margin:0}
body{display:flex;flex-direction:column;background:var(--bg);color:var(--text);font-size:15px;
border:2px solid var(--border);box-shadow:4px 4px 0 var(--shadow);height:calc(100% - 4px);
width:calc(100% - 4px)}
header{display:flex;justify-content:space-between;align-items:center;background:var(--title);
color:var(--title_text);padding:4px 8px}
h1,h2,h3,b,strong,th{font-weight:normal}
header h1{font-size:15px;margin:0}
header a{color:var(--title_text);text-decoration:none}
main{overflow:auto;padding:8px;flex:1}
a{color:var(--text)}
#top{background:var(--panel);text-align:center;padding:8px;max-height:55%;overflow:auto}
#top p{margin:4px}
#timer,.clock{font-size:32px}
.sub,.note,small,.chips{color:var(--sub);font-size:13px}
.notice{text-decoration:underline}
#todos{flex:1;overflow:auto;margin:0;padding:0;list-style:none;min-height:60px}
.todo{display:flex;gap:6px;align-items:flex-start;padding:6px 8px;border-bottom:1px solid var(--line)}
.group{display:flex;padding:3px 8px;font-size:13px;background:var(--title);color:var(--title_text)}
.group form{margin:0;flex:1}
button.head{display:flex;width:100%;border:0;background:none;padding:0;font-size:13px;
color:var(--title_text)}
.count{margin-left:auto}
.todo:hover{background:var(--hover)}
.todo.current{background:var(--panel)}
.todo.done .title{text-decoration:line-through;color:var(--sub)}
.info{flex:1;min-width:0;overflow-wrap:anywhere}
.note,small{display:block}
.note{white-space:pre-wrap}
.title{display:inline-block;max-width:calc(100% - 4em);vertical-align:bottom;
white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.urgent{color:var(--urgent)}
.chips{display:block;font-size:13px}
.edit>summary{display:block;border:0;background:none;padding:0}
.panel{padding:4px 0}
.panel form{display:block}
.panel .chip form{display:inline}
.close{display:inline-block;border:2px solid var(--border);padding:2px 8px;margin:2px;
text-decoration:none}
.chip{display:inline-block;border:1px solid var(--line);padding:0 4px;margin:2px 2px 0 0;
background:var(--bg)}
form{display:inline-block;margin:2px}
button,summary,input,select{font-size:15px;color:var(--text);background:var(--bg);
border:2px solid var(--border);border-radius:0;padding:2px 8px}
button,summary{cursor:pointer}
button.go{background:var(--button);color:var(--button_text)}
button.check{border:0;background:none;padding:0 2px}
.danger{color:var(--urgent)}
.actions{display:flex;flex-wrap:wrap;gap:6px;justify-content:center;align-items:flex-start;
padding:6px;border-top:1px solid var(--line);max-height:45%;overflow:auto}
summary{list-style:none}
label,.actions input,.actions select{display:block;margin:4px 0}
label input[type=checkbox]{display:inline}
footer summary{display:inline-block}
footer{display:flex;justify-content:space-between;align-items:flex-start;
border-top:1px solid var(--line);padding:4px 8px;text-align:right;font-size:13px}
button.link{border:0;background:none;padding:0;color:inherit;font-size:inherit;
text-decoration:underline}
nav{display:flex;justify-content:space-between;gap:12px;margin-bottom:6px}
.tabs form{margin:0 2px 0 0}
button.tab{font-size:13px;padding:0 6px}
button.tab.on{background:var(--button);color:var(--button_text)}
#todos.icons{display:flex;flex-wrap:wrap;align-content:flex-start}
.icons .group{width:100%}
.cell{width:33%;min-width:0;text-align:center;padding:4px}
.cell:has(details[open]){width:100%}
.cell>form{display:block;margin:0}
button.icon{width:100%;border:0;background:none;padding:2px}
.cell img{image-rendering:pixelated}
.cell .name{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:13px}
.cell.current{background:var(--panel)}
.cell.done .name{text-decoration:line-through;color:var(--sub)}
.cell>.edit>summary{font-size:13px}
table.month{width:100%;table-layout:fixed}
.month th,.month td{border:1px solid var(--line);padding:1px;vertical-align:top;
overflow:hidden;font-size:11px}
.switch{display:flex;align-items:center;justify-content:space-between;width:100%;gap:8px;
border:0;background:none;padding:4px 0;font-size:15px;color:var(--text);text-align:left}
.switch .track{flex:none;position:relative;width:40px;height:20px;border:2px solid var(--border);
background:var(--off)}
.switch.on .track{background:var(--button)}
.switch .knob{position:absolute;top:2px;left:2px;width:12px;height:12px;background:var(--border)}
.switch.on .knob{left:20px;background:var(--button_text)}
.switch form,form:has(>.switch){margin:0}
.row{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:6px 0}
.seg{display:flex}
.seg form{margin:0}
button.seg{border:2px solid var(--border);border-left-width:0;background:var(--bg);
color:var(--text);padding:3px 8px;font-size:14px}
.seg form:first-child button.seg{border-left-width:2px}
button.seg.on{background:var(--button);color:var(--button_text)}
.themes{display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end}
.themes form{margin:0}
button.swatch{display:flex;flex-direction:column;width:64px;padding:2px;background:none;
border:2px solid transparent;color:var(--text)}
button.swatch.on{border:2px solid var(--border)}
.band{display:block;height:8px;border:1px solid var(--line)}
.swatch{font-size:11px;text-align:center;white-space:nowrap}
.iconrow{justify-content:flex-start}
.iconrow .name{flex:1}
.pic{width:32px;height:32px;image-rendering:pixelated;border:2px solid var(--line)}
.acts{display:flex;gap:6px;align-items:center}
.acts form{margin:0}
main>.group{margin:10px -8px 6px}
button.go.on{border:2px solid var(--border);background:var(--panel);color:var(--text)}
.month td{height:auto}
.daylink{display:block;color:inherit;text-decoration:none;padding:2px;min-height:30px}
.pips{display:flex;flex-wrap:wrap;gap:2px;align-items:center;min-height:10px;margin-top:2px}
.dot{display:inline-block;width:6px;height:6px;background:var(--button)}
.dot.urgent{background:var(--urgent)}
.dot.done{background:var(--border);opacity:.7}
.today .dot{background:var(--button_text)}
.today .dot.urgent{background:var(--urgent)}
.today .dot.done{background:var(--border)}
.more{font-size:10px}
.month td[data-pick]{outline:2px solid var(--text);outline-offset:-2px}
.daylist{list-style:none;margin:0;padding:0}
.month form{display:block;margin:0}
.month button,.entry{display:block;max-width:100%;white-space:nowrap;overflow:hidden;
text-overflow:ellipsis;text-align:left}
.month summary{border:0;background:none;padding:0;font-size:11px}
.today{background:var(--button);color:var(--button_text)}
.today .entry,.today summary{color:var(--button_text);background:none}
.bars{list-style:none;margin:0;padding:0}
.bars li{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:0 8px;margin-bottom:6px}
.bars .name{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bar{grid-column:1/-1;height:8px;background:var(--button)}
.bars .bar.rest{background:var(--sub)}
table{border-collapse:collapse;font-size:13px}
pre{white-space:pre-wrap;font-size:13px}
"""
_WIDTHS = "".join(f".w{n}{{width:{n}%}}" for n in range(101))
# 색 견본은 다른 테마의 색도 보여야 하므로, 모든 테마의 바탕과 제목 줄과 버튼 색을 변수로도 둔다.
_SWATCH_VARS = "".join(f"--{name}-{part}:{values[key]};" for name, (_, values) in THEMES.items()
                       for part, key in (("bg", "bg"), ("title", "title"), ("button", "button")))
_SWATCHES = "".join(
    f'\nbutton.swatch[aria-label="{label}"] .b{n}{{background:var(--{name}-{part})}}'
    for name, (label, _) in THEMES.items()
    for n, part in ((1, "bg"), (2, "title"), (3, "button")))
STYLE = "".join(f"\nbody[data-theme={name}]{{{_variables(values)}{_SWATCH_VARS}}}"
                for name, (_, values) in THEMES.items()) + _LAYOUT + _SWATCHES + _WIDTHS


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
const k=document.getElementById("keys");let sent=false;
if(k)document.addEventListener("keydown",e=>{
if(sent||e.ctrlKey||e.altKey||e.metaKey||e.repeat)return;
if(e.key==="Backspace"){e.preventDefault();sent=true;location.href=k.dataset.back;return}
const f=k.querySelector('form[data-key="'+(e.key===" "?"0":e.key)+'"]');
if(f){e.preventDefault();sent=true;f.submit()}})
"""


def _hash(text):
    return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


POLICY = (f"default-src 'none'; script-src 'sha256-{_hash(SCRIPT)}'; "
          f"style-src 'sha256-{_hash(STYLE)}'; font-src 'self'; img-src 'self'; connect-src 'self'; "
          "form-action 'self'; frame-ancestors 'none'")
