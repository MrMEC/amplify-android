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
_src = (_src.replace('PORT = 8802', 'PORT = 8810').replace("srv_artvid", "srv_feat2")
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


import base64
def durl(rgb, w=96, h=64):
    return 'data:image/png;base64,' + base64.b64encode(png(rgb, w, h)).decode()
SEED = """
  zenState.recent = [ZEN_PRESETS[1].id];
  recentGenreScores = function(){ return { Rock: 900, Jazz: 700, Soul: 500, Pop: 400, Blues: 300, Reggae: 30 }; };
  hot100Latest = { date: '2026-11-21' };
  hot100Items = function(){ return [{ type: 'chartsong', rank: 1, name: 'Number One Song', artist: 'Chart Star', songKey: 'chart star|number one song', chartDate: '2026-11-21', favicon: '%TOP%' }]; };
  channelHistory.length = 0; channelHistory.push({ url: 'http://example.test/news.m3u8', name: 'News 24', logo: '%LOGO%', cats: [], at: Date.now() });
  heroHistLoad = function(){ return [
    { r: 'item', k: 'v1', it: { type: 'video', videoKind: 'movie', id: 'm1', name: 'The Big Movie', favicon: '%MOVIE%' } },
    { r: 'item', k: 'v2', it: { type: 'video', videoKind: 'episode', id: 'e1', name: 'Pilot', favicon: '%SHOW%' } },
    { r: 'item', k: 'v3', it: { type: 'video', videoKind: 'music', id: 'mvx', name: 'Dance Video', artist: 'Alpha', favicon: '%MV%' } } ]; };
  featuredHomeEl.dataset.sig = ''; renderFeaturedHome();
"""
async def run(b, theme, w=327, h=675):
    T = f'[{theme} {w}]'
    ctx = await b.new_context(viewport={'width': w, 'height': h}, device_scale_factor=3.3, is_mobile=True, has_touch=True, color_scheme=theme)
    await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
    pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    await pg.route('**/*', route2)
    await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
    await pg.evaluate("__v.hide()") if await pg.evaluate("!!window.__v") else None
    seed = SEED.replace('%TOP%', durl((200, 60, 60))).replace('%LOGO%', durl((240, 240, 240), 64, 64)).replace('%MOVIE%', durl((40, 90, 160), 60, 90)).replace('%SHOW%', durl((30, 140, 90), 60, 90)).replace('%MV%', durl((150, 50, 160)))
    await pg.evaluate("document.querySelector('.mobile-nav-btn[data-nav=home]').click()"); await pg.wait_for_timeout(1500)
    await pg.evaluate("(s) => __t.ev(s)", seed); await pg.wait_for_timeout(800)
    cards = await pg.evaluate("Array.from(document.querySelectorAll('#featuredHome .fh-slide:not(.fh-clone)')).map(function(c){ return [c.dataset.fid, (c.querySelector('.fh-eyebrow') || {}).textContent || '', c.querySelector('.fh-title').textContent, c.querySelector('.fh-sub').textContent, !!c.querySelector('.fh-bg') && getComputedStyle(c.querySelector('.fh-bg')).backgroundImage.slice(0, 20)]; })")
    for c in cards: print(c)
    ids = [c[0] for c in cards]
    check(ids[:1] == ['season:thanksgiving'] or 'season' not in ids[0], f'{T} the season (if on today) comes first {ids}')
    check([x for x in ids if not x.startswith('season')] == ['zen', 'genre', 'top100', 'livetv', 'music', 'movies', 'shows'], f'{T} every feature has a card, in order {ids}')
    gen = [c for c in cards if c[0] == 'genre'][0][2]
    check(gen in ('Rock', 'Jazz', 'Soul', 'Pop', 'Blues'), f'{T} the genre is one of the top five played ({gen})')
    check(all(c[4] and c[4].startswith('url(') for c in cards if c[0] in ('zen', 'top100', 'livetv', 'music', 'movies', 'shows')), f'{T} each card has its picture')
    dots = await pg.evaluate("document.querySelectorAll('#featuredHome .fh-dot').length")
    check(dots == len(cards), f'{T} a dot per card ({dots})')
    # each card, one at a time
    await pg.evaluate("document.getElementById('featuredHome').scrollIntoView({ block: 'center' })"); await pg.wait_for_timeout(400)
    for i in range(len(cards)):
        await pg.evaluate(f"(()=>{{ var t = document.querySelector('#featuredHome .fh-track'); t.scrollTo({{ left: {i} * t.clientWidth }}); }})()"); await pg.wait_for_timeout(450)
        await pg.screenshot(path=f'{shots}/feat-{theme}-{w}-{i}.png')
    # it turns by itself
    await pg.evaluate("__t.ev('featStop()')")
    await pg.evaluate("(()=>{ var t = document.querySelector('#featuredHome .fh-track'); t.scrollTo({ left: 0 }); })()"); await pg.wait_for_timeout(1200)
    await pg.evaluate("__t.ev('featHoldUntil = 0; featStart()')")
    start = await pg.evaluate("(()=>{ var t = document.querySelector('#featuredHome .fh-track'); return Math.round(t.scrollLeft / t.clientWidth); })()")
    await pg.wait_for_timeout(7400)
    at = await pg.evaluate("(()=>{ var t = document.querySelector('#featuredHome .fh-track'); return Math.round(t.scrollLeft / t.clientWidth); })()")
    on = await pg.evaluate("Array.from(document.querySelectorAll('#featuredHome .fh-dot')).findIndex(function(d){ return d.classList.contains('on'); })")
    n = len(cards)
    check(at == (start + 1) % n and on == at, f'{T} it turns to the next card by itself ({start} -> card {at}, dot {on})')
    # build 759: from the last card it carries on forward to the first (no rewind)
    await pg.evaluate("__t.ev('featStop()')")
    await pg.evaluate(f"(()=>{{ var t = document.querySelector('#featuredHome .fh-track'); t.scrollLeft = {n - 1} * t.clientWidth; }})()"); await pg.wait_for_timeout(1200)
    await pg.evaluate("__t.ev('featHoldUntil = 0; featStart()')")
    pos = []
    for _ in range(26):
        await pg.wait_for_timeout(300)
        pos.append(await pg.evaluate("(()=>{ var t = document.querySelector('#featuredHome .fh-track'); return Math.round(t.scrollLeft / t.clientWidth * 100) / 100; })()"))
    print('WRAP', pos)
    on0 = await pg.evaluate("Array.from(document.querySelectorAll('#featuredHome .fh-dot')).findIndex(function(d){ return d.classList.contains('on'); })")
    mid = [p for p in pos if n - 1 < p < n]
    back = [p for p in pos if 0 < p < n - 1.05]
    check(pos[-1] == 0 and on0 == 0 and mid and not back, f'{T} last card -> first card, moving forward (no rewind across the others) dot {on0}')
    await pg.screenshot(path=f'{shots}/feat-{theme}-{w}-wrap.png')
    # a tap opens the section: Movies
    await pg.evaluate("document.querySelector('#featuredHome .fh-slide[data-fid=movies]').click()"); await pg.wait_for_timeout(1200)
    tab = await pg.evaluate("__t.ev('videoTab')")
    check(tab == 'movies', f'{T} tapping Movies opens Watch > Movies ({tab})')
    # settings: toggles
    await pg.evaluate("document.querySelector('.mobile-nav-btn[data-nav=home]').click()"); await pg.wait_for_timeout(1200)
    await pg.evaluate("__t.ev(`openSettingsAt('home-featured')`)"); await pg.wait_for_timeout(800)
    rows = await pg.evaluate("Array.from(document.querySelectorAll('#featExtrasRows .settings-row')).map(function(r){ return [r.querySelector('.settings-label').textContent, r.querySelector('select').value]; })")
    check(rows == [['Zen','on'],['Genres','on'],['Top 100','on'],['Live TV','on'],['Music Videos','on'],['Movies','on'],['TV Shows','on']], f'{T} a switch for each, all on {rows}')
    await pg.screenshot(path=f'{shots}/feat-{theme}-{w}-settings.png')
    await pg.evaluate("document.querySelector('#featExtrasRows').scrollIntoView({ block: 'start' })"); await pg.wait_for_timeout(300)
    await pg.screenshot(path=f'{shots}/feat-{theme}-{w}-settings2.png')
    await pg.select_option('.fe-select[data-fid=zen]', 'off'); await pg.wait_for_timeout(300)
    await pg.evaluate("__t.ev('closeSettings()')"); await pg.wait_for_timeout(600)
    ids2 = await pg.evaluate("Array.from(document.querySelectorAll('#featuredHome .fh-slide:not(.fh-clone)')).map(function(c){ return c.dataset.fid; })")
    check('zen' not in ids2 and 'genre' in ids2, f'{T} Zen off: its card goes {ids2}')
    kept = await pg.evaluate("localStorage.getItem('amplifyFeaturedExtras')")
    check('"zen":false' in kept, f'{T} the switch is kept {kept}')
    # Search settings
    await pg.evaluate("__t.ev('openSettings()')"); await pg.wait_for_timeout(600)
    await pg.screenshot(path=f'{shots}/setsearch-{theme}-0.png')
    await pg.fill('#setSearchInput', 'tv shows'); await pg.wait_for_timeout(300)
    hits = await pg.evaluate("Array.from(document.querySelectorAll('.set-search-hit')).map(function(b){ return [b.querySelector('.ssh-name').textContent, b.querySelector('.ssh-path').textContent]; })")
    print(hits)
    cats = await pg.evaluate("Array.from(document.querySelectorAll('#setHome > .set-cat')).filter(function(b){ return b.offsetParent; }).length")
    check(any(h[0] == 'TV Shows' and 'Featured' in h[1] for h in hits) and cats == 0, f'{T} typing finds the setting (with where it is) and the category list steps aside {hits[:4]} {cats}')
    await pg.screenshot(path=f'{shots}/setsearch-{theme}-1.png')
    await pg.fill('#setSearchInput', 'accent'); await pg.wait_for_timeout(300)
    await pg.screenshot(path=f'{shots}/setsearch-{theme}-2.png')
    n2 = await pg.evaluate("document.querySelectorAll('.set-search-hit').length")
    check(n2 >= 1, f'{T} other settings are found too ({n2} for accent)')
    await pg.fill('#setSearchInput', 'tv shows'); await pg.wait_for_timeout(300)
    await pg.evaluate("Array.from(document.querySelectorAll('.set-search-hit')).filter(function(b){ return b.querySelector('.ssh-name').textContent === 'TV Shows'; })[0].click()"); await pg.wait_for_timeout(400)
    st = await pg.evaluate("({ cat: document.getElementById('settingsPanel').getAttribute('data-set-cat'), hit: !!document.querySelector('.settings-row.set-hit'), title: document.getElementById('settingsTitle').textContent })")
    check(st['cat'] == 'home-featured' and st['hit'], f'{T} a result opens its page and points the setting out {st}')
    await pg.screenshot(path=f'{shots}/setsearch-{theme}-3.png')
    await pg.evaluate("__t.ev('showSettingsCat(\\'\\')')"); await pg.wait_for_timeout(200)
    await pg.fill('#setSearchInput', 'qwertyzzz'); await pg.wait_for_timeout(300)
    none = await pg.evaluate("(document.querySelector('.set-search-none') || {}).textContent || ''")
    check('No settings match' in none, f'{T} nothing found says so ({none})')
    await pg.click('#setSearchClear'); await pg.wait_for_timeout(200)
    back = await pg.evaluate("Array.from(document.querySelectorAll('#setHome > .set-cat')).filter(function(b){ return b.offsetParent; }).length")
    check(back >= 6, f'{T} clearing brings the categories back ({back})')
    check(not errs, f'{T} no page errors {errs}')
    await ctx.close()
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        await run(b, "dark"); await run(b, "light")
        await b.close()
    print('ALL PASSED' if not fails else f'FAILS {len(fails)}')
    sys.exit(1 if fails else 0)
asyncio.run(main())
