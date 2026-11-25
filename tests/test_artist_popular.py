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
_src = (_src.replace('PORT = 8802', 'PORT = 8811').replace("srv_artvid", "srv_pop")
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


# Build 761 (Mark): Popular on an artist page.
GAP = r'''(()=>{
  function textBottom(h){ var tn = null, w = document.createTreeWalker(h, NodeFilter.SHOW_TEXT); while(w.nextNode()){ if(w.currentNode.textContent.trim()){ tn = w.currentNode; break; } } var r = document.createRange(); r.selectNodeContents(tn); return r.getBoundingClientRect().bottom; }
  var VIS = '.tile-art, .yt-thumb, .song-row-art, .artist-genre-chip, .fh-card, .home-row .tile-art, img, .artist-hero-bio-text';
  function contentTop(el){ var best = null; [el].concat(Array.from(el.querySelectorAll(VIS))).forEach(function(n){ if(n !== el && !n.matches(VIS)) return; if(n === el && !el.matches(VIS)) return; var r = n.getBoundingClientRect(); if(r.height < 4 || r.width < 4) return; if(best === null || r.top < best) best = r.top; }); return best; }
  var heads = Array.from(document.querySelectorAll('#stationsGrid > .grid-section-label, .home-section-head'));
  return heads.filter(function(h){ return h.offsetParent; }).map(function(h){
    var next = h.nextElementSibling, ct = null;
    while(next && ct === null){ if(next.offsetParent) ct = contentTop(next); if(ct === null) next = next.nextElementSibling; }
    var name = ''; var w = document.createTreeWalker(h, NodeFilter.SHOW_TEXT); while(w.nextNode()){ if(w.currentNode.textContent.trim()){ name = w.currentNode.textContent.trim(); break; } }
    return { h: name, gap: ct === null ? null : Math.round(ct - textBottom(h)) };
  });
})()'''
TOP = ['A1 (Remastered)', 'Track 3', 'Lost Song', 'A2', 'Rare Single', 'Track 5', 'Track 1 - Live', 'Track 6', 'Track 7', 'Track 8', 'Track 9', 'Track 2']
popq = {'deezer': [], 'single': 0}
async def route3(r):
    url = r.request.url; u = urlparse(url); hdr = {'Access-Control-Allow-Origin': '*'}
    if u.netloc == 'api.deezer.com' and u.path == '/search/artist':
        popq['deezer'].append(url)
        q = parse_qs(u.query).get('q', [''])[0]
        data = [{'id': 1, 'name': 'Alpha'}] if q == 'Alpha' else []
        return await r.fulfill(status=200, content_type='application/json', headers=hdr, body=json.dumps({'data': data}))
    if u.netloc == 'api.deezer.com' and u.path == '/artist/1/top':
        popq['deezer'].append(url)
        data = [{'title': t, 'title_short': t, 'duration': 200, 'album': {'title': 'Album ' + str(i), 'cover_big': 'https://cdn.deezer.test/c%d.png' % i}} for i, t in enumerate(TOP)]
        return await r.fulfill(status=200, content_type='application/json', headers=hdr, body=json.dumps({'data': data}))
    if u.netloc == 'cdn.deezer.test':
        return await r.fulfill(status=200, content_type='image/png', headers=hdr, body=BLUE)
    if u.netloc == 'archive.org' and u.path == '/advancedsearch.php' and 'Rare Single' in parse_qs(u.query)['q'][0]:
        popq['single'] += 1
        return await r.fulfill(status=200, content_type='application/json', headers=hdr, body=json.dumps({'response': {'numFound': 1, 'docs': [{'identifier': 'r1', 'title': 'Alpha - Rare Single', 'creator': 'Alpha', 'year': '1999', 'downloads': 10, 'mediatype': 'audio'}]}}))
    if u.netloc == 'archive.org' and u.path == '/advancedsearch.php' and 'title:("' in parse_qs(u.query)['q'][0]:
        return await r.fulfill(status=200, content_type='application/json', headers=hdr, body=json.dumps({'response': {'numFound': 0, 'docs': []}}))
    if u.netloc == 'archive.org' and u.path == '/metadata/r1':
        return await r.fulfill(status=200, content_type='application/json', headers=hdr, body=json.dumps({'files': [{'name': '01 Rare Single.mp3', 'format': 'VBR MP3', 'size': '9'}]}))
    return await route2(r)
POP = """(()=>{ var l = document.querySelector('.artist-popular-label'); if(!l) return null;
  var rows = Array.from(document.querySelectorAll('.artist-popular-row'));
  var kids = Array.from(document.getElementById('stationsGrid').children);
  return { first: kids[0] === l, rows: rows.map(function(r){ var s = r.querySelector('.song-row-sub'); return [r.querySelector('.song-row-title').textContent, !!r.querySelector('.pop-ia-ico'), s ? s.textContent : '', !r.hidden]; }),
    more: (document.querySelector('.artist-popular-more button') || {}).textContent || null,
    label: l.textContent, tags: document.querySelectorAll('.artist-popular-row .song-row-tag, .artist-popular-row .lib-tag').length }; })()"""
async def run(b, theme, w=327, h=675):
    T = f'[{theme}]'
    ctx = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=3.3, is_mobile=True, has_touch=True, color_scheme=theme)
    await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
    await ctx.add_init_script("""(function(){ var C = window.Capacitor, orig = C.Plugins.AmplifyPlayer;
      C.Plugins.AmplifyPlayer = new Proxy(orig, { get: function(t, k){ if(k === 'fetchText') return function(o){
        if(/^https:\\/\\/(api\\.deezer\\.com)/.test(o.url)) return fetch(o.url).then(function(r){ return r.text(); }).then(function(x){ return { text: x, url: o.url }; });
        return orig.fetchText(o); }; return orig[k]; } }); })();""")
    pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.route('**/*', route3)
    await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
    await pg.evaluate("""(function(){ var ov=document.getElementById('addMusicOverlay'); if(ov) ov.classList.add('open');
      var btn=document.getElementById('addMusicFolderBtn'); btn.disabled=false; btn.click(); })()""")
    for _ in range(60):
        await pg.wait_for_timeout(500)
        if await pg.evaluate('__v.tracks()') >= 5: break
    await pg.evaluate("document.getElementById('addMusicOverlay').classList.remove('open')")
    await pg.wait_for_timeout(300); await pg.evaluate('__v.hide()')
    # a bio for Alpha
    await pg.evaluate("""__t.ev(`saveArtistMeta({ key: 'alpha', query: 'Alpha', ok: true, manual: true, name: 'Alpha', bio: 'Alpha is a band from somewhere, known for long songs and short albums. They have toured widely and released many records over the years.', photoUrl: '', sourceUrl: '', description: '', ts: Date.now() })`)""")
    await pg.wait_for_timeout(300)
    await pg.evaluate("__v.open('Alpha')"); await pg.wait_for_timeout(7000)
    r = await pg.evaluate(POP)
    print('DBG', await pg.evaluate("__t.ev(`JSON.stringify({ ns: (nsMap().alpha || {}).items && nsMap().alpha.items.map(function(i){ return [i.id, (i.tr || []).length]; }), pop: popMap().alpha && Object.keys(popMap().alpha), arch: sourceOn('archive'), res: popResolve(findArtistEntry('alpha'), popMap().alpha).list.length, top: popMap().alpha.top.map(function(t){ return t.t; }), ia: popMap().alpha.ia, n3: popNorm('Track 3'), tr0: nsMap().alpha.items[0].tr.slice(0,3), ask: popResolve(findArtistEntry('alpha'), popMap().alpha).ask.map(function(t){ return t.t; }) })`)"))
    names = [x[0] for x in r['rows']]
    check(r['label'] == 'Popular' and r['first'], f'{T} Popular is the first section, headed Popular (no description)')
    check(names == ['A1', 'Track 3', 'A2', 'Rare Single', 'Track 5', 'Track 1', 'Track 6', 'Track 7', 'Track 8', 'Track 9'], f'{T} ten playable songs in popularity order; one found nowhere left out {names}')
    lib = [x for x in r['rows'] if x[0] in ('A1', 'A2')]
    check(all(not x[1] for x in lib) and r['tags'] == 0, f'{T} library songs carry no tag or icon {lib}')
    ia = [x for x in r['rows'] if x[0] not in ('A1', 'A2')]
    check(all(x[1] for x in ia), f'{T} archive.org songs have the archive.org icon before the album')
    check([x[3] for x in r['rows']] == [True] * 5 + [False] * 5 and r['more'] == 'Show more', f'{T} five shown, the rest behind Show more')
    check(popq['single'] >= 1, f'{T} a song on no Now Streaming album is looked for as an upload')
    # Bio: at the end, under Bio, just above Genres; not in the header
    bio = await pg.evaluate("""(()=>{ var g = document.getElementById('stationsGrid'); var kids = Array.from(g.children); var l = g.querySelector('.artist-bio-label'), gh = g.querySelector('.artist-genres-head');
      return { label: l && l.textContent, idx: kids.indexOf(l), next: l && l.nextElementSibling.className, genres: gh ? kids.indexOf(gh) : -1, hero: getComputedStyle(document.getElementById('artistHeroBio')).display, text: !!g.querySelector('.artist-bio-sec .artist-hero-bio-text'), more: !!g.querySelector('.artist-bio-sec #artistBioMoreBtn') }; })()""")
    print(bio)
    check(bio['label'] == 'Bio' and bio['hero'] == 'none' and bio['text'] and bio['more'], f'{T} the bio moved to a Bio section with its More link {bio}')
    gaps = {k['h']: k['gap'] for k in await pg.evaluate(GAP)}
    print('GAPS', gaps)
    check(abs(gaps.get('Popular', 0) - 14) <= 2 and abs(gaps.get('Bio', 0) - 14) <= 2, f'{T} Popular and Bio headings sit 14px above their content like the rest {gaps}')
    check(bio['genres'] == -1 or bio['genres'] == bio['idx'] + 2, f'{T} Bio sits just above Genres {bio}')
    ORDER = """(()=>{ var kids = Array.from(document.getElementById('stationsGrid').children); function at(sel){ var e = document.querySelector('#stationsGrid > ' + sel); return e ? kids.indexOf(e) : -1; }
      return { ns: Math.max(at('.artist-streaming-row'), at('.artist-streaming-more')), bio: at('.artist-bio-label'), genres: at('.artist-genres-head') }; })()"""
    o1 = await pg.evaluate(ORDER)
    # drawn the other way round: the bio first, then Now Streaming again
    await pg.evaluate("__t.ev(`var e = findArtistEntry('alpha'); paintArtistBioSec(e); stationsGrid.querySelectorAll('.artist-streaming-label, .artist-streaming-row, .artist-streaming-more').forEach(function(n){ n.remove(); }); paintArtistStreaming(e, nsMap().alpha);`)")
    await pg.wait_for_timeout(300)
    o2 = await pg.evaluate(ORDER)
    print('ORDER', o1, o2)
    check(all(o['ns'] >= 0 and o['ns'] < o['bio'] < o['genres'] for o in (o1, o2)), f'{T} Bio sits below Now Streaming and above Genres, whichever is drawn first {o1} {o2}')
    await pg.evaluate("window.scrollTo(0, 0)"); await pg.wait_for_timeout(300)
    await pg.evaluate("document.querySelector('.artist-popular-label').scrollIntoView({ block: 'start' }); window.scrollBy(0, -80)"); await pg.wait_for_timeout(500)
    await pg.screenshot(path=f'{shots}/pop-{theme}-0.png')
    await pg.evaluate("document.querySelector('.artist-popular-more button').click()"); await pg.wait_for_timeout(400)
    r2 = await pg.evaluate(POP)
    check(all(x[3] for x in r2['rows']) and r2['more'] == 'Show less', f'{T} Show more opens all ten')
    await pg.evaluate("document.querySelectorAll('.artist-popular-row')[5].scrollIntoView({ block: 'center' })"); await pg.wait_for_timeout(400)
    await pg.screenshot(path=f'{shots}/pop-{theme}-1.png')
    await pg.evaluate("document.querySelector('.artist-bio-label').scrollIntoView({ block: 'start' }); window.scrollBy(0, -80)"); await pg.wait_for_timeout(500)
    await pg.screenshot(path=f'{shots}/pop-{theme}-bio.png')
    # Build 762: Popular's rows look exactly like Library > Songs (gap between rows, row height, cover, type)
    MEAS = """(sel)=>{ var rs = Array.from(document.querySelectorAll(sel)).filter(function(r){ return r.offsetParent; }).slice(0, 4);
      var gaps = []; for(var i = 1; i < rs.length; i++) gaps.push(Math.round(rs[i].getBoundingClientRect().top - rs[i-1].getBoundingClientRect().bottom));
      var a = rs[0].querySelector('.song-row-art'), ti = rs[0].querySelector('.song-row-title'), su = rs[0].querySelector('.song-row-sub');
      return { gaps: gaps, art: Math.round(a.getBoundingClientRect().width), title: getComputedStyle(ti).fontSize + ' ' + getComputedStyle(ti).fontWeight, sub: getComputedStyle(su).fontSize,
        left: Math.round(a.getBoundingClientRect().left) }; }"""
    popm = await pg.evaluate(MEAS, '.artist-popular-row')
    rk = await pg.evaluate("""(()=>{ var rs = Array.from(document.querySelectorAll('.artist-popular-row')); return rs.map(function(r){ var n = r.querySelector('.chart-rank'), a = r.querySelector('.song-row-art');
      if(!n) return null; var nb = n.getBoundingClientRect(), ab = a.getBoundingClientRect(), cs = getComputedStyle(n);
      return { t: n.textContent, before: nb.right <= ab.left, mid: Math.round(Math.abs((nb.top + nb.bottom) / 2 - (ab.top + ab.bottom) / 2)), font: cs.fontSize + ' ' + cs.fontWeight, left: Math.round(nb.left) }; }); })()""")
    await pg.evaluate("__t.ev(`runLibrarySection('songs')`)"); await pg.wait_for_timeout(1500)
    await pg.evaluate("window.scrollTo(0, 0)"); await pg.wait_for_timeout(300)
    await pg.screenshot(path=f'{shots}/pop-{theme}-ref-songs.png')
    libm = await pg.evaluate(MEAS, '#stationsGrid .song-row:not(.shuffle-all-row)')
    print('POPULAR', popm); print('SONGS  ', libm)
    check(popm['gaps'] and libm['gaps'] and max(popm['gaps']) == min(popm['gaps']) == libm['gaps'][0], f'{T} gap between Popular songs = Library > Songs ({popm["gaps"]} vs {libm["gaps"]})')
    check(popm['art'] == libm['art'] and popm['title'] == libm['title'] and popm['sub'] == libm['sub'], f'{T} same cover size and type as Library > Songs')
    print('RANKS', rk[:3])
    check(all(rk) and [r['t'] for r in rk] == [str(i) for i in range(1, 11)], f'{T} numbered 1 to 10')
    check(all(r['before'] and r['mid'] <= 2 for r in rk), f'{T} each number sits before its cover, centred on it')
    check(all(r['font'] == '15px 700' for r in rk) and rk[0]['left'] == libm['left'], f'{T} numbers in Top 100 style; the list starts at the page margin like Library > Songs ({rk[0]["font"]}, {rk[0]["left"]} vs {libm["left"]})')
    await pg.evaluate("__v.open('Alpha')"); await pg.wait_for_timeout(2500)
    await pg.evaluate("document.querySelector('.artist-popular-label').scrollIntoView({ block: 'start' }); window.scrollBy(0, -80)"); await pg.wait_for_timeout(500)
    await pg.screenshot(path=f'{shots}/pop-{theme}-0.png')
    # tap an archive.org song: plays it with the list queued
    await pg.evaluate("document.querySelectorAll('.artist-popular-row')[1].click()"); await pg.wait_for_timeout(1200)
    st = await pg.evaluate("__t.ev(`JSON.stringify({ cur: currentStation && currentStation.name, g: currentStation && currentStation.guid, q: (typeof playQueue !== 'undefined' && playQueue) ? playQueue.length : -1 })`)")
    print(st)
    check('Track 3' in st and '"q":10' in st, f'{T} tapping a song plays it with Popular queued {st}')
    # nothing playable: no section
    await pg.evaluate("__t.ev(`popMap().bravo = { ts: Date.now(), an: '', top: [{ t: 'Nowhere Song', alb: '', cov: '', dur: 1 }], ia: { nowheresong: 0 } }`)")
    await pg.evaluate("__v.open('Bravo')"); await pg.wait_for_timeout(2500)
    none = await pg.evaluate("!!document.querySelector('.artist-popular-label')")
    check(not none, f'{T} no playable songs: no Popular section')
    check(not errs, f'{T} no page errors {errs}')
    await ctx.close()
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        await run(b, 'dark'); await run(b, 'light')
        await b.close()
    print('ALL PASSED' if not fails else f'FAILS {len(fails)}')
    sys.exit(1 if fails else 0)
asyncio.run(main())
