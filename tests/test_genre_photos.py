"""Build 785: every genre card carries a photo under one shared colour wash; with no photo (offline) the card keeps its colour and icon.
Run: python3 tests/test_genre_photos.py (screenshots in /tmp/claude-0/t/shots). Pexels is stubbed with generated pictures."""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__))); from notice_auto import AUTO_NOTICE
import asyncio, os, io, shutil, threading, http.server, functools, random
from playwright.async_api import async_playwright
from PIL import Image, ImageDraw
PORT = 8815
root = '/tmp/claude-0/t/srv_gphoto'; shots = '/tmp/claude-0/t/shots'
os.makedirs(shots, exist_ok=True); shutil.rmtree(root, ignore_errors=True); os.makedirs(root)
_src = open(os.path.join(os.path.dirname(__file__), '..', 'www', 'index.html')).read()
_mark = '  var coverFlow = null;\n'
assert _src.count(_mark) == 1
open(root + '/index.html', 'w').write(_src.replace(_mark, _mark + 'window.__gp = function(g){ return genrePhotoId(g); }; window.__sg = function(g){ searchByTag(g); };\n'))
shutil.copytree(os.path.join(os.path.dirname(__file__), '..', 'www', 'fonts'), root + '/fonts')
H = functools.partial(http.server.SimpleHTTPRequestHandler, directory=root)
class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), functools.partial(Q, directory=root))
threading.Thread(target=srv.serve_forever, daemon=True).start()
fails = []
def check(c, m):
    print(('PASS ' if c else 'FAIL ') + m)
    if not c: fails.append(m)
def fake(seed):
    r = random.Random(seed); im = Image.new('RGB', (640, 420), (r.randint(40, 200), r.randint(40, 200), r.randint(40, 200)))
    d = ImageDraw.Draw(im)
    for _ in range(14): x, y = r.randint(0, 640), r.randint(0, 420); d.ellipse((x, y, x + r.randint(40, 200), y + r.randint(40, 200)), fill=(r.randint(0, 255), r.randint(0, 255), r.randint(0, 255)))
    b = io.BytesIO(); im.save(b, 'JPEG'); return b.getvalue()
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        for mode in ('photos', 'offline'):
            for theme in (('dark', 'light') if mode == 'photos' else ('dark',)):
                T = f'[{mode} {theme}]'
                ctx = await b.new_context(viewport={'width': 327, 'height': 709}, device_scale_factor=3, is_mobile=True, has_touch=True, color_scheme=theme)
                await ctx.add_init_script(AUTO_NOTICE)
                await ctx.add_init_script("localStorage.setItem('radioPlayerGenreOrder', JSON.stringify(['Acoustic','Alternative','Bass','Big Band','Britpop','Christmas','Zydeco Mix','Quirky Thing']));")
                pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
                async def route(r):
                    u = r.request.url
                    if '127.0.0.1' in u: return await r.continue_()
                    if 'images.pexels.com' in u and mode == 'photos':
                        return await r.fulfill(status=200, content_type='image/jpeg', body=fake(u))
                    return await r.abort()
                await pg.route('**/*', route)
                await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
                await pg.evaluate("document.querySelector('.mobile-nav-btn[data-nav=search]').click()"); await pg.wait_for_timeout(1500)
                n = await pg.evaluate("document.querySelectorAll('#stationsGrid .gb-grid > .gb-card').length")
                ph = await pg.evaluate("document.querySelectorAll('#stationsGrid .gb-grid > .gb-card.has-photo').length")
                icons = await pg.evaluate("Array.from(document.querySelectorAll('#stationsGrid .gb-grid > .gb-card .gb-card-icon')).filter(function(i){ return getComputedStyle(i).display !== 'none'; }).length")
                if mode == 'photos':
                    check(n >= 18 and ph == n, f'{T} every genre card has a photo {ph}/{n}')
                    check(icons == n, f'{T} every card keeps its icon {icons}/{n}')
                    bg = await pg.evaluate("getComputedStyle(document.querySelector('#stationsGrid .gb-grid > .gb-card.has-photo')).backgroundImage.slice(0, 60)")
                    check('pexels' in bg, f'{T} background is the photo {bg}')
                    await pg.evaluate("document.querySelector('#stationsGrid .gb-grid').scrollIntoView()"); await pg.wait_for_timeout(300)
                    await pg.screenshot(path=f'{shots}/genre-{theme}-photos.png')
                    await pg.evaluate("window.scrollBy(0, 480)"); await pg.wait_for_timeout(300)
                    await pg.screenshot(path=f'{shots}/genre-{theme}-photos2.png')
                else:
                    check(n >= 18 and ph == 0 and icons == n, f'{T} offline: colour cards with icons {ph}/{n}, icons {icons}')
                    await pg.screenshot(path=f'{shots}/genre-offline.png')
                if mode == 'photos' and theme == 'dark':
                    ids = await pg.evaluate("['Acoustic','Alternative','Bass','Big Band','Britpop','Christmas','Zydeco Mix','Quirky Thing','Drum & Bass','Lofi Beats'].map(function(g){ return [g, __gp(g)]; })")
                    check(all(i[1] for i in ids), f'{T} unlisted genres still get a photo {ids}')
                    check(dict(ids)['Christmas'] == 1708601 and dict(ids)['Big Band'] == dict(ids)['Big Band'], f'{T} Christmas has its own')
                if mode == 'photos' and theme == 'dark':
                    await pg.evaluate("""(function(){ var row=document.createElement('div'); row.className='gb-top';
                      function mk(cls){ var c=document.createElement('div'); c.className=cls; var s=document.createElementNS('http://www.w3.org/2000/svg','svg'); s.setAttribute('class','gb-topcard-icon'); c.appendChild(s); row.appendChild(c); }
                      mk('gb-topcard has-photo'); mk('gb-topcard'); document.body.appendChild(row); window.__r=row; })()""")
                    d = await pg.evaluate("[getComputedStyle(__r.children[0].querySelector('.gb-topcard-icon')).display, getComputedStyle(__r.children[1].querySelector('.gb-topcard-icon')).display]")
                    check(d[0] == 'none' and d[1] != 'none', f'{T} top picks: icon hidden on a photo, shown as placeholder {d}')
                if mode == 'photos':
                    await pg.evaluate("__sg('Jazz')"); await pg.wait_for_timeout(2500)
                    h = await pg.evaluate("(function(){ var e=document.querySelector('.gp-hero'); if(!e) return null; var cs=getComputedStyle(e), ic=e.querySelector('.gp-hero-icon'); return [e.classList.contains('has-photo'), cs.backgroundImage.slice(0,70), ic ? getComputedStyle(ic).display : 'noicon']; })()")
                    check(h and h[0] and '9002884' in h[1] and h[2] == 'none', f'{T} genre page hero uses the Jazz photo {h}')
                    await pg.screenshot(path=f'{shots}/genre-{theme}-hero.png')
                if mode == 'offline':
                    await pg.evaluate("__sg('Jazz')"); await pg.wait_for_timeout(2500)
                    h = await pg.evaluate("(function(){ var e=document.querySelector('.gp-hero'); var ic=e && e.querySelector('.gp-hero-icon'); return e ? [e.classList.contains('has-photo'), ic ? getComputedStyle(ic).display : 'noicon'] : null; })()")
                    check(h and not h[0] and h[1] != 'none', f'{T} offline hero keeps colour and icon {h}')
                check(not errs, f'{T} no page errors {errs[:2]}')
                await ctx.close()
        await b.close()
    print('ALL PASSED' if not fails else 'FAILS %d' % len(fails))
asyncio.run(main())
