"""Build 718 (Mark): Settings > Carousel > Cover Flow has a cover size slider and a reflection transparency slider; the preview shows the real size change.
Run: python3 tests/test_flow_sliders.py (screenshots in /tmp/claude-0/t/shots)"""
import sys, os, json, asyncio, base64, threading, http.server, functools, shutil, subprocess
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); from notice_auto import AUTO_NOTICE
from playwright.async_api import async_playwright
ROOT = '/tmp/claude-0/t/srv-flowsl'; PORT = 8918; SH = '/tmp/claude-0/t/shots'
shutil.rmtree(ROOT, ignore_errors=True); os.makedirs(ROOT); os.makedirs(SH, exist_ok=True)
HOOK = "window.__t = { set: function(c){ openSettings(c); }, close: function(){ closeSettings(); }, ev: function(js){ return eval(js); } };\n"
src = open(os.path.join(HERE, '..', 'www', 'index.html')).read(); mark = '  var coverFlow = null;\n'; assert src.count(mark) == 1
open(ROOT + '/index.html', 'w').write(src.replace(mark, mark + HOOK))
H = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT); H.log_message = lambda *a: None
srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
def img(name, size):
    p = f'{ROOT}/{name}.jpg'
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', f'testsrc2=size={size}x{size}', '-frames:v', '1', p], check=True)
    return 'data:image/jpeg;base64,' + base64.b64encode(open(p, 'rb').read()).decode()
REC = [{'name': 'Station %d' % i, 'url': 'https://radio.example/s%d' % i, 'favicon': img('c%d' % i, 400 + i * 8), 'stationuuid': 'st-%d' % i} for i in range(5)]
fails = []
def check(ok, m):
    print(('PASS ' if ok else 'FAIL ') + m)
    if not ok: fails.append(m)
