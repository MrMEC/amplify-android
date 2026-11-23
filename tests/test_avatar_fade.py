"""Build 741 (Mark): the profile picture (top right) no longer fades out or becomes untappable on scroll; it stays visible and tappable on every page (Home's logo still fades).
Run: python3 tests/test_avatar_fade.py (screenshots in /tmp/claude-0/t/shots)"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__))); from notice_auto import AUTO_NOTICE
import asyncio, os, json, threading, http.server, functools, shutil
from playwright.async_api import async_playwright
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = '/tmp/claude-0/t/srv-avfade'; SHOTS = '/tmp/claude-0/t/shots'; PORT = 8881
shutil.rmtree(ROOT, ignore_errors=True); os.makedirs(ROOT); os.makedirs(SHOTS, exist_ok=True)
shutil.copy(os.path.join(HERE, '..', 'www', 'index.html'), ROOT + '/index.html')
H = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT); H.log_message = lambda *a: None
srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
ST = [{'name': 'Station %d' % i, 'urlToResolve': 'http://x/%d' % i, 'favicon': '', 'tags': '80s', 'stationuuid': 'u%d' % i} for i in range(40)]
SEED = ("if(!sessionStorage.getItem('s')){ sessionStorage.setItem('s','1'); localStorage.setItem('radioPlayerFavorites', %s); }") % json.dumps(json.dumps(ST))
fails = []
def check(ok, msg):
    print(('PASS ' if ok else 'FAIL ') + msg)
    if not ok: fails.append(msg)

async def swipe(cdp, dy):
    await cdp.send('Input.dispatchMouseEvent', {'type': 'mouseWheel', 'x': 195, 'y': 600, 'deltaX': 0, 'deltaY': dy})
    await asyncio.sleep(0.6)
PROBE = """(()=>{ var a = document.querySelector('#hbAvatar'), r = a.getBoundingClientRect(), b = a.closest('.hamburger-btn');
  var hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  return { op: +getComputedStyle(a).opacity, pe: getComputedStyle(b).pointerEvents, hit: !!(hit && b.contains(hit)), y: window.scrollY, logo: +getComputedStyle(document.querySelector('.sidebar-top .brand')).opacity }; })()"""
async def run(B, theme):
    c = await B.new_context(viewport={'width': 327, 'height': 675}, device_scale_factor=3.3, is_mobile=True, has_touch=True, color_scheme=theme)
    await c.add_init_script(AUTO_NOTICE); await c.add_init_script(SEED)
    pg = await c.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    cdp = await c.new_cdp_session(pg)
    await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
    for dy in (30, 300, -120, 400):
        await swipe(cdp, dy); s = await pg.evaluate(PROBE)
        check(s['op'] == 1 and s['pe'] != 'none' and s['hit'], f'[{theme}] after scrolling {dy} (page at {s["y"]}): avatar showing and tappable {s}')
    await pg.screenshot(path=f'{SHOTS}/avfade-{theme}-scrolled.png', clip={'x': 0, 'y': 0, 'width': 327, 'height': 140})
    await pg.evaluate("document.querySelector('#hbAvatar').closest('.hamburger-btn').click()"); await pg.wait_for_timeout(500)
    check(await pg.evaluate("document.body.classList.contains('drawer-open') || document.querySelectorAll('.open').length > 0"), f'[{theme}] tapping it, scrolled, opens the menu/profile')
    check(not errs, f'[{theme}] no page errors {errs}')
    await c.close()
async def main():
    async with async_playwright() as p:
        B = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        for t in ('dark', 'light'): await run(B, t)
        await B.close()
    print('ALL PASSED' if not fails else f'FAILS {len(fails)}')
    raise SystemExit(1 if fails else 0)
asyncio.run(main())
