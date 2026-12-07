import base64
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request
import websocket

BASE=Path('C:/Users/lenovo/Documents/Codex/2026-11-21/gei-wo')
WORK=Path(__file__).parent
LOG=WORK/'browser_server.log'
python=Path('F:/山东文旅agent/短视频一键适配/.venv/Scripts/python.exe')
env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1', STREAMLIT_BROWSER_GATHER_USAGE_STATS='false')
env['TRAVEL_DEV_MODE']='false'
env['TRAVEL_PIPELINE_MODE']='agents'
server=subprocess.Popen([str(python),'-B','-m','streamlit','run',str(WORK/'preview_deployed_ui.py'),'--server.port=8527','--server.address=127.0.0.1','--server.headless=true','--browser.gatherUsageStats=false','--server.fileWatcherType=none'],cwd=BASE,env=env,stdout=LOG.open('w',encoding='utf-8'),stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
edge=None
try:
    for _ in range(50):
        try:
            urllib.request.urlopen('http://127.0.0.1:8527/_stcore/health',timeout=1)
            break
        except Exception:
            time.sleep(.2)
    edge=subprocess.Popen(['C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe','--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--remote-debugging-port=9347','--remote-debugging-address=127.0.0.1','--remote-allow-origins=http://localhost:9347','--user-data-dir='+str(WORK/'edge_profile'),'--window-size=1800,1280','http://127.0.0.1:8527/?preview=content'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    targets=[]
    for _ in range(100):
        try:
            targets=json.load(urllib.request.urlopen('http://127.0.0.1:9347/json',timeout=1))
            if any(t.get('type')=='page' and '8527' in t.get('url','') for t in targets):break
        except Exception:pass
        time.sleep(.2)
    target=next(t for t in targets if t.get('type')=='page' and '8527' in t.get('url',''))
    ws=websocket.create_connection(target['webSocketDebuggerUrl'],origin='http://localhost:9347',timeout=20)
    counter=0
    def call(method,params=None):
        global counter
        counter+=1
        ws.send(json.dumps({'id':counter,'method':method,'params':params or {}}))
        while True:
            msg=json.loads(ws.recv())
            if msg.get('id')==counter:
                if 'error' in msg:raise RuntimeError(msg['error'])
                return msg.get('result',{})
    def js(expr):
        result=call('Runtime.evaluate',{'expression':expr,'returnByValue':True,'awaitPromise':True})
        if result.get('exceptionDetails'):raise RuntimeError(result['exceptionDetails'])
        return result['result'].get('value')
    def screen(name):
        shot=call('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False,'fromSurface':True})
        (WORK/name).write_bytes(base64.b64decode(shot['data']))
    call('Page.enable')
    call('Emulation.setDeviceMetricsOverride',{'width':1800,'height':1280,'deviceScaleFactor':1,'mobile':False})
    for _ in range(120):
        if js("!!document.querySelector('.ui-nav-link') && !!window.__shandongStudioNavigation"):break
        time.sleep(.25)
    assert js("!!window.__shandongStudioNavigation"), 'Navigation script not running'
    print('NAV READY:',True,flush=True)
    print('INITIAL:',js("({errors:Array.from(document.querySelectorAll('[data-testid=stException]')).map(x=>x.innerText),sections:document.querySelectorAll('.ui-anchor').length,active:document.querySelector('.ui-nav-link.active')?.dataset.uiSection,overflow:document.documentElement.scrollWidth>innerWidth})"),flush=True)
    assert js("document.querySelectorAll('.ui-anchor').length === 5 && !document.querySelector('[data-testid=stException]')"), 'Missing sections or page error'
    print('STYLE:', js("({topbarTop:document.querySelector('.ui-topbar').getBoundingClientRect().top,headerBottom:document.querySelector('[data-testid=stHeader]').getBoundingClientRect().bottom,sidebar:getComputedStyle(document.querySelector('[data-testid=stSidebar]')).backgroundColor,tabColor:getComputedStyle(document.querySelector('[role=tab][aria-selected=true]')).color,tabMarkup:document.querySelector('[role=tab][aria-selected=true]').outerHTML,progressColor:getComputedStyle(document.querySelector('[data-testid=stProgressBarTrack] > div')).backgroundColor})"),flush=True)
    assert js("document.querySelector('.ui-topbar').getBoundingClientRect().top >= document.querySelector('[data-testid=stHeader]').getBoundingClientRect().bottom"), 'Toolbar covers page title'
    screen('frontend_actual_top.png')
    js("document.querySelector('[data-ui-section=platforms]').click()")
    time.sleep(1.3)
    print('PLATFORMS:',js("({active:document.querySelector('.ui-nav-link.active')?.dataset.uiSection,top:document.getElementById('section-platforms').getBoundingClientRect().top,headings:Array.from(document.querySelectorAll('h3')).map(x=>x.innerText).slice(-5)})"),flush=True)
    assert js("document.querySelector('.ui-nav-link.active')?.dataset.uiSection === 'platforms'"), 'Platform navigation failed'
    print('LAYOUT:',js("Array.from(document.querySelectorAll('[class*=st-key-ui_copy_], [class*=st-key-ui_video_]')).slice(0,2).map(e=>({x:e.getBoundingClientRect().x,width:e.getBoundingClientRect().width}))"),flush=True)
    screen('frontend_actual_platforms.png')
    for label in ('快手','小红书','视频号','哔哩哔哩','抖音'):
        import json as _json
        js("Array.from(document.querySelectorAll('[role=tab]')).find(t=>t.innerText.trim()==="+_json.dumps(label)+").click()")
        assert js("Array.from(document.querySelectorAll('[role=tab][aria-selected=true]')).some(t=>t.innerText.trim()==="+_json.dumps(label)+")"), label
    print('PLATFORM TABS: all 5 passed',flush=True)
    js("document.querySelector('[data-ui-section=analysis]').click()")
    time.sleep(1.2)
    print('ANALYSIS:',js("document.querySelector('.ui-nav-link.active')?.dataset.uiSection"),flush=True)
    assert js("document.querySelector('.ui-nav-link.active')?.dataset.uiSection === 'analysis'"), 'Analysis navigation failed'
    # Verify scroll observation without clicking a link.
    js("document.querySelector('[data-testid=stMain]').scrollTo({top:0,behavior:'instant'})")
    time.sleep(.4)
    print('SCROLL BACK:',js("document.querySelector('.ui-nav-link.active')?.dataset.uiSection"),flush=True)
    assert js("document.querySelector('.ui-nav-link.active')?.dataset.uiSection === 'create'"), 'Scroll highlight failed'
    call('Emulation.setDeviceMetricsOverride',{'width':390,'height':844,'deviceScaleFactor':1,'mobile':True})
    time.sleep(.6)
    print('MOBILE:',js("({overflow:document.documentElement.scrollWidth>innerWidth,width:innerWidth,sections:document.querySelectorAll('.ui-anchor').length})"),flush=True)
    assert js("document.documentElement.scrollWidth<=innerWidth"), 'Mobile horizontal overflow'
    screen('frontend_actual_mobile.png')
    call('Browser.close')
except Exception as exc:
    print(type(exc).__name__, str(exc),flush=True)
    raise
finally:
    if edge and edge.poll() is None:
        edge.terminate()
    server.terminate()
    server.wait(timeout=20)
