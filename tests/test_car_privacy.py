"""Nothing played in Privacy mode appears or plays on Android Auto (Mark): the phone sends the car no
resume entry or queue for it, flags the load as private, keeps no recent, play counts or episode
progress for it (also after Privacy mode is turned off while it is still loaded), and stops it when
the car reports it. Run: python3 tests/test_car_privacy.py"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__))); from notice_auto import AUTO_NOTICE
import os, json, asyncio
_here = os.path.dirname(os.path.abspath(__file__))
_src = open(os.path.join(_here, 'test_privacy.py')).read()
_src = _src[:_src.index('\nasync def main():')].replace('PORT = 8869', 'PORT = 8873').replace('srv-privacy', 'srv-carprivacy')
_src = _src.replace("   if(k==='fetchText')", """   if(k==='setCarResume'||k==='setCarQueue'||k==='setPrivacy') return function(a){ (window.__calls=window.__calls||[]).push([k,a]); return Promise.resolve({car:false}); };
   if(k==='fetchText')""")
# a hook into the page's own scope
_src = _src.replace("shutil.copy(os.path.join(HERE, '..', 'www', 'index.html'), ROOT)", """_h = open(os.path.join(HERE, '..', 'www', 'index.html')).read()
_h = _h.replace('  window.AmplifyItemPrivate = function(){', '  window.__ev = function(c){ return eval(c); };\\n  window.AmplifyItemPrivate = function(){', 1)
open(ROOT + '/index.html', 'w').write(_h)""")
__file__ = os.path.join(_here, 'test_privacy.py')
exec(_src)

EP = "{ type: 'podcast', guid: 'ep-%s', name: 'Episode %s', collectionName: 'Show', episodeUrl: 'http://127.0.0.1:8873/%s.mp3', duration: 1800 }"
STATE = """({ calls: (window.__calls||[]).map(function(c){ return [c[0], JSON.stringify(c[1])]; }),
  priv: window.__loads.map(function(a){ return !!a.priv; }),
  recent: JSON.parse(localStorage.getItem('radioPlayerRecent')||'[]').map(function(r){ return r.name; }) })"""


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        ctx = await b.new_context(viewport={'width': 327, 'height': 700}, is_mobile=True, has_touch=True)
        await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
        pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.route('**/*', route)
        await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
        ev = lambda c: pg.evaluate("c => window.__ev(c)", c)
        async def play(n, wait=3000):
            await pg.evaluate("window.__calls = []; window.__loads = []")
            await ev("playStation(%s)" % (EP % (n, n, n))); await pg.wait_for_timeout(wait)
            await ev("saveCurrentPodcastProgress(); playCountTick()"); await pg.wait_for_timeout(500)
            return await pg.evaluate(STATE)
        progress = lambda: ev("getAllPodcastProgress().then(function(a){ return a.map(function(r){ return r.guid; }).sort(); })")
        await ev("privacySet(false)")
        r = await play('a')
        car = [k for k, _ in r['calls']]
        check(r['priv'] and not any(r['priv']), f"(off) the load isn't private {r['priv']}")
        check('setCarResume' in car or 'setCarQueue' in car, f'(off) the car gets it as before {car}')
        check('Episode a' in r['recent'] and 'ep-a' in await progress(), '(off) it is kept')
        await ev("privacySet(true)")
        check(await pg.evaluate("window.__calls.some(function(c){ return c[0]==='setPrivacy' && c[1].on === true; })"), 'the phone is told Privacy mode is on')
        r = await play('b')
        check(r['priv'] and all(r['priv']), f"the load is marked private {r['priv']}")
        check(not [k for k, a in r['calls'] if k != 'setPrivacy' and 'ep-b' in a], f"nothing of it goes to the car {r['calls']}")
        check('Episode b' not in r['recent'] and 'ep-b' not in await progress(), f"not kept {r['recent']}")
        await pg.evaluate("window.__calls = []")
        await ev("privacySet(false); saveCurrentPodcastProgress(); updatePlayerMeta(currentStation)"); await pg.wait_for_timeout(2500)
        late = await pg.evaluate(STATE)
        check('ep-b' not in await progress() and not [k for k, a in late['calls'] if k != 'setPrivacy' and 'ep-b' in a], f"still private after Privacy mode is turned off {late['calls']}")
        await pg.evaluate("window.__emit('privatecar', {})"); await pg.wait_for_timeout(800)
        s = await pg.evaluate("({ cur: window.__ev('currentStation'), text: document.getElementById('noticeTitle').textContent })")
        check(s['cur'] is None, 'the car reporting it stops playback')
        check(s['text'] == 'Not played in the car', f"and says why: {s['text']}")
        await pg.screenshot(path=f'{SHOTS}/car-privacy.png')
        r = await play('b')
        check(r['priv'] and not any(r['priv']) and 'Episode b' in r['recent'], 'played again outside Privacy mode, it counts as usual')
        check(not errs, f'no page errors {errs[:2]}')
        await b.close()
    print('ALL PASS' if not fails else f'FAILED {fails}')

asyncio.run(main())
