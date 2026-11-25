"""Build 766: Suggested Images keeps working when MusicBrainz is down (Deezer, TheAudioDB, Apple Music
as backups), and the grid is three to a row, larger, and scrolls through every result.
Run: python3 -I tests/test_art_suggest_backup.py (screenshots in /tmp/claude-0/t/shots)"""
import os, sys, json, asyncio, subprocess
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
src = open(os.path.join(HERE, 'test_archive_download.py')).read().split('async def notice(pg):')[0]
src = src.replace('PORT = 8881', 'PORT = 8887').replace("ROOT = '/tmp/claude-0/t/srv-iadl'", "ROOT = '/tmp/claude-0/t/srv-asb'")
src = src.replace("HERE = os.path.dirname(os.path.abspath(__file__))", "HERE = %r" % HERE)
src = src.replace("    cancelDownload:", "    fetchText: function(o){ return fetch(o.url).then(function(r){ if(!r.ok) throw new Error('HTTP ' + r.status); return r.text(); }).then(function(t){ return { text: t }; }); },\n    cancelDownload:", 1)
exec(src)
def png(seed):
    p = f'/tmp/claude-0/t/asb{seed}.png'
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', f'testsrc2=size=300x300', '-vf', f'hue=h={seed*25}', '-frames:v', '1', p], check=True)
    return open(p, 'rb').read()
IMGS = [png(i) for i in range(10)]
CORS = {'Access-Control-Allow-Origin': '*'}
ALBUMS = [{'id': i, 'title': f'Album {i}', 'cover_big': f'https://img.example/a{i}.png', 'cover_xl': f'https://img.example/a{i}.png', 'artist': {'name': 'Kelly Clarkson'}} for i in range(14)]
fails = []
def check(ok, msg):
    print(('PASS ' if ok else 'FAIL ') + msg)
    if not ok: fails.append(msg)
async def run(B, theme, mb_ok):
    T = f'[{theme}{" mb-ok" if mb_ok else " mb-down"}]'
    c, pg, errs = await page(B, theme, [{'treeUri': 'content://tree/Music', 'name': 'Music'}])
    async def mb(r):
        if not mb_ok: await r.fulfill(status=503, headers=CORS, body='busy'); return
        await r.fulfill(status=200, content_type='application/json', headers=CORS, body=json.dumps({'artists': []}))
    await c.route('https://musicbrainz.org/**', mb)
    async def dz(r):
        u = r.request.url
        body = {'data': [{'id': 7, 'name': 'Kelly Clarkson', 'picture_big': 'https://img.example/p.png', 'picture_xl': 'https://img.example/p.png'}]} if 'search/artist' in u else {'data': ALBUMS}
        await r.fulfill(status=200, content_type='application/json', headers=CORS, body=json.dumps(body))
    await c.route('https://api.deezer.com/**', dz)
    async def adb(r):
        await r.fulfill(status=200, content_type='application/json', headers=CORS, body=json.dumps({'artists': [{'strArtist': 'Kelly Clarkson', 'strArtistThumb': 'https://img.example/t.png', 'strArtistFanart': 'https://img.example/f.png'}]}))
    await c.route('https://www.theaudiodb.com/**', adb)
    async def img(r):
        name = r.request.url.split('/')[-1].replace('/medium', '')
        n = sum(map(ord, r.request.url)) % len(IMGS)
        await r.fulfill(status=200, content_type='image/png', headers=CORS, body=IMGS[n])
    await c.route('https://img.example/**', img)
    await pg.evaluate("__t.ev('openArtUrlDialogFor({ key: \"artist:kelly\", name: \"Kelly Clarkson\", title: \"Artist Image\", suggest: { kind: \"artist\", name: \"Kelly Clarkson\" }, refresh: function(){} })')")
    await pg.wait_for_timeout(400)
    await pg.evaluate("document.getElementById('artSuggestBtn').click()"); await pg.wait_for_timeout(9000 if not mb_ok else 4000)
    st = await pg.evaluate("""(function(){ var g = document.getElementById('artSuggestGrid'); var tiles = Array.prototype.filter.call(g.querySelectorAll('.art-suggest-tile'), function(t){ return !t.hidden; });
      var a = tiles[0] && tiles[0].getBoundingClientRect(), b = tiles[1] && tiles[1].getBoundingClientRect(), d = tiles[3] && tiles[3].getBoundingClientRect();
      return { n: tiles.length, w: a && Math.round(a.width), row2: d && Math.round(d.top - a.top) > 10 && Math.round(d.left) === Math.round(a.left), scroll: g.scrollHeight > g.clientHeight + 5, note: document.getElementById('artSuggestNote').textContent, first: tiles[0] && tiles[0].title, src: document.getElementById('artSuggestSrc').textContent }; })()""")
    print(T, st)
    check(st['n'] >= 15, f'{T} every result shows (Deezer photo + albums + TheAudioDB) {st["n"]}')
    check(st['note'] == '', f'{T} no "Couldn’t reach" message {st["note"]!r}')
    check(st['row2'] and st['w'] >= 90, f'{T} three to a row, larger tiles {st["w"]}px')
    check(st['scroll'], f'{T} the grid scrolls to show the rest')
    check('Photo of' in (st['first'] or ''), f'{T} artist photos lead {st["first"]}')
    await pg.screenshot(path=f'{SHOTS}/asb-{theme}-{"ok" if mb_ok else "down"}.png')
    await pg.evaluate("var g = document.getElementById('artSuggestGrid'); g.scrollTop = g.scrollHeight"); await pg.wait_for_timeout(300)
    await pg.screenshot(path=f'{SHOTS}/asb-{theme}-{"ok" if mb_ok else "down"}-end.png')
    check(not errs, f'{T} no page errors {errs}')
    await c.close()
async def main():
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        B = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        await run(B, 'light', False)
        await run(B, 'dark', True)
        await B.close()
    print('ALL PASSED' if not fails else f'FAILS {len(fails)}')
asyncio.run(main())
