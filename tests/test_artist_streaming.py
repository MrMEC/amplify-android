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
_src = (_src.replace('PORT = 8802', 'PORT = 8804').replace("srv_artvid", "srv_artstream")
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

async def run(b, theme, w=327, h=675, tag=''):
    T = f'[{theme}{tag}]'
    ctx = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=3.3, is_mobile=(w < 900), has_touch=(w < 900), color_scheme=theme)
    await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
    await ctx.add_init_script("""(function(){ var C = window.Capacitor, orig = C.Plugins.AmplifyPlayer;
      C.Plugins.AmplifyPlayer = new Proxy(orig, { get: function(t, k){ if(k === 'fetchText') return function(o){
        if(/^https:\\/\\/(api\\.deezer\\.com)/.test(o.url)) return fetch(o.url).then(function(r){ return r.text(); }).then(function(x){ return { text: x, url: o.url }; });
        return orig.fetchText(o); }; return orig[k]; } }); })();""")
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

    await pg.evaluate("__v.open('Alpha')"); await pg.wait_for_timeout(4000)
    r = await pg.evaluate(ROW)
    print(r['kids'])
    check(r['label'] == 'Now Streaming', f'{T} heading "Now Streaming" {r["label"]}')
    check(r['ids'] == ['s1', 's5', 's9', 's10', 's11', 's12'], f'{T} album-like items only: single, cover, audiobook, interview, not-theirs out; FLAC/MP3 duplicates once {r["ids"]}')
    check(r['names'][0] == 'Live from the Royal Albert Hall (2024)', f'{T} title tidied (artist and FLAC dropped) {r["names"]}')
    check(r['subs'][0] == '20 songs · 2024', f'{T} songs and year {r["subs"]}')
    check(r['after'] and r['before'], f'{T} below Albums, directly above Genres {r["after"]} {r["before"]}')
    await pg.evaluate("document.querySelector('.artist-streaming-label').scrollIntoView({ block: 'center' })"); await pg.wait_for_timeout(800)
    for i in range(6):
        await pg.evaluate(f"document.querySelectorAll('.artist-streaming-row .tile')[{i}].scrollIntoView({{ block: 'center' }})"); await pg.wait_for_timeout(500)
    imgs = await pg.evaluate("""(()=>{ var o = {}; document.querySelectorAll('.artist-streaming-row .tile').forEach(function(t){ var i = t.querySelector('img'); o[t.dataset.iaid] = i ? i.getAttribute('src') : null; }); return o; })()""")
    print(imgs)
    lay = await pg.evaluate("""(()=>{ var ts = Array.from(document.querySelectorAll('.artist-streaming-row .tile')); var tops = ts.map(function(t){ return Math.round(t.getBoundingClientRect().top); }); var r = document.querySelector('.artist-streaming-row').getBoundingClientRect();
      return { cols: tops.filter(function(x){ return x === tops[0]; }).length, rows: new Set(tops).size, n: ts.length, grid: getComputedStyle(document.querySelector('.artist-streaming-row')).display, over: document.querySelector('.artist-streaming-row').scrollWidth > r.width + 1, w: Math.round(ts[0].getBoundingClientRect().width) }; })()""")
    print(lay)
    if w < 900: check(lay['grid'] == 'grid' and lay['cols'] == 3 and lay['rows'] == 2 and not lay['over'], f'{T} three albums per row, laid out like Albums {lay}')
    else: check(lay['grid'] == 'grid' and not lay['over'], f'{T} desktop: the Albums grid {lay}')
    await pg.wait_for_timeout(1500)
    check(asked['wave'] == 0, f'{T} archive.org waveform picture never requested {asked["wave"]}')
    check(imgs.get('s10') == 'https://cdn.deezer.test/fn.png', f'{T} multitracks album gets the looked-up release cover {imgs.get("s10")}')
    check((imgs.get('s11') or '').startswith('https://archive.org/download/s11/Home'), f'{T} item with its own cover uses it {imgs.get("s11")}')
    check(imgs.get('s12') is None and imgs.get('s1') is None and imgs.get('s9') is None, f'{T} live/unknown albums show the placeholder, no picture {imgs}')
    await pg.screenshot(path=f'{shots}/artstream-{theme}{tag}-row.png')
    await pg.evaluate("window.scrollTo(0, document.body.scrollHeight)"); await pg.wait_for_timeout(500)
    await pg.screenshot(path=f'{shots}/artstream-{theme}{tag}-bottom.png')

    # a long list: three rows, then Show all (build 750: up to 30)
    deez0 = len(asked['deezer'])
    await pg.evaluate("__v.open('Charlie')"); await pg.wait_for_timeout(2500)
    early = await pg.evaluate("document.querySelectorAll('.artist-streaming-row .tile').length")
    check(early >= 9 and early < 14, f'{T} albums show as they are confirmed, before the slow one answers ({early} of 14)')
    await pg.wait_for_timeout(4500)
    dq = [u for u in asked['deezer'][deez0:]]
    check(not any(w in ' '.join(dq) for w in ('Jade', 'Kestrel', 'Lagoon', 'Meadow', 'Nebula')), f'{T} covers under Show all are not looked up until it is opened ({len(dq)} lookups)')
    vis_js = """(()=>{ var b = document.querySelector('.artist-streaming-row'), mo = document.querySelector('.artist-streaming-more button'); if(!b) return null; var r = b.getBoundingClientRect(); var ts = Array.from(b.querySelectorAll('.tile'));
      return { n: ts.length, shown: ts.filter(function(t){ return t.getBoundingClientRect().bottom <= r.bottom + 1; }).length, btn: mo ? mo.textContent : null, mh: b.style.maxHeight }; })()"""
    vis = await pg.evaluate(vis_js)
    print(vis)
    check(vis and vis['n'] == 14 and vis['btn'] == 'Show all', f'{T} 14 albums, collapsed behind Show all {vis}')
    check(vis and vis['shown'] == (9 if w < 900 else vis['shown']), f'{T} three rows of three shown when collapsed {vis}')
    await pg.evaluate("document.querySelector('.artist-streaming-label').scrollIntoView({ block: 'start' })"); await pg.wait_for_timeout(500)
    await pg.screenshot(path=f'{shots}/artstream-{theme}{tag}-collapsed.png')
    await pg.evaluate("document.querySelector('.artist-streaming-more button').click()"); await pg.wait_for_timeout(900)
    vis2 = await pg.evaluate("(()=>{ var b = document.querySelector('.artist-streaming-row'), r = b.getBoundingClientRect(); var ts = Array.from(b.querySelectorAll('.tile')); return { shown: ts.filter(function(t){ return t.getBoundingClientRect().bottom <= r.bottom + 1; }).length, btn: document.querySelector('.artist-streaming-more button').textContent }; })()")
    check(vis2['shown'] == 14 and vis2['btn'] == 'Show less', f'{T} Show all reveals every album {vis2}')
    await pg.evaluate("document.querySelectorAll('.artist-streaming-row .tile')[12].scrollIntoView({ block: 'center' })"); await pg.wait_for_timeout(1500)
    check(any('Meadow' in u for u in asked['deezer'][deez0:]), f'{T} opening Show all looks their covers up')
    await pg.screenshot(path=f'{shots}/artstream-{theme}{tag}-expanded.png')
    await pg.evaluate("__v.open('Alpha')"); await pg.wait_for_timeout(2500)

    # Android Auto: the same albums go to the car's artist listing (build 751)
    await pg.evaluate("__v.open('Alpha')"); await pg.wait_for_timeout(1500)
    car = await pg.evaluate("__t.ev(`(function(){ var l = JSON.parse(JSON.stringify(window.__amplifyBuildCarLibrary())); var a = l.artists.filter(function(x){ return x.name === 'Alpha'; })[0]; return a && a.streaming; })()`)")
    print('CAR', car)
    check(car and [x['id'] for x in car] == ['s1', 's5', 's9', 's10', 's11', 's12'], f'{T} the car library lists the Now Streaming albums for the artist {car and [x["id"] for x in car]}')
    check(car and car[0]['title'] == 'Live from the Royal Albert Hall (2024)' and car[0]['sub'] == '20 songs \u00b7 2024', f'{T} car titles and counts match the page')
    cart = {x['id']: x['art'] for x in car or []}
    check(cart.get('s10') == 'https://cdn.deezer.test/fn.png' and cart.get('s11', '').startswith('https://archive.org/download/s11/') and cart.get('s1') == '' and cart.get('s12') == '', f'{T} car covers: real art or none, never the waveform {cart}')
    check(not any('services/img' in v for v in cart.values()), f'{T} no waveform url sent to the car')
    car2 = await pg.evaluate("__t.ev(`(function(){ var l = window.__amplifyBuildCarLibrary(); l = JSON.parse(JSON.stringify(l)); var a = l.artists.filter(function(x){ return x.name === 'Delta'; })[0]; return a ? ('streaming' in a ? 'sent' : 'omitted') : 'none'; })()`)")
    check(car2 == 'omitted', f'{T} an artist not yet looked up is left to the car to look up {car2}')
    took = await pg.evaluate("""__t.ev(`nsMergeFromCar({ delta: { ts: Date.now(), an: '', items: [{ id: 'd1', title: 'Delta - Car Found Album', creator: 'Delta', year: '2001', n: 11, cover: '', found: 'https://cdn.deezer.test/fn.png' }] } })`)""")
    dm = await pg.evaluate("__t.ev(`JSON.stringify([nsMap().delta && nsMap().delta.items.map(function(x){ return x.id; }), nsArtMap().d1 && nsArtMap().d1.u])`)")
    check(took == 1 and dm == '[["d1"],"https://cdn.deezer.test/fn.png"]', f'{T} what the car found is kept for the artist page {took} {dm}')
    # kept: reopening is instant and doesn't ask again
    n1 = len(asked['search'])
    await pg.evaluate("__v.open('Bravo')"); await pg.wait_for_timeout(1500)
    rb = await pg.evaluate(ROW)
    check(rb['label'] is None, f'{T} Bravo: nothing found, no heading')
    await pg.evaluate("__v.open('Alpha')"); await pg.wait_for_timeout(800)
    r2 = await pg.evaluate(ROW)
    check(r2['ids'] == ['s1', 's5', 's9', 's10', 's11', 's12'] and r2['before'], f'{T} Alpha again shown at once from the cache, still above Genres')
    check(await pg.evaluate("window.__amplifyIsCache('amplifyFallback:amplifyArtistStreaming')"), f'{T} a cache, so backups skip it')

    # tap opens an album page with every song listed
    asked['meta'].clear()
    await pg.evaluate("document.querySelector('.artist-streaming-row .tile').click()"); await pg.wait_for_timeout(1800)
    ap = await pg.evaluate("""(()=>({ album: document.body.classList.contains('album-open'), name: document.getElementById('albumHeroName').textContent,
      artist: document.getElementById('albumHeroArtist').textContent, meta: document.getElementById('albumHeroMeta').textContent,
      rows: document.querySelectorAll('#stationsGrid .song-row').length, first: (document.querySelector('#stationsGrid .song-row .song-row-title')||{}).textContent,
      favHidden: document.getElementById('albumFavBtn').hidden, playing: !!(window.currentStation && currentStation.guid) }))()""")
    print(ap)
    check(ap['album'] and ap['name'] == 'Live from the Royal Albert Hall (2024)' and ap['artist'] == 'Alpha', f'{T} album page opens with title and artist {ap}')
    check(ap['rows'] == 20 and ap['first'] == '01 Track 1', f'{T} all 20 songs listed, none started yet {ap["rows"]} {ap["first"]}')
    check(ap['meta'] == 'Archive.org \u00b7 2024' and ap['favHidden'], f'{T} meta line, no favourite button {ap["meta"]}')
    await pg.screenshot(path=f'{shots}/artstream-{theme}{tag}-album.png')
    await pg.evaluate("window.scrollTo(0, 600)"); await pg.wait_for_timeout(500)
    await pg.screenshot(path=f'{shots}/artstream-{theme}{tag}-album-scrolled.png')
    await pg.evaluate("window.scrollTo(0, 0)")
    # Download to Library: on the album's menu and on each song's menu (stubbed native plugin, so only what is asked of it is checked)
    await pg.evaluate("""__t.ev(`window.__dl = []; archiveDlPlugin = function(){ return { downloadToFolder: function(a){ window.__dl.push(a); return Promise.resolve({ files: [], failed: [] }); }, cancelDownload: function(){}, addListener: function(){} }; };
      archiveDlFolder = function(){ return Promise.resolve({ tree: 'T', name: 'Music' }); }; renderAlbumPage(activeAlbumKey)`)""")
    await pg.wait_for_timeout(400)
    await pg.evaluate("document.getElementById('albumMenuBtn').click()"); await pg.wait_for_timeout(300)
    vis = await pg.evaluate("(()=>{ var b = document.getElementById('albumDownloadBtn'); return !b.hidden && b.offsetParent !== null; })()")
    check(vis, f'{T} the album menu offers Download to Library')
    await pg.screenshot(path=f'{shots}/artstream-{theme}{tag}-albummenu.png')
    await pg.evaluate("document.getElementById('albumDownloadBtn').click()"); await pg.wait_for_timeout(1200)
    d = await pg.evaluate("window.__dl.map(function(a){ return { path: a.path, n: a.files.length, names: a.files.slice(0, 2).map(function(f){ return f.name; }) }; })")
    check(len(d) == 1 and d[0]['n'] == 21 and d[0]['path'][0] == 'Archive.org', f'{T} whole album: its 20 songs and the cover go to Archive.org/... {d}')
    await pg.evaluate("document.querySelectorAll('#stationsGrid .song-row .row-more-btn')[2].click()"); await pg.wait_for_timeout(400)
    sv = await pg.evaluate("(()=>{ var b = document.getElementById('rowMenuIaDl'); return b.style.display !== 'none' && b.offsetParent !== null; })()")
    check(sv, f'{T} a song\'s more menu offers Download to Library')
    await pg.screenshot(path=f'{shots}/artstream-{theme}{tag}-songmenu.png')
    await pg.evaluate("document.getElementById('rowMenuIaDl').click()"); await pg.wait_for_timeout(1200)
    d2 = await pg.evaluate("window.__dl.slice(1).map(function(a){ return { id: a.id, n: a.files.length, names: a.files.map(function(f){ return f.name; }) }; })")
    check(len(d2) == 1 and d2[0]['id'] == 's1|03 Track 3.mp3' and d2[0]['names'][0] == '03 Track 3.mp3' and d2[0]['n'] == 2, f'{T} one song: just that file (and the cover) {d2}')
    await pg.evaluate("document.querySelectorAll('.notice-overlay .open, .notice .notice-close').forEach(function(e){ e.click && e.click(); })")
    await pg.evaluate("document.querySelectorAll('#stationsGrid .song-row')[2].click()"); await pg.wait_for_timeout(1200)
    q = await pg.evaluate("__t.ev('playQueue ? playQueue.length : 0')")
    cur = await pg.evaluate("__t.ev('currentStation && currentStation.name')")
    check(q == 20 and cur == '03 Track 3', f'{T} tapping a song plays it with the 20-song queue {q} {cur}')
    # build 754: kept (even with Search everything on), labelled Song in the carousel, with tidy names
    ks = await pg.evaluate("__t.ev(`localStorage.setItem('radioPlayerArchiveAll', '1'); JSON.stringify({ no: !!currentStation.iaNoHistory, album: currentStation.collectionName, artist: currentStation.artistName, hero: heroTextFor(currentStation, null) })`)")
    ks = json.loads(ks); print(ks)
    check(not ks['no'], f'{T} a Now Streaming song is kept in history')
    sw = await pg.evaluate("""__t.ev(`recentStations = [currentStation, { type: 'podcast', guid: 'ia:other/x.mp3', name: 'Searched', collectionName: 'S' }]; saveRecent(); archivePrivacySweep(); JSON.stringify(recentStations.map(function(r){ return r.name; }))`)""")
    check(sw == '["03 Track 3"]', f'{T} the Search-everything clean-up keeps artist-page plays, drops search results {sw}')
    check(ks['hero']['kicker'] == 'Song' and ks['hero']['title'] == '03 Track 3' and 'Alpha' in ks['hero']['line'] and 'Live from the Royal Albert Hall (2024)' in (ks['hero']['line'] + ks['hero']['line2']), f'{T} carousel: Song, its title, artist and album {ks["hero"]}')
    await pg.evaluate("__t.ev(`noteHeroPlayed(currentStation)`); document.querySelector('.mobile-nav-btn[data-nav=home]').click()"); await pg.wait_for_timeout(2000)
    kc = await pg.evaluate("(()=>{ var k = document.querySelector('#npHero .nph-kicker:not(:empty)'); var a = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(); return k ? { text: k.textContent, color: getComputedStyle(k).color, accent: a } : null; })()")
    print(kc)
    check(kc and kc['text'] == 'Song', f'{T} the carousel shows Song {kc}')
    await pg.evaluate("window.scrollTo(0, 0)"); await pg.wait_for_timeout(400)
    await pg.screenshot(path=f'{shots}/artstream-{theme}{tag}-hero.png')
    await pg.evaluate("__t.ev(`localStorage.setItem('radioPlayerArchiveAll', '0')`)")
    await pg.evaluate("__v.open('Alpha')"); await pg.wait_for_timeout(800)
    await pg.evaluate("document.querySelector('.artist-streaming-row .tile').click()"); await pg.wait_for_timeout(1500)
    await pg.evaluate("document.getElementById('detailBackBtn') && document.getElementById('detailBackBtn').click()"); await pg.wait_for_timeout(900)
    check(await pg.evaluate("document.body.classList.contains('artist-open')"), f'{T} back returns to the artist page')

    # off with archive.org in Sources
    await pg.evaluate("__v.open('Alpha')"); await pg.wait_for_timeout(800)
    await pg.evaluate("(()=>{ var s = document.getElementById('archiveSourceSelect'); s.value = 'off'; s.dispatchEvent(new Event('change')); })()"); await pg.wait_for_timeout(400)
    check((await pg.evaluate(ROW))['label'] is None, f'{T} archive.org off: row goes')
    await pg.evaluate("(()=>{ var s = document.getElementById('archiveSourceSelect'); s.value = 'on'; s.dispatchEvent(new Event('change')); })()"); await pg.wait_for_timeout(800)
    check((await pg.evaluate(ROW))['ids'] == ['s1', 's5', 's9', 's10', 's11', 's12'], f'{T} on again: back')
    check(not errs, f'{T} no page errors {errs}')
    await ctx.close()

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        for theme in ('dark', 'light'):
            asked['search'].clear(); asked['meta'].clear()
            await run(b, theme)
        await run(b, 'dark', 1400, 900, '-desktop')
        await b.close()
    print('ALL PASSED' if not fails else f'FAILS {len(fails)}')
    sys.exit(1 if fails else 0)
asyncio.run(main())
