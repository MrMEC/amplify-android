"""Build 735 (Mark): Related Artists at the bottom of artist pages (library artists, tap opens them), editable.
Run: python3 tests/test_related_artists.py (screenshots in /tmp/claude-0/t/shots)"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__))); from notice_auto import AUTO_NOTICE
import asyncio, os, json, threading, http.server, functools, shutil, subprocess
from playwright.async_api import async_playwright

PORT = 8897
root = '/tmp/claude-0/t/srv_related'
shots = '/tmp/claude-0/t/shots'
os.makedirs(shots, exist_ok=True)
shutil.rmtree(root, ignore_errors=True); os.makedirs(root)
HOOK = ("window.__t = { n: function(){ return libraryTracks.length; }, ev: function(js){ return eval(js); } };\n")
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'www', 'index.html')).read()
_mark = '  var coverFlow = null;\n'
assert _src.count(_mark) == 1
open(root + '/index.html', 'w').write(_src.replace(_mark, _mark + HOOK))
M = root + '/Music'; os.makedirs(M)
ROCK = ['Ann Rivers', 'The Incredibly Long Named Orchestra of Wonders', 'Dusty Highway', 'Black Tambourine', 'Neon Canyon', 'Stone Harbor', 'Velvet Static', 'Paper Lanterns']
HIP = ['Bob Cypher', 'Mic Check Collective', 'Lyrical Tide', 'Concrete Poets', 'Dre Valentine', 'Block Party Kings', 'Rhyme Syndicate', 'Turntable Joe']
JAZZ = ['Miles Apart Quartet', 'Blue Corner Trio', 'Smoky Room Sextet', 'Late Night Keys', 'Coltrane Echoes', 'Velvet Brass']
ELEC = ['Pulse Engine', 'Glitch Garden', 'Analog Dreams', 'Chrome Horizon', 'Synth Cathedral', 'Bassline Atlas']
POP = ['Sugar Skyline', 'Candy Radio', 'Lola Sparks', 'Pop Rocket', 'Bright Avenue', 'Moonlight Disco']
SONGS = []
for names, genre, y0 in ((ROCK, 'Rock', 1988), (HIP, 'Hip-Hop', 1996), (JAZZ, 'Jazz', 1962), (ELEC, 'Electronic', 2008), (POP, 'Pop', 2014)):
    for i, a in enumerate(names):
        for j in range(2):
            SONGS.append((f'{a} Song {j+1}', a, genre, y0 + i, f'{a} - The Definitive Collection Volume {j+1}'))
SONGS.append(('Lone Wolf One', 'Lone Wolf', '', 2001, 'Lone Wolf LP'))
for i,(t,a,g,y,al) in enumerate(SONGS):
    meta=['-metadata',f'title={t}','-metadata',f'artist={a}','-metadata',f'album={al}','-metadata',f'date={y}']+(['-metadata',f'genre={g}'] if g else [])
    subprocess.run(['ffmpeg','-loglevel','error','-y','-f','lavfi','-i',f'sine=frequency={300+i*7}:duration=1','-c:a','libmp3lame','-b:a','24k']+meta+[f'{M}/{i:03d}.mp3'],check=True)
class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self,*a): pass
srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), functools.partial(Q, directory=root))
threading.Thread(target=srv.serve_forever, daemon=True).start()
files = [{'uri': f'http://127.0.0.1:{PORT}/Music/{f}', 'name': f, 'relPath': f'Music/{f}', 'type': 'audio/mpeg','size': os.path.getsize(f'{M}/{f}'), 'lastModified': 1700000000000} for f in sorted(os.listdir(M))]
MOCK = """(function(){ var picked = %s, listeners = {};
 var impl = { pickMusicFolder: function(){ return Promise.resolve({folder:'Music', files:picked, truncated:false}); },
   cacheCheck: function(){ return Promise.resolve({ url: 'file:///cache/x.mp3' }); },
   addListener: function(n, f){ (listeners[n] = listeners[n] || []).push(f); return Promise.resolve({remove:function(){}}); } };
 var P = new Proxy({}, {get:function(t,k){ if(k==='then') return undefined; if(k==='setCarLibraryPart') return undefined; if(impl[k]) return impl[k]; return function(){ return Promise.resolve({}); }; }});
 window.Capacitor = { isNativePlatform:function(){return true;}, getPlatform:function(){return 'android';}, registerPlugin:function(){ return P; }, Plugins:{AmplifyPlayer:P}, convertFileSrc:function(u){return u;} };
})();""" % json.dumps(files)
fails = []
def check(c,m):
    print(('PASS ' if c else 'FAIL ')+m)
    if not c: fails.append(m)
async def route(r):
    u=r.request.url
    if '127.0.0.1' in u: return await r.continue_()
    if '/json/' in u: return await r.fulfill(status=200,content_type='application/json',body='[]')
    return await r.abort()
async def load(pg):
    await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
    await pg.evaluate("""(function(){ var ov=document.getElementById('addMusicOverlay'); if(ov) ov.classList.add('open');
      var btn=document.getElementById('addMusicFolderBtn'); btn.disabled=false; btn.click(); })()""")
    for _ in range(120):
        await pg.wait_for_timeout(500)
        if await pg.evaluate('__t.n()') >= len(SONGS): break
    await pg.wait_for_timeout(1500)
    await pg.evaluate("try{ document.getElementById('addMusicOverlay').classList.remove('open'); hideImportPanel(); setStatus('', false); }catch(e){}")
RELNAMES = "Array.from(document.querySelectorAll('#artistRelated .tile')).map(function(t){return (t.querySelector('.tile-name, .name, [class*=name]')||t).textContent.trim();})"
async def open_artist(pg, name):
    await pg.evaluate("__t.ev(%s)" % json.dumps("openArtistPage(artistMatchKey(%s))" % json.dumps(name))); await pg.wait_for_timeout(1800)
async def to_bottom(pg):
    await pg.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)"); await pg.wait_for_timeout(700)
async def run(b, scheme, w, h, dpr):
    T=f'[{scheme} {w}]'
    ctx = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=dpr, is_mobile=True, has_touch=True, color_scheme=scheme)
    await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
    await ctx.add_init_script("try{ localStorage.setItem('radioPlayerTheme', %s); }catch(e){}" % json.dumps(scheme))
    pg = await ctx.new_page(); errs=[]; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.route('**/*', route)
    await load(pg)
    await open_artist(pg, 'Ann Rivers'); await to_bottom(pg)
    names = await pg.evaluate(RELNAMES)
    head = await pg.evaluate("(()=>{var h=document.querySelector('#stationsGrid [data-related-sec].grid-section-label');return h?h.textContent:null;})()")
    check(head and head.startswith('Related Artists'), f'{T} heading present {head}')
    check(len(names) == 7 and all(any(r == n for r in ROCK) for n in names), f'{T} only her 7 rock peers, no padding {len(names)}')
    check(len(names) >= 6, f'{T} mostly rock artists {names}')
    check(not any('Ann Rivers' == n for n in names), f'{T} not herself')
    order = await pg.evaluate("(()=>{var g=document.querySelector('#artistGenres'),r=document.querySelector('#artistRelated');return g&&r&&g.getBoundingClientRect().top<r.getBoundingClientRect().top;})()")
    check(order, f'{T} Related sits below Genres, at the bottom')
    await pg.screenshot(path=f'{shots}/related-bottom-{scheme}-{w}.png')
    # tap a tile -> that artist's page
    first = names[0]
    await pg.evaluate("document.querySelector('#artistRelated .tile').click()"); await pg.wait_for_timeout(1500)
    title = await pg.evaluate("__t.ev(\"activeArtistKey\")")
    check(title and title != 'ann rivers', f'{T} tap opens the related artist ({title})')
    await open_artist(pg, 'Ann Rivers'); await to_bottom(pg)
    # edit dialog
    await pg.evaluate("document.getElementById('artistRelatedEditBtn').click()"); await pg.wait_for_timeout(600)
    await pg.screenshot(path=f'{shots}/related-edit-{scheme}-{w}.png')
    rows = await pg.evaluate("document.querySelectorAll('#relatedEditRows .rel-edit-row').length")
    check(rows == 7, f'{T} dialog lists them {rows}')
    box = await pg.evaluate("(()=>{var r=document.getElementById('relatedEditPanel').getBoundingClientRect();return [r.top,r.bottom,innerHeight];})()")
    check(box[0] >= 0 and box[1] <= box[2], f'{T} dialog fits the screen {box}')
    removed = await pg.evaluate("document.querySelector('#relatedEditRows .rel-edit-name').textContent")
    await pg.evaluate("document.querySelector('#relatedEditRows .genre-edit-x').click()")
    await pg.fill('#relatedEditAddInput', 'Miles'); await pg.wait_for_timeout(300)
    await pg.screenshot(path=f'{shots}/related-pick-{scheme}-{w}.png')
    await pg.evaluate("document.querySelector('#relatedEditPick .rel-pick-item').click()"); await pg.wait_for_timeout(300)
    await pg.evaluate("document.getElementById('relatedEditSaveBtn').click()"); await pg.wait_for_timeout(700)
    await to_bottom(pg)
    names2 = await pg.evaluate(RELNAMES)
    check('Miles Apart Quartet' in names2[-1], f'{T} added artist lands where the dialog put it, at the end {names2[-2:]}')
    check(removed not in names2 and len(names2) == 7, f'{T} removed artist is gone, count {len(names2)}')
    await pg.screenshot(path=f'{shots}/related-after-{scheme}-{w}.png')
    stored = await pg.evaluate("localStorage.getItem('radioPlayerRelatedArtists')")
    check(stored and 'miles' in stored.lower(), f'{T} saved')
    # persists after reopening the page
    await open_artist(pg, 'Dusty Highway'); await open_artist(pg, 'Ann Rivers'); await to_bottom(pg)
    names3 = await pg.evaluate(RELNAMES)
    check(names3 == names2, f'{T} kept on reopen')
    # reset with confirmation
    await pg.evaluate("document.getElementById('artistRelatedEditBtn').click()"); await pg.wait_for_timeout(400)
    await pg.evaluate("document.getElementById('relatedEditResetBtn').click()"); await pg.wait_for_timeout(500)
    conf = await pg.evaluate("document.getElementById('confirmOverlay') ? document.getElementById('confirmOverlay').classList.contains('open') : null")
    check(conf, f'{T} reset asks first')
    await pg.screenshot(path=f'{shots}/related-reset-{scheme}-{w}.png')
    await pg.evaluate("document.getElementById('confirmOk').click()"); await pg.wait_for_timeout(700)
    names4 = await pg.evaluate(RELNAMES)
    check(len(names4) == 7 and 'Miles Apart Quartet' not in names4[0] and removed in names4, f'{T} reset restores suggestions')
    # long press and drag to reorder (real touch events)
    await open_artist(pg, 'Ann Rivers'); await to_bottom(pg)
    before = await pg.evaluate(RELNAMES)
    cdp = await ctx.new_cdp_session(pg)
    rects = await pg.evaluate("Array.from(document.querySelectorAll('#artistRelated .tile')).map(function(t){var r=t.getBoundingClientRect();return [r.left+r.width/2, r.top+r.height/3, r.width];})")
    x0, y0 = rects[0][0], rects[0][1]; x2 = rects[2][0] + rects[2][2] * 0.3
    await cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': x0, 'y': y0}]})
    await pg.wait_for_timeout(700)
    lifted = await pg.evaluate("!!document.querySelector('#artistRelated .tile.hr-lifted')")
    check(lifted, f'{T} held artist lifts')
    for i in range(1, 11):
        await cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': x0 + (x2 - x0) * i / 10, 'y': y0}]})
        await pg.wait_for_timeout(40)
    await pg.screenshot(path=f'{shots}/related-drag-{scheme}-{w}.png')
    await cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
    await pg.wait_for_timeout(600)
    after = await pg.evaluate(RELNAMES)
    check(after[:3] == [before[1], before[2], before[0]] and sorted(after) == sorted(before), f'{T} dragged first artist to third place {after[:4]}')
    still = await pg.evaluate("__t.ev('activeArtistKey')")
    check(still == 'annrivers' or 'ann' in str(still), f'{T} drag did not open an artist ({still})')
    await open_artist(pg, 'Dusty Highway'); await open_artist(pg, 'Ann Rivers'); await to_bottom(pg)
    check(await pg.evaluate(RELNAMES) == after, f'{T} new order kept on reopen')
    await pg.evaluate("document.getElementById('artistRelatedEditBtn').click()"); await pg.wait_for_timeout(500)
    dlg = await pg.evaluate("Array.from(document.querySelectorAll('#relatedEditRows .rel-edit-name')).map(function(n){return n.textContent;})")
    check(dlg == after, f'{T} Edit lists the dragged order {dlg[:4]}')
    await pg.evaluate("document.getElementById('relatedEditCloseBtn').click()"); await pg.wait_for_timeout(300)
    # a tap still opens the artist after reordering
    await pg.evaluate("document.querySelector('#artistRelated .tile').click()"); await pg.wait_for_timeout(1500)
    check(await pg.evaluate("__t.ev('activeArtistKey')") != still, f'{T} tap still opens an artist')
    await open_artist(pg, 'Ann Rivers'); await to_bottom(pg)
    # Edit-dialog changes keep working on top of the dragged order: remove one, Save, order of the rest holds
    await pg.evaluate("document.getElementById('artistRelatedEditBtn').click()"); await pg.wait_for_timeout(400)
    await pg.evaluate("document.querySelectorAll('#relatedEditRows .genre-edit-x')[1].click()")
    await pg.evaluate("document.getElementById('relatedEditSaveBtn').click()"); await pg.wait_for_timeout(600)
    after2 = await pg.evaluate(RELNAMES)
    check(after2 == [n for n in after if n != after[1]], f'{T} removing keeps the rest in order {after2[:3]}')
    await pg.evaluate("document.getElementById('artistRelatedEditBtn').click()"); await pg.wait_for_timeout(400)
    await pg.evaluate("document.getElementById('relatedEditResetBtn').click()"); await pg.wait_for_timeout(400)
    await pg.evaluate("document.getElementById('confirmOk').click()"); await pg.wait_for_timeout(600)
    check(await pg.evaluate(RELNAMES) == before, f'{T} reset also clears the order')
    # artist with no genre: Add only
    await open_artist(pg, 'Lone Wolf'); await to_bottom(pg)
    lone = await pg.evaluate("(()=>{var b=document.getElementById('artistRelatedEditBtn');return [b&&b.textContent, !!document.getElementById('artistRelated')];})()")
    check(lone[0] == 'Add' and not lone[1], f'{T} no genre: just an Add button {lone}')
    await pg.screenshot(path=f'{shots}/related-none-{scheme}-{w}.png')
    check(not errs, f'{T} no page errors {errs[:2]}')
    await ctx.close()
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox','--autoplay-policy=no-user-gesture-required'])
        await run(b, 'dark', 327, 708, 3.3)
        await run(b, 'light', 327, 708, 3.3)
        await b.close()
    print('FAILED:', fails) if fails else print('ALL PASS')
    raise SystemExit(1 if fails else 0)
asyncio.run(main())
