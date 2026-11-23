"""Build 753 (Mark): on an artist's page, the "Featuring <Artist>" heading (a playlist named after the
artist) opens that playlist. Run: python3 -I tests/test_artist_featuring.py"""
import os, sys, json, asyncio
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
_src = open(os.path.join(HERE, 'test_artist_videos.py')).read().split('BIO = (')[0]
_src = (_src.replace('PORT = 8802', 'PORT = 8807').replace("srv_artvid", "srv_feat")
        .replace("os.path.dirname(__file__)", "%r" % HERE))
exec(_src)
from urllib.parse import urlparse
fails = []
def check(cond, msg):
    print(('PASS ' if cond else 'FAIL ') + msg)
    if not cond: fails.append(msg)
async def route(r):
    u = urlparse(r.request.url)
    if '127.0.0.1' in u.netloc: return await r.continue_()
    return await r.abort()

async def run(b, theme):
    T = f'[{theme}]'
    ctx = await b.new_context(viewport={'width': 327, 'height': 675}, device_scale_factor=3.3, is_mobile=True, has_touch=True, color_scheme=theme)
    await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
    await ctx.add_init_script("""try{ localStorage.setItem('radioPlayerStationPlaylists', JSON.stringify([{ id: 'pl1', label: 'Alpha', stations: [
      { type: 'station', name: 'Alpha FM', url: 'http://example.test/a.mp3', favicon: '' },
      { type: 'station', name: 'Bravo Hits', url: 'http://example.test/b.mp3', favicon: '' } ] }])); }catch(e){}""")
    pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.route('**/*', route)
    await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
    await pg.evaluate("""(function(){ var ov=document.getElementById('addMusicOverlay'); if(ov) ov.classList.add('open');
      var btn=document.getElementById('addMusicFolderBtn'); btn.disabled=false; btn.click(); })()""")
    for _ in range(60):
        await pg.wait_for_timeout(500)
        if await pg.evaluate('__v.tracks()') >= 5: break
    await pg.evaluate("document.getElementById('addMusicOverlay').classList.remove('open')")
    await pg.wait_for_timeout(300); await pg.evaluate('__v.hide()')
    # build 756: two songs in the playlist too
    await pg.evaluate("""__t.ev(`var pl = findStationPlaylistById('pl1'); libraryTracks.filter(function(t){ return t.artist !== 'Alpha'; }).slice(0, 2).forEach(function(t){ pl.stations.push(t); });`)""")
    await pg.evaluate("__v.open('Alpha')"); await pg.wait_for_timeout(2000)
    lay = await pg.evaluate("""(()=>{ var l = document.querySelector('.artist-featuring-label'); var out = []; var el = l.nextElementSibling;
      while(el && !el.classList.contains('grid-section-label')){ var r = el.getBoundingClientRect(); out.push({ cls: el.className, top: Math.round(r.top), w: Math.round(r.width), img: !!el.querySelector('.tile-art img, .tile-art canvas, .tile-art .ph-art, .tile-art') }); el = el.nextElementSibling; }
      return out; })()""")
    print(lay)
    print('GRID', await pg.evaluate("(()=>{ var g = document.getElementById('stationsGrid'); return [getComputedStyle(g).gridTemplateColumns, g.className, window.innerWidth]; })()"))
    print('PL', await pg.evaluate("__t.ev(`JSON.stringify(findStationPlaylistById('pl1').stations.map(function(x){ return [x.name, x.url || x.id]; }))`)"))
    tops = [x['top'] for x in lay]
    check(len(lay) == 4 and all('song-row' not in x['cls'] for x in lay), f'{T} songs are tiles, not rows {[x["cls"] for x in lay]}')
    cols = await pg.evaluate("getComputedStyle(document.getElementById('stationsGrid')).gridTemplateColumns.split(' ').length")
    rows = [tops.count(t) for t in sorted(set(tops))]
    check(len(set(x['w'] for x in lay)) == 1 and rows[0] == cols and len(rows) == -(-4 // cols), f'{T} songs fill the grid with the stations, {cols} to a row, same size {rows} {lay}')
    await pg.evaluate("document.querySelector('.artist-featuring-label').scrollIntoView({ block: 'start' })"); await pg.wait_for_timeout(600)
    await pg.screenshot(path=f'{shots}/featuring-{theme}-songs.png')
    await pg.evaluate("document.documentElement.style.setProperty('--album-cols', '3')"); await pg.wait_for_timeout(400)
    lay3 = await pg.evaluate("Array.from(document.querySelectorAll('.artist-featuring-label ~ .tile')).slice(0, 4).map(function(t){ return Math.round(t.getBoundingClientRect().top); })")
    check(lay3[0] == lay3[1] == lay3[2] and lay3[3] > lay3[0], f'{T} at three across: songs line up with the stations {lay3}')
    await pg.evaluate("document.querySelector('.artist-featuring-label').scrollIntoView({ block: 'start' })"); await pg.wait_for_timeout(400)
    await pg.screenshot(path=f'{shots}/featuring-{theme}-songs3.png')
    await pg.evaluate("document.documentElement.style.removeProperty('--album-cols')")
    await pg.evaluate("document.querySelectorAll('.song-cover-tile')[1].click()"); await pg.wait_for_timeout(800)
    pq = await pg.evaluate("__t.ev(`JSON.stringify({ cur: currentStation && currentStation.name, q: (typeof playQueue !== 'undefined' && playQueue) ? playQueue.length : -1 })`)")
    print(pq)
    check('"q":2' in pq, f'{T} tapping a song plays it with the playlist\'s songs queued {pq}')
    await pg.evaluate("__v.open('Alpha')"); await pg.wait_for_timeout(1500)
    h = await pg.evaluate("(()=>{ var l = document.querySelector('.artist-featuring-label'); return l ? { text: l.firstChild.textContent, role: l.getAttribute('role'), chev: !!l.querySelector('.mv-chev'), plid: l.dataset.plid } : null; })()")
    check(h and h['text'] == 'Featuring Alpha' and h['role'] == 'link' and h['chev'] and h['plid'] == 'pl1', f'{T} heading is a link with a chevron {h}')
    await pg.evaluate("document.querySelector('.artist-featuring-label').scrollIntoView({ block: 'center' })"); await pg.wait_for_timeout(400)
    await pg.screenshot(path=f'{shots}/featuring-{theme}.png')
    await pg.evaluate("document.querySelector('.artist-featuring-label').click()"); await pg.wait_for_timeout(1500)
    st = await pg.evaluate("({ pl: (function(){ try{ return window.__t ? null : null; }catch(e){ return null; } })(), title: document.getElementById('pageTitle').textContent, artist: document.body.classList.contains('artist-open') })")
    plid = await pg.evaluate("__t.ev('activeStationPlaylistId')") if await pg.evaluate("!!window.__t") else None
    print(st, plid)
    check(plid == 'pl1' and not st['artist'], f'{T} tapping it opens the playlist {plid} {st}')
    await pg.screenshot(path=f'{shots}/featuring-{theme}-playlist.png')
    await pg.evaluate("document.getElementById('detailBackBtn') && document.getElementById('detailBackBtn').click()"); await pg.wait_for_timeout(1200)
    check(await pg.evaluate("document.body.classList.contains('artist-open')"), f'{T} back returns to the artist page')
    check(not errs, f'{T} no page errors {errs}')
    await ctx.close()

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        for theme in ('dark', 'light'): await run(b, theme)
        await b.close()
    print('ALL PASSED' if not fails else f'FAILS {len(fails)}')
    sys.exit(1 if fails else 0)
asyncio.run(main())
