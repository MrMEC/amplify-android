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
_src = (_src.replace('PORT = 8802', 'PORT = 8809').replace("srv_artvid", "srv_spacing")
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
# [id, title, creator, year, downloads, tracks, collections]
ALPHA = [
    ['s1', 'Alpha Live from the Royal Albert Hall (2024) FLAC', 'Alpha', '2024', 90000, 20, ['opensource_audio']],
    ['s2', 'Alpha - Live from the Royal Albert Hall (2024) [MP3 320k]', '', '2024', 80000, 12, ['opensource_audio']],   # same release: one tile
    ['s3', 'Alpha Levitating', '', '2020', 70000, 1, ['opensource_audio']],                                           # a single: out
    ['s4', 'Alpha New Rules (Cover By J. Fla)', 'jfla', '2018', 60000, 8, ['opensource_audio']],                      # a cover: out
    ['s5', 'Alpha - Future Nostalgia (The Complete Deluxe Edition With Extra Long Bonus Material) [FLAC 24bit]', 'Alpha', '2020', 50000, 17, ['audio_music']],
    ['s6', 'Alpha Story Time chapters 1-12', 'Alpha', '2019', 40000, 12, ['librivoxaudio']],                           # audiobook: out
    ['s7', 'Alphabet Songs for Kids', 'Alpha', '2015', 30000, 10, ['opensource_audio']],                              # not theirs (one word creator... title not theirs)
    ['s8', 'Alpha Radio Interview', '', '2021', 20000, 9, ['opensource_audio']],                                       # interview: out
    ['s9', 'Alpha Live at Wembley 1999', '', '1999', 10000, 14, ['etree']],
    ['s10', 'Alpha - Future Nostalgia [Multitracks]', 'Alpha', '1989', 5000, 36, ['opensource_audio']],           # build 746: cover looked up (Deezer)
    ['s11', 'Alpha - Home Movies', 'Alpha', '2001', 4000, 10, ['opensource_audio']],                              # has its own uploaded cover
    ['s12', 'Alpha - Obscure Demos Vault', 'Alpha', '2003', 3000, 9, ['opensource_audio']],                       # nothing found anywhere: placeholder
]
WORDS = ['Amber','Birch','Cedar','Dune','Ember','Fjord','Glacier','Harbor','Isle','Jade','Kestrel','Lagoon','Meadow','Nebula']
CHARLIE = [[f'c{i}', f'Charlie - {w} Album', 'Charlie', str(1990 + i), 90000 - i, 8, ['opensource_audio']] for i, w in enumerate(WORDS)]
asked = {'search': [], 'meta': [], 'wave': 0, 'deezer': [], 'upload': 0}
import struct, zlib
def png(rgb, w=64, h=64):
    raw = b''.join(b'\x00' + bytes(rgb) * w for _ in range(h))
    def ch(t, d): c = struct.pack('>I', len(d)) + t + d; return c + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + ch(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + ch(b'IDAT', zlib.compress(raw)) + ch(b'IEND', b'')
RED, BLUE = png((200, 40, 40)), png((40, 80, 220))
def docs(rows):
    return {'response': {'numFound': len(rows), 'docs': [{'identifier': i, 'title': t, 'creator': c, 'year': y, 'downloads': d, 'mediatype': 'audio', 'collection': col} for i, t, c, y, d, n, col in rows]}}
async def route2(r):
    url = r.request.url; u = urlparse(url)
    hdr = {'Access-Control-Allow-Origin': '*'}
    if u.netloc == 'archive.org' and u.path == '/advancedsearch.php':
        q = parse_qs(u.query)['q'][0]; asked['search'].append(q)
        rows = ALPHA if 'Alpha' in q and 'audio' in q else (CHARLIE if 'Charlie' in q and 'audio' in q else [])
        return await r.fulfill(status=200, content_type='application/json', headers=hdr, body=json.dumps(docs(rows) if rows else {'response': {'numFound': 0, 'docs': []}}))
    if u.netloc == 'archive.org' and u.path.startswith('/metadata/'):
        i = u.path.rstrip('/').split('/')[-1]; asked['meta'].append(i)
        if i == 'c13': await asyncio.sleep(4)   # the last of Charlie's albums answers slowly
        n = {x[0]: x[5] for x in ALPHA + CHARLIE}.get(i, 0)
        m = mp3s(n)
        if i == 's10': m['files'] += [{'name': 'Wah on B_03.png', 'format': 'PNG', 'size': '19692', 'source': 'derivative'}, {'name': 'Wah on B_03_spectrogram.png', 'format': 'Spectrogram', 'size': '275309', 'source': 'derivative'}]
        if i == 's11': m['files'].append({'name': 'Home Movies Cover.jpg', 'format': 'JPEG', 'size': '90000', 'source': 'original'})
        return await r.fulfill(status=200, content_type='application/json', headers=hdr, body=json.dumps(m))
    if u.netloc == 'archive.org' and u.path.startswith('/download/s11/Home'):
        asked['upload'] += 1
        return await r.fulfill(status=200, content_type='image/png', headers=hdr, body=BLUE)
    if u.netloc == 'api.deezer.com':
        asked['deezer'].append(url)
        q = parse_qs(u.query).get('q', [''])[0]
        data = [{'title': 'Future Nostalgia', 'artist': {'name': 'Alpha'}, 'cover_xl': 'https://cdn.deezer.test/fn.png'}] if 'Future Nostalgia' in q else []
        return await r.fulfill(status=200, content_type='application/json', headers=hdr, body=json.dumps({'data': data}))
    if u.netloc == 'cdn.deezer.test':
        return await r.fulfill(status=200, content_type='image/png', headers=hdr, body=RED)
    if u.netloc == 'archive.org' and u.path.startswith('/services/img/'):
        asked['wave'] += 1
        return await r.fulfill(status=200, content_type='image/jpeg', body=THUMB_BYTES)
    return await route(r)

ROW = """(()=>{ var g = document.getElementById('stationsGrid'); var kids = Array.from(g.children).map(function(e){ return e.className.split(' ').filter(function(c){ return /artist-|grid-section|cl-row/.test(c); }).join('.') + ':' + (e.firstChild && e.firstChild.textContent || '').slice(0, 14); });
  var lab = g.querySelector('.artist-streaming-label'), row = g.querySelector('.artist-streaming-row');
  var all = Array.from(g.children);
  var gen = g.querySelector('.artist-genres-head'), al = g.querySelector('.artist-albums');
  return { label: lab ? lab.firstChild.textContent : null, kids: kids,
    ids: row ? Array.from(row.querySelectorAll('.tile')).map(function(t){ return t.dataset.iaid; }) : null,
    names: row ? Array.from(row.querySelectorAll('.tile-name')).map(function(t){ return t.textContent; }) : null,
    subs: row ? Array.from(row.querySelectorAll('.tile-sub')).map(function(t){ return t.textContent; }) : null,
    after: all.indexOf(lab) > all.indexOf(al), before: gen ? all.indexOf(row) < all.indexOf(gen) && all.indexOf(row) === all.indexOf(lab) + 1 : null,
    sw: row ? row.scrollWidth : 0, cw: row ? row.clientWidth : 0 }; })()"""


# Build 757 (Mark): the space between a heading and what is under it, on an artist page and on Home.
# Measured from the bottom of the heading's text to the top of the first picture/chip/circle under it.
GAP = r"""(()=>{
  function textBottom(h){ var tn = null, w = document.createTreeWalker(h, NodeFilter.SHOW_TEXT); while(w.nextNode()){ if(w.currentNode.textContent.trim()){ tn = w.currentNode; break; } } var r = document.createRange(); r.selectNodeContents(tn); return r.getBoundingClientRect().bottom; }
  var VIS = '.tile-art, .yt-thumb, .song-row-art, .artist-genre-chip, .fh-card, .home-row .tile-art, img';
  function contentTop(el){ var best = null; [el].concat(Array.from(el.querySelectorAll(VIS))).forEach(function(n){ if(n !== el && !n.matches(VIS)) return; if(n === el && !el.matches(VIS)) return; var r = n.getBoundingClientRect(); if(r.height < 4 || r.width < 4) return; if(best === null || r.top < best) best = r.top; }); return best; }
  var heads = Array.from(document.querySelectorAll('#stationsGrid > .grid-section-label, .home-section-head'));
  return heads.filter(function(h){ return h.offsetParent; }).map(function(h){
    var next = h.nextElementSibling, ct = null;
    while(next && ct === null){ if(next.offsetParent) ct = contentTop(next); if(ct === null) next = next.nextElementSibling; }
    var name = ''; var w = document.createTreeWalker(h, NodeFilter.SHOW_TEXT); while(w.nextNode()){ if(w.currentNode.textContent.trim()){ name = w.currentNode.textContent.trim(); break; } }
    return { h: name, gap: ct === null ? null : Math.round(ct - textBottom(h)) };
  });
})()"""
async def page(b, theme, w=327, h=675):
    ctx = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=3.3, is_mobile=True, has_touch=True, color_scheme=theme)
    await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
    await ctx.add_init_script("""try{ localStorage.setItem('radioPlayerStationPlaylists', JSON.stringify([{ id: 'pl1', label: 'Alpha', stations: [
      { type: 'station', name: 'Alpha FM', url: 'http://example.test/a.mp3', favicon: '' }, { type: 'station', name: 'Bravo Hits', url: 'http://example.test/b.mp3', favicon: '' } ] }]));
      localStorage.setItem('radioPlayerRelatedArtists', JSON.stringify({ alpha: { add: ['bravo', 'charlie'] } })); }catch(e){}""")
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
    return ctx, pg, errs
async def fill_artist(pg):
    await pg.evaluate("__v.open('Alpha')"); await pg.wait_for_timeout(5000)
    # A station of theirs outside the playlist (the Station section) and genres for the chips.
    await pg.evaluate("""__t.ev(`var e = findArtistEntry('alpha'); e.stations = (e.stations || []).concat([{ type: 'station', name: 'Alpha Radio Live', url: 'http://example.test/ar.mp3', favicon: '' }]);
      stationPlaylists.length = 0; artistGenreManual.alpha = ['Pop', 'Country']; renderArtistPage('alpha');`)""")
    await pg.wait_for_timeout(3000)
    # Their stations (a station that is theirs outside the playlist shows the Station section too),
    # On YouTube and On Archive.org rows painted with sample records.
    await pg.evaluate("""__t.ev(`var e = findArtistEntry('alpha');
      paintArtistYouTube(e, { videos: [{ id: 'v1', title: 'Video One', year: '2026' }, { id: 'v2', title: 'Video Two', year: '2025' }] });
      paintArtistArchive(e, { items: [{ id: 'a1', title: 'Alpha - Live 1990', year: '1990', video: true }, { id: 'a2', title: 'Alpha - Gold', year: '1999', video: true }] });`)""")
    await pg.wait_for_timeout(1500)
fails = []
def check(c, m):
    print(('PASS ' if c else 'FAIL ') + m)
    if not c: fails.append(m)
async def variant(b, theme, w, h, label, featuring=False, yt_first=False):
    ctx, pg, errs = await page(b, theme, w, h)
    await pg.evaluate("document.querySelector('.mobile-nav-btn[data-nav=home]').click()"); await pg.wait_for_timeout(2500)
    home = [x['gap'] for x in await pg.evaluate(GAP) if x['gap'] is not None and x['gap'] < 60]
    await fill_artist(pg)
    if featuring:
        await pg.evaluate("""__t.ev(`stationPlaylists.push({ id: 'pl1', label: 'Alpha', stations: [{ type: 'station', name: 'Alpha FM', url: 'http://example.test/a.mp3', favicon: '' }] }); renderArtistPage('alpha');
          var e = findArtistEntry('alpha'); paintArtistYouTube(e, { videos: [{ id: 'v1', title: 'Video One', year: '2026' }] }); paintArtistArchive(e, { items: [{ id: 'a1', title: 'Alpha - Live 1990', year: '1990', video: true }] });`)""")
        await pg.wait_for_timeout(2500)
    if yt_first:
        await pg.evaluate("__t.ev(`var g = document.getElementById('stationsGrid'); var l = g.querySelector('.artist-yt-label'), r = g.querySelector('.artist-yt-row'); g.insertBefore(r, g.firstChild); g.insertBefore(l, r);`)")
        await pg.wait_for_timeout(500)
    art = await pg.evaluate(GAP)
    print(label, 'HOME', home, 'ARTIST', art)
    ref = sum(home) / len(home)
    bad = [x for x in art if x['gap'] is None or abs(x['gap'] - 14) > 2]
    check(not bad, f'[{label}] every artist heading 14px from its content (Home {home}) {art}')
    hs = await pg.evaluate("document.querySelectorAll('#stationsGrid > .grid-section-label').length")
    for i in range(hs):
        await pg.evaluate(f"document.querySelectorAll('#stationsGrid > .grid-section-label')[{i}].scrollIntoView({{ block: 'start' }}); window.scrollBy(0, -90)"); await pg.wait_for_timeout(400)
        await pg.screenshot(path=f'{shots}/spacing-{label}-{i}.png')
    check(not errs, f'[{label}] no page errors {errs}')
    await ctx.close()
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        await variant(b, 'dark', 327, 675, 'phone-dark')
        await variant(b, 'light', 327, 675, 'phone-light-featuring', featuring=True)
        await variant(b, 'dark', 327, 675, 'phone-yt-first', yt_first=True)
        await variant(b, 'dark', 1400, 900, 'desktop')
        await b.close()
    print('ALL PASSED' if not fails else f'FAILS {len(fails)}')
    sys.exit(1 if fails else 0)
async def _old_main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        for theme in ('dark',):
            ctx, pg, errs = await page(b, theme)
            await pg.evaluate("document.querySelector('.mobile-nav-btn[data-nav=home]').click()"); await pg.wait_for_timeout(2500)
            print('HOME', await pg.evaluate(GAP))
            await fill_artist(pg)
            print('ARTIST', await pg.evaluate(GAP))
            hs = await pg.evaluate("Array.from(document.querySelectorAll('#stationsGrid > .grid-section-label')).map(function(h){ return h.className; })")
            print(hs)
            for i in range(len(hs)):
                await pg.evaluate(f"document.querySelectorAll('#stationsGrid > .grid-section-label')[{i}].scrollIntoView({{ block: 'start' }}); window.scrollBy(0, -70)"); await pg.wait_for_timeout(500)
                await pg.screenshot(path=f'{shots}/spacing-{theme}-{i}.png')
            print('errs', errs)
            await ctx.close()
        await b.close()
asyncio.run(main())