async def run(b, scheme, car):
    T = f'[{scheme}]'
    seed = "localStorage.setItem('radioPlayerRecent', %s); localStorage.setItem('radioPlayerCarousel', %s); localStorage.setItem('radioPlayerTheme', %s);" % (json.dumps(json.dumps(REC)), json.dumps(json.dumps(car)), json.dumps(scheme))
    ctx = await b.new_context(viewport={'width': 327, 'height': 700}, device_scale_factor=3.3, is_mobile=True, has_touch=True, color_scheme=scheme)
    await ctx.add_init_script(AUTO_NOTICE); await ctx.add_init_script("try{ localStorage.setItem('radioPlayerTourDone','1'); %s }catch(e){}" % seed)
    pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.route('**/*', lambda r: r.continue_() if '127.0.0.1' in r.request.url else r.fulfill(status=200, content_type='application/json', body='[]') if '/json/' in r.request.url else r.abort())
    await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
    await pg.evaluate("__t.set('home-carousel')"); await pg.wait_for_timeout(1000)
    geo = await pg.evaluate("""()=>{ function g(id){ var e = document.getElementById(id), r = e.getBoundingClientRect(); return { w: Math.round(r.width), l: Math.round(r.left), r: Math.round(r.right), sw: e.scrollWidth, cw: e.clientWidth, vis: r.width > 0 && getComputedStyle(e).display !== 'none' }; }
        return { sz: g('flowSizeRange'), sh: g('flowReflTRange'), szl: g('flowSizeLabel'), shl: g('flowReflTLabel'), tl: g('flowTiltRange'), oldSel: !!document.getElementById('flowSizeSelect'), noShade: !document.getElementById('flowShadeRange'), pw: document.documentElement.clientWidth, szlt: document.getElementById('flowSizeLabel').textContent, shlt: document.getElementById('flowReflTLabel').textContent }; }""")
    print(T, geo)
    check(geo['sz']['vis'] and geo['sh']['vis'] and not geo['oldSel'] and geo['noShade'], f'{T} size and reflection transparency are sliders; the size drop-down is gone; no shadow slider')
    check(geo['sz']['w'] >= 200 and geo['sh']['w'] >= 200 and geo['tl']['w'] >= 200, f'{T} both sliders have room on a 327px screen (size {geo["sz"]["w"]}px, tilt {geo["tl"]["w"]}px, shadow {geo["sh"]["w"]}px)')
    check(geo['sz']['r'] <= geo['pw'] and geo['sh']['r'] <= geo['pw'] and geo['szl']['l'] >= 0, f'{T} nothing runs off the screen')
    check(geo['szl']['sw'] <= geo['szl']['cw'] + 1 and geo['shl']['sw'] <= geo['shl']['cw'] + 1, f'{T} labels are not cut off')
    await pg.evaluate("document.getElementById('flowSizeRange').scrollIntoView({block:'center'})"); await pg.wait_for_timeout(300)
    await pg.screenshot(path=f'{SH}/flowsl-{scheme}-rows.png')
    # size slider drives the carousel live
    async def setr(i, v):
        await pg.evaluate("(a)=>{ var r = document.getElementById(a[0]); r.value = a[1]; r.dispatchEvent(new Event('input', { bubbles: true })); }", [i, str(v)]); await pg.wait_for_timeout(500)
    saved = lambda: pg.evaluate("JSON.parse(localStorage.getItem('radioPlayerCarousel'))")
    for v in (140, 260):
        await setr('flowSizeRange', v)
        s = await pg.evaluate("[getComputedStyle(__t.ev('npHero')).getPropertyValue('--flow-size'), document.getElementById('flowSizeVal').textContent, Math.round(__t.ev('npHero').querySelector('.nph-slide').getBoundingClientRect().width)]")
        sv = await saved()
        check(s[0].strip() == f'{v}px' and s[1] == f'{v} px' and sv.get('sizePx') == v, f'{T} size {v}: carousel var {s[0]}, label {s[1]}, saved {sv.get("sizePx")}')
    # the preview shows the size change for real
    pv = {}
    for v in (120, 200, 260):
        await setr('flowSizeRange', v); await pg.wait_for_timeout(300)
        pv[v] = await pg.evaluate("""()=>{ var sl = __t.ev('npHero').querySelector('.nph-slide[aria-current=true]') || __t.ev('npHero').querySelector('.nph-slide'); var r = sl.getBoundingClientRect(); return [Math.round(r.width), Math.round(document.getElementById('carPreview').getBoundingClientRect().height)]; }""")
        await pg.screenshot(path=f'{SH}/flowsl-{scheme}-prev{v}.png')
    print(T, 'preview cover width / box height', pv)
    check(pv[120][0] < pv[200][0] < pv[260][0] and pv[260][0] - pv[120][0] > 60, f'{T} the cover really gets bigger in the preview {pv}')
    check(max(pv[k][1] for k in pv) - min(pv[k][1] for k in pv) <= 2, f'{T} the preview box keeps one height, so the sliders never jump {pv}')
    # reflection transparency
    async def refl():
        return await pg.evaluate("[getComputedStyle(document.documentElement).getPropertyValue('--flow-refl-k').trim(), getComputedStyle(__t.ev('npHero').querySelector('.nph-refl')).opacity]")
    r0 = await refl()
    check(r0 == ['1.00', '1'], f'{T} at 0% the reflection is as before {r0}')
    await setr('flowReflTRange', 100); r1 = await refl()
    check(r1 == ['0.00', '0'] and (await saved()).get('reflT') == 100, f'{T} at 100% the reflection is gone {r1}')
    await setr('flowReflTRange', 50); r2 = await refl()
    check(r2 == ['0.50', '0.5'], f'{T} at 50% it is half {r2}')
    await setr('flowSizeRange', 200)
    await pg.evaluate("document.getElementById('flowSizeRange').scrollIntoView({block:'center'})"); await pg.wait_for_timeout(300)
    await pg.screenshot(path=f'{SH}/flowsl-{scheme}-big-half.png')
    # Cover Flow (Albums) uses the same settings
    cf = await pg.evaluate("""__t.ev("(function(){ var out = []; [140, 200].forEach(function(px){ carouselCfg.sizePx = px; var host = document.createElement('div'); host.style.cssText = 'position:fixed;left:0;top:0;width:900px;height:420px'; document.body.appendChild(host); var cf = createCoverFlow(host, {}); cf.open(null, {}); out.push(cf._state().S); host.remove(); }); var cs = getComputedStyle(document.createElement('div')); var d = document.createElement('div'); d.className = 'cf-refl'; document.body.appendChild(d); var op = getComputedStyle(d).opacity; d.remove(); return JSON.stringify([out, op]); })()")""")
    print(T, 'cf', cf)
    cfv = json.loads(cf)
    check(cfv[0][0] < cfv[0][1] and cfv[1] == '0.5', f'{T} Cover Flow on Albums follows the size and reflection settings {cfv}')
    # build 720: Cover Flow's own corner radius, independent of the Shape menu
    rad = await pg.evaluate("[document.getElementById('flowRadiusRange').value, document.getElementById('flowRadiusRange').max, document.getElementById('flowRadiusVal').textContent, JSON.parse(localStorage.getItem('radioPlayerCarousel')).radius]")
    check(rad[3] is None and rad[2] == rad[0] + ' px', f'{T} before touching it the slider shows the Shape radius and nothing is saved {rad}')
    art = "getComputedStyle(__t.ev('npHero').querySelector('.nph-art')).borderTopLeftRadius"
    for v in (0, 40):
        await setr('flowRadiusRange', v)
        got = await pg.evaluate(art + " + ' ' + getComputedStyle(__t.ev('npHero').querySelector('.nph-refl')).borderTopLeftRadius")
        check(got.split()[0] == f'{v}px' and (await saved()).get('radius') == v, f'{T} radius {v}: cover {got}')
        await pg.screenshot(path=f'{SH}/flowsl-{scheme}-radius{v}.png')
    await pg.evaluate("document.documentElement.style.setProperty('--r-card', '3px'); document.documentElement.style.setProperty('--r-tile', '3px')"); await pg.wait_for_timeout(200)
    got = await pg.evaluate(art)
    check(got == '40px', f'{T} changing the Shape radius does not touch Cover Flow ({got})')
    cfr = await pg.evaluate("""__t.ev("(function(){ var host = document.createElement('div'); host.style.cssText = 'position:fixed;left:0;top:0;width:900px;height:420px'; document.body.appendChild(host); var cf = createCoverFlow(host, {}); cf.open(null, {}); var out = getComputedStyle(document.createElement('div')); var d = document.createElement('div'); d.className = 'cf-face'; document.body.appendChild(d); var r = getComputedStyle(d).borderTopLeftRadius; d.remove(); host.remove(); return r; })()")""")
    check(cfr == '40px', f'{T} Cover Flow on Albums uses it too ({cfr})')
    await pg.evaluate("document.documentElement.style.removeProperty('--r-card'); document.documentElement.style.removeProperty('--r-tile')")
    # reload: values kept; legacy Large still reads as 230
    check(not errs, f'{T} no page errors {errs[:2]}')
    await ctx.close()
