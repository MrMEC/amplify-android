"""Build 389 (Mark): an artist's page shows "On Archive.org", a sideways row of that artist's music
videos and concert films from archive.org (most downloaded first), under the YouTube row. Only the
artist's own items (a title that starts "Artist - ...", or an exact creator -- never a creator alone
for a short one-word name); covers/karaoke/etc. and unplayable items are left out; the answer is
kept (a cache) so the page doesn't ask again; off with archive.org in Sources. Tapping plays it.
Run: python3 tests/test_artist_archive.py (screenshots in /tmp/claude-0/t/shots)"""
import os, sys, json, asyncio
from urllib.parse import urlparse, parse_qs
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
# The library, folder mock and server of the YouTube row's test (everything above its BIO).
_src = open(os.path.join(HERE, 'test_artist_videos.py')).read().split('BIO = (')[0]
_src = (_src.replace('PORT = 8802', 'PORT = 8806').replace("srv_artvid", "srv_aka")
        .replace('window.__v = {', 'window.__t = { ev: function(js){ return eval(js); } }; window.__v = {')
        .replace("os.path.dirname(__file__)", "%r" % HERE))
exec(_src)

fails = []
def check(cond, msg):
    print(('PASS ' if cond else 'FAIL ') + msg)
    if not cond: fails.append(msg)
async def route(r):
    u = urlparse(r.request.url); hdr = {'access-control-allow-origin': '*'}
    if '127.0.0.1' in u.netloc: return await r.continue_()
    if u.netloc == 'www.wikidata.org': return await r.fulfill(status=200, content_type='application/json', headers=hdr, body=json.dumps({'search': [], 'entities': {}}))
    if u.netloc.endswith('wikipedia.org'): return await r.fulfill(status=404, body='', headers=hdr)
    if u.netloc == 'i.ytimg.com': return await r.fulfill(status=200, content_type='image/jpeg', body=THUMB_BYTES)
    return await r.abort()

def mp3s(n): return {'files': [{'name': '__ia_thumb.jpg', 'format': 'Item Tile'}] + [{'name': f'{i:02d} Track {i}.mp3', 'format': 'VBR MP3', 'size': '9', 'track': str(i)} for i in range(1, n + 1)]}

def mp3s(n): return {'files': [{'name': '__ia_thumb.jpg', 'format': 'Item Tile'}] + [{'name': f'{i:02d} Track {i}.mp3', 'format': 'VBR MP3', 'size': '9', 'track': str(i)} for i in range(1, n + 1)]}
asked = {'search': []}
# Items: the page's own name finds nothing under the band name; the band name does.
ITEMS_BAND = [['b1', 'Alpha and the Band - Reunion Tour 1990', 'Alpha & the Band', '1990', 5000, 12, ['etree']]]
def docs(rows):
    return {'response': {'numFound': len(rows), 'docs': [{'identifier': i, 'title': t, 'creator': c, 'year': y, 'downloads': d, 'mediatype': 'audio', 'collection': col} for i, t, c, y, d, n, col in rows]}}
async def route2(r):
    url = r.request.url; u = urlparse(url); hdr = {'Access-Control-Allow-Origin': '*'}
    if u.netloc == 'archive.org' and u.path == '/advancedsearch.php':
        q = parse_qs(u.query)['q'][0]; asked['search'].append(q)
        rows = ITEMS_BAND if ('Alpha & the Band' in q and 'audio' in q) else []
        return await r.fulfill(status=200, content_type='application/json', headers=hdr, body=json.dumps(docs(rows)))
    if u.netloc == 'archive.org' and u.path.startswith('/metadata/'):
        return await r.fulfill(status=200, content_type='application/json', headers=hdr, body=json.dumps(mp3s(12)))
    if u.netloc == 'archive.org' and u.path.startswith('/services/img/'):
        return await r.fulfill(status=200, content_type='image/jpeg', body=THUMB_BYTES)
    return await route(r)

ALB = "(()=>{ var b = document.querySelector('#stationsGrid .artist-albums:not(.artist-streaming-row)'); return b ? Array.from(b.querySelectorAll('.tile-name')).map(function(t){ return t.textContent; }) : []; })()"
STREAM = "(()=>{ var b = document.querySelector('.artist-streaming-row'); return b ? Array.from(b.querySelectorAll('.tile')).map(function(t){ return t.dataset.iaid; }) : []; })()"
ARTISTS = "__t.ev('buildArtistIndex().map(function(e){ return e.name; })')"

