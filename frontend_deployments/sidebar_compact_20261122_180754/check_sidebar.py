import base64
import json
from pathlib import Path
import subprocess
import time
import urllib.request

import websocket

WORK = Path(__file__).parent
PROJECT = WORK.parents[1] / 'ShanDong_Travel'
edge = None
ws = None
counter = 0


def call(method, params=None):
    global counter
    counter += 1
    ws.send(json.dumps({'id': counter, 'method': method, 'params': params or {}}))
    while True:
        result = json.loads(ws.recv())
        if result.get('id') == counter:
            if 'error' in result:
                raise RuntimeError(result['error'])
            return result.get('result', {})


def js(expression):
    result = call('Runtime.evaluate', {'expression': expression, 'returnByValue': True, 'awaitPromise': True})
    if result.get('exceptionDetails'):
        raise RuntimeError(result['exceptionDetails'])
    return result['result'].get('value')


def screenshot(name):
    result = call('Page.captureScreenshot', {'format': 'png', 'captureBeyondViewport': False})
    (WORK / name).write_bytes(base64.b64decode(result['data']))


metrics = """(() => {
  const sidebar = document.querySelector('[data-testid=stSidebar]');
  const content = document.querySelector('[data-testid=stSidebarContent]');
  const footer = document.querySelector('.ui-sidebar-footer');
  return {width:sidebar.getBoundingClientRect().width, height:innerHeight,
    contentHeight:content.clientHeight, scrollHeight:content.scrollHeight,
    footerBottom:footer.getBoundingClientRect().bottom,
    navHeight:document.querySelector('.ui-navigation').getBoundingClientRect().height,
    linkFont:getComputedStyle(document.querySelector('.ui-nav-copy strong')).fontSize,
    mainWidth:document.querySelector('[data-testid=stMain]').getBoundingClientRect().width,
    errors:document.querySelectorAll('[data-testid=stException]').length};
})()"""

try:
    edge = subprocess.Popen([
        'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
        '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
        '--remote-debugging-port=9351', '--remote-debugging-address=127.0.0.1',
        '--remote-allow-origins=http://localhost:9351',
        '--user-data-dir=' + str(WORK / 'edge_profile'),
        '--window-size=1440,900', 'http://127.0.0.1:8531/',
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    for _ in range(80):
        try:
            targets = json.load(urllib.request.urlopen('http://127.0.0.1:9351/json', timeout=1))
            target = next(t for t in targets if t.get('type') == 'page' and '8531' in t.get('url', ''))
            break
        except Exception:
            time.sleep(.25)
    else:
        raise RuntimeError('Browser not ready')
    ws = websocket.create_connection(target['webSocketDebuggerUrl'], origin='http://localhost:9351', timeout=20)
    call('Page.enable')
    for _ in range(80):
        if js("!!document.querySelector('.ui-sidebar-footer') && !!window.__shandongStudioNavigation"):
            break
        time.sleep(.25)
    else:
        raise RuntimeError('Application not ready')
    assert js("!!Array.from(document.querySelectorAll('style')).find(s=>s.textContent.includes('.ui-brand') && s.textContent.includes('--ui-green'))")
    js("window.__sidebarTheme=Array.from(document.querySelectorAll('style')).find(s=>s.textContent.includes('.ui-brand') && s.textContent.includes('--ui-green')); window.__sidebarCurrentCSS=window.__sidebarTheme.textContent")
    before_css = (WORK / 'theme.before.css').read_text(encoding='utf-8')
    report = []
    for width, height in [(1440, 900), (1396, 773), (1366, 768), (1280, 720), (1280, 650)]:
        call('Emulation.setDeviceMetricsOverride', {'width': width, 'height': height, 'deviceScaleFactor': 1, 'mobile': False})
        js('window.__sidebarTheme.textContent=' + json.dumps(before_css))
        time.sleep(.2)
        before = js(metrics)
        if height == 768:
            screenshot('sidebar_before.png')
        js('window.__sidebarTheme.textContent=window.__sidebarCurrentCSS')
        time.sleep(.2)
        after = js(metrics)
        report.append({'viewport': [width, height], 'before': before, 'after': after})
        print(json.dumps(report[-1], ensure_ascii=False), flush=True)
        assert abs(before['width'] - after['width']) < .1, 'Sidebar width changed'
        assert abs(before['mainWidth'] - after['mainWidth']) < .1, 'Main area width changed'
        assert after['errors'] == 0, 'Page error'
        assert after['footerBottom'] <= height, 'Footer still clipped'
        assert after['scrollHeight'] <= after['contentHeight'] + 1, 'Sidebar still needs scrolling'
        if height == 768:
            screenshot('sidebar_after.png')
    js("document.querySelector('[data-ui-section=analysis]').click()")
    time.sleep(1)
    assert js("document.querySelector('.ui-nav-link.active')?.dataset.uiSection === 'analysis'"), 'Navigation failed'
    js("document.querySelector('[data-testid=stMain]').scrollTo({top:0,behavior:'instant'})")
    time.sleep(.4)
    assert js("document.querySelector('.ui-nav-link.active')?.dataset.uiSection === 'create'"), 'Scroll highlight failed'
    print('Navigation and scroll highlight: PASS', flush=True)
    (WORK / 'browser_results.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    call('Browser.close')
finally:
    if ws:
        ws.close()
    if edge and edge.poll() is None:
        edge.terminate()