async def legacy(b):
    car = {'mode': 'flow', 'size': 'l', 'tilt': 66, 'reflect': True}
    seed = "localStorage.setItem('radioPlayerRecent', %s); localStorage.setItem('radioPlayerCarousel', %s);" % (json.dumps(json.dumps(REC)), json.dumps(json.dumps(car)))
    ctx = await b.new_context(viewport={'width': 327, 'height': 700}, device_scale_factor=3.3, is_mobile=True, has_touch=True)
    await ctx.add_init_script(AUTO_NOTICE); await ctx.add_init_script("try{ localStorage.setItem('radioPlayerTourDone','1'); %s }catch(e){}" % seed)
    pg = await ctx.new_page()
    await pg.route('**/*', lambda r: r.continue_() if '127.0.0.1' in r.request.url else r.abort())
    await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
    await pg.evaluate("__t.set('home-carousel')"); await pg.wait_for_timeout(800)
    v = await pg.evaluate("[document.getElementById('flowSizeRange').value, document.getElementById('flowReflTRange').value, getComputedStyle(__t.ev('npHero')).getPropertyValue('--flow-size')]")
    check(v[0] == '230' and v[1] == '0' and v[2].strip() == '230px', f'old Large setting reads as 230 and no reflection transparency {v}')
    await ctx.close()
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        for s in ('dark', 'light'): await run(b, s, {'mode': 'flow', 'size': 'm', 'tilt': 66, 'reflect': True})
        await legacy(b)
        await b.close()
asyncio.run(main())
print('FAILED: %d' % len(fails) if fails else 'ALL PASS')
raise SystemExit(1 if fails else 0)