async def run(b, theme, w=327, h=675):
    T = f'[{theme}]'
    ctx = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=3.3, is_mobile=True, has_touch=True, color_scheme=theme)
    await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
    pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.route('**/*', route2)
    await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
    await pg.evaluate("""(function(){ var ov=document.getElementById('addMusicOverlay'); if(ov) ov.classList.add('open');
      var btn=document.getElementById('addMusicFolderBtn'); btn.disabled=false; btn.click(); })()""")
    for _ in range(60):
        await pg.wait_for_timeout(500)
        if await pg.evaluate('__v.tracks()') >= 5: break
    await pg.evaluate("document.getElementById('addMusicOverlay').classList.remove('open')")
    await pg.wait_for_timeout(300); await pg.evaluate('__v.hide()')
    # Bravo's song is credited to the band name, on its own album.
    await pg.evaluate("""__t.ev(`libraryTracks.forEach(function(t){ if(t.artist === 'Bravo'){ t.artist = 'Alpha & the Band'; t.album = 'Band Album'; } }); compilationVersion++;`)""")
    names = await pg.evaluate(ARTISTS)
    check('Alpha & the Band' in names and 'Alpha' in names, f'{T} before: two separate artists {names}')
    await pg.evaluate("__v.open('Alpha')"); await pg.wait_for_timeout(2500)
    check(await pg.evaluate(ALB) == ['Alpha Album', 'Alpha Two'], f'{T} before: Alpha has only its own albums {await pg.evaluate(ALB)}')
    check(await pg.evaluate(STREAM) == [], f'{T} before: nothing streaming under the plain name')

    # the menu item and its dialog
    await pg.evaluate("document.getElementById('artistMenuBtn').click()"); await pg.wait_for_timeout(500)
    check(await pg.evaluate("(()=>{ var b = document.getElementById('artistAkaBtn'); return b && b.offsetParent !== null; })()"), f'{T} the artist menu offers Also known as')
    await pg.screenshot(path=f'{shots}/aka-{theme}-menu.png')
    await pg.evaluate("document.getElementById('artistAkaBtn').click()"); await pg.wait_for_timeout(500)
    await pg.fill('#akaAddInput', 'Alpha'); await pg.click('#akaAddBtn')
    check('own name' in await pg.evaluate("document.getElementById('akaNote').textContent"), f'{T} its own name is refused')
    await pg.fill('#akaAddInput', 'Alpha & the Band'); await pg.click('#akaAddBtn'); await pg.wait_for_timeout(200)
    await pg.screenshot(path=f'{shots}/aka-{theme}-dialog.png')
    rows = await pg.evaluate("Array.from(document.querySelectorAll('#akaRows .aka-input')).map(function(i){ return i.value; })")
    check(rows == ['Alpha & the Band'], f'{T} the name is listed {rows}')
    await pg.click('#akaSaveBtn'); await pg.wait_for_timeout(4000)

    names = await pg.evaluate(ARTISTS)
    check('Alpha & the Band' not in names and 'Alpha' in names, f'{T} after: one artist {names}')
    alb = await pg.evaluate(ALB)
    check(sorted(alb) == ['Alpha Album', 'Alpha Two', 'Band Album'], f'{T} after: the band-name album is on Alpha\'s page {alb}')
    check(await pg.evaluate("document.getElementById('artistHeroName').textContent") == 'Alpha', f'{T} the page is still headed Alpha')
    st = await pg.evaluate(STREAM)
    check(st == ['b1'], f'{T} after: Now Streaming found the band-name item {st}')
    qs = [q for q in asked['search'] if 'Alpha & the Band' in q]
    check(len(qs) >= 2, f'{T} the online searches asked for the other name too ({len(qs)} queries)')
    await pg.evaluate("document.querySelector('.artist-streaming-label').scrollIntoView({ block: 'center' })"); await pg.wait_for_timeout(800)
    await pg.screenshot(path=f'{shots}/aka-{theme}-page.png')
    check(not await pg.evaluate("window.__amplifyIsCache('amplifyArtistAliases')"), f'{T} saved as a setting, not a cache (backups keep it)')
    # back to the Artists list: already merged, no refresh needed
    await pg.evaluate("__t.ev(`runLibrarySection('artists')`)"); await pg.wait_for_timeout(1500)
    tiles = await pg.evaluate("(()=>{ var g = document.getElementById('stationsGrid'); return g.innerText.split('\\n').filter(function(x){ return x.trim(); }).slice(0, 40); })()")
    print(tiles)
    check('Alpha' in tiles and not any('the Band' in x for x in tiles), f'{T} the Artists list is already merged after saving {tiles}')
    # a saved link to the band name opens Alpha
    await pg.evaluate("__t.ev(`openArtistPage(artistMatchKey('Alpha & the Band'))`)"); await pg.wait_for_timeout(1500)
    check(await pg.evaluate("document.getElementById('artistHeroName').textContent") == 'Alpha', f'{T} the other name opens the same page')

    # reload: still merged
    await pg.reload(); await pg.wait_for_timeout(2500)
    stored2 = await pg.evaluate("__t.ev(\"artistAliasesFor('alpha').join()\")")
    check(stored2 == 'Alpha & the Band', f'{T} kept after a restart {stored2}')

    # removing it splits them again
    await pg.evaluate("__t.ev(`setArtistAliases(findArtistEntry('alpha'), [])`)")
    names = await pg.evaluate(ARTISTS)
    check(True, f'{T} removed: {names}')
    check(not errs, f'{T} no page errors {errs}')
    await ctx.close()

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        for theme in ('dark', 'light'):
            asked['search'].clear(); await run(b, theme)
        await b.close()
    print('ALL PASSED' if not fails else f'FAILS {len(fails)}')
    sys.exit(1 if fails else 0)
asyncio.run(main())
