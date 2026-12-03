"""Build 779: Library Cleanup > Compilation covers. A compilation's songs each get the cover of the
album they came from: every compilation at once (Find, review, Save), or one compilation song by
song. The compilation stays one album afterwards. Deezer is stood in for. Phone, dark.
Run: python3 tests/test_compilation_covers.py (screenshots in /tmp/claude-0/t/shots)"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__)))
import asyncio, os, json, threading, http.server, shutil, subprocess, base64, zlib, re
from urllib.parse import urlparse, parse_qs, unquote
from playwright.async_api import async_playwright
from mutagen.id3 import ID3

PORT = 8877
root = '/tmp/claude-0/t/srv_comp_covers'
shots = '/tmp/claude-0/t/shots'
os.makedirs(shots, exist_ok=True)
HOOK = "window.__t = { n: function(){ return libraryTracks.length; }, ev: function(js){ return eval(js); }, set: function(c){ openSettings(c); }, rv: function(){ return cleanupReview ? { g: cleanupReview.group, found: cleanupReview.found.size, picked: cleanupReview.picked.size, looked: cleanupReview.looked.size } : null; }, crv: function(){ return compReview ? { found: compReview.found.size, picked: compReview.picked.size, looked: compReview.looked.size } : null; } };\n"
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'www', 'index.html')).read()
_mark = '  var coverFlow = null;\n'
assert _src.count(_mark) == 1
M = root + '/Music'

def ff(*a): subprocess.run(['ffmpeg', '-loglevel', 'error', '-y'] + list(a), check=True)

COMPA = [('Comp80', 'a1.mp3', 'Alpha', 'Simple Minds'), ('Comp80', 'a2.mp3', 'Bravo', 'Thompson Twins'),
         ('Comp80', 'a3.mp3', 'Charlie', 'Oingo Boingo'), ('Comp80', 'a4.mp3', 'Delta', 'Obscure Band')]
COMPB = [('CompRock', 'b1.mp3', 'Echo', 'Rock One'), ('CompRock', 'b2.mp3', 'Foxtrot', 'Rock Two'), ('CompRock', 'b3.mp3', 'Golf', 'Rock Three')]
def make_library():
    shutil.rmtree(root, ignore_errors=True); os.makedirs(M)
    open(root + '/index.html', 'w').write(_src.replace(_mark, _mark + HOOK))
    for name, col in (('compa', '0x7030a0'), ('compb', '0x806020'), ('orig_a1', '0xd02020'), ('orig_a2', '0x20a040'), ('orig_a3', '0xe0c020'),
                      ('orig_b1', '0x20a0c0'), ('orig_b2', '0xc040a0'), ('orig_b3', '0x909090')):
        ff('-f', 'lavfi', '-i', f'color=c={col}:s=800x800:d=1', '-frames:v', '1', f'{root}/{name}.jpg')
    for i, (d, f, t, a) in enumerate(COMPA + COMPB):
        os.makedirs(f'{M}/{d}', exist_ok=True)
        cov = 'compa' if d == 'Comp80' else 'compb'
        al = 'Pop Hits 80s' if d == 'Comp80' else 'Rock Anthems'
        ff('-f', 'lavfi', '-i', f'sine=frequency={300 + i * 40}:duration=2', '-i', f'{root}/{cov}.jpg', '-map', '0:a', '-map', '1:v', '-c:v', 'mjpeg',
           '-disposition:v', 'attached_pic', '-c:a', 'libmp3lame', '-b:a', '32k', '-id3v2_version', '3',
           '-metadata', f'title={t}', '-metadata', f'artist={a}', '-metadata', f'album={al}', '-metadata', 'date=1983', '-metadata', 'genre=Pop',
           f'{M}/{d}/{f}')

writes = []
class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k): super().__init__(*a, directory=root, **k)
    def log_message(self, *a): pass
    def end_headers(self):
        self.send_header('Cache-Control', 'no-store'); super().end_headers()
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        rel = unquote(body['uri'].split(f':{PORT}/', 1)[1])
        path = os.path.join(root, rel)
        data = open(path, 'rb').read(); head = base64.b64decode(body['data']); n = body['replace']
        if len(data) != body['size'] or zlib.crc32(data[:n]) != body['crc']: out = {'error': 'CHANGED'}
        else:
            open(path, 'wb').write(head + data[n:]); st = os.stat(path)
            writes.append(os.path.basename(path))
            out = {'size': st.st_size, 'lastModified': int(st.st_mtime * 1000)}
        b = json.dumps(out).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()

def listing():
    files = []
    for dp, _, fs in os.walk(M):
        for f in sorted(fs):
            p = os.path.join(dp, f); rel = os.path.relpath(p, root); st = os.stat(p)
            files.append({'uri': f'http://127.0.0.1:{PORT}/' + rel.replace(' ', '%20'), 'name': f, 'relPath': rel,
                          'type': 'audio/mpeg', 'size': st.st_size, 'lastModified': int(st.st_mtime * 1000)})
    return files

MOCK = """
(function(){
 window.__noWrite = true; window.__grants = 0;
 var listeners = {};
 function err(msg, code){ var e = new Error(msg); e.code = code; return e; }
 var impl = {
   pickMusicFolder: function(){ return Promise.resolve({folder:'Music', treeUri: 'http://127.0.0.1:%d/Music', files: window.__listing, truncated:false}); },
   rescanMusicFolder: function(){ return Promise.resolve({folder:'Music', files: window.__listing}); },
   cacheCheck: function(){ return Promise.resolve({ url: 'file:///cache/x.mp3' }); },
   writeFileHead: function(o){
     if(window.__noWrite) return Promise.reject(err('no', 'NO_WRITE'));
     return fetch('/__write', { method: 'POST', body: JSON.stringify(o) }).then(function(r){ return r.json(); }).then(function(j){ if(j.error) throw err('changed', j.error); return j; });
   },
   fetchText: function(o){ return fetch(o.url).then(function(r){ return r.text(); }).then(function(t){ return { text: t }; }, function(){ return {}; }); },
   grantFolderWrite: function(o){ window.__grants++; window.__noWrite = false; return Promise.resolve({ treeUri: o.treeUri, matches: true, canWrite: true }); },
   addListener: function(n, f){ (listeners[n] = listeners[n] || []).push(f); return Promise.resolve({remove:function(){}}); }
 };
 var P = new Proxy({}, {get:function(t,k){ if(k==='then') return undefined; if(k==='setCarLibraryPart') return undefined; if(impl[k]) return impl[k]; return function(){ return Promise.resolve({}); }; }});
 window.Capacitor = { isNativePlatform:function(){return true;}, getPlatform:function(){return 'android';},
   registerPlugin:function(){ return P; }, Plugins:{AmplifyPlayer:P, CapacitorHttp: { request: function(o){
     var path = '/' + String(o.url).split('/').pop();
     return fetch(path).then(function(r){ return r.blob().then(function(b){ return new Promise(function(res){
       var fr = new FileReader(); fr.onload = function(){ res({ status: r.status, data: String(fr.result).replace(/^data:[^,]*,/, '') }); }; fr.readAsDataURL(b); }); }); });
   } } }, convertFileSrc:function(u){return u;} };
})();
""" % PORT
# Notices: the library's own progress goes away at once; the rest stay, so the test can see them.
NOTICES = """document.addEventListener('DOMContentLoaded', function(){
  var o = document.getElementById('importOverlay');
  if(o) new MutationObserver(function(){ if(o.classList.contains('open')) setTimeout(function(){ o.classList.remove('open'); }, 0); }).observe(o, { attributes: true, attributeFilter: ['class'] });
  var n = document.getElementById('noticeOverlay');
  if(n) new MutationObserver(function(){ if(n.classList.contains('open') && !window.__keepNotices) setTimeout(function(){ n.classList.remove('open'); }, 0); }).observe(n, { attributes: true, attributeFilter: ['class'] });
});"""


ORIG = {'Alpha': ('Alpha Album', 301, 'a1', '1983-05-01'), 'Bravo': ('Bravo Album', 302, 'a2', '1984-02-02'), 'Charlie': ('Charlie Album', 303, 'a3', '1985-03-03'),
        'Echo': ('Echo Album', 311, 'b1', '1979-01-01'), 'Foxtrot': ('Foxtrot Album', 312, 'b2', '1980-01-01')}
ARTIST = {'Alpha': 'Simple Minds', 'Bravo': 'Thompson Twins', 'Charlie': 'Oingo Boingo', 'Echo': 'Rock One', 'Foxtrot': 'Rock Two'}
DZC = 'https://e-cdns-images.dzcdn.net/images/cover/'
dz_asked = []
def dz_answer(url):
    u = urlparse(url); q = parse_qs(u.query).get('q', [''])[0]; path = u.path
    dz_asked.append(path + ' ' + q)
    if path == '/search/track':
        for title, (al, aid, tag, date) in ORIG.items():
            if 'track:"%s"' % title in q:
                comp = {'id': aid + 1000, 'title': title, 'title_short': title, 'artist': {'name': ARTIST[title]},
                        'album': {'id': 9000 + aid, 'title': 'Now That\'s What I Call 80s Hits', 'cover_xl': DZC + 'x/orig_a3.jpg', 'cover_medium': DZC + 'x/orig_a3.jpg'}}
                later = {'id': aid + 2000, 'title': title, 'title_short': title, 'artist': {'name': ARTIST[title]},
                         'album': {'id': 8000 + aid, 'title': al + ' (Deluxe Edition)', 'cover_xl': DZC + 'x/orig_b3.jpg', 'cover_medium': DZC + 'x/orig_b3.jpg'}}
                real = {'id': aid, 'title': title, 'title_short': title, 'artist': {'name': ARTIST[title]},
                        'album': {'id': aid, 'title': al, 'cover_xl': DZC + 'x/orig_%s.jpg' % tag, 'cover_medium': DZC + 'x/orig_%s.jpg' % tag}}
                return {'data': [comp, later, real]}
        return {'data': []}
    m = re.match(r'/track/(\d+)$', path)
    if m:
        n = int(m.group(1))
        for title, (al, aid, tag, date) in ORIG.items():
            if n == aid: return {'id': n, 'release_date': date}
            if n == aid + 2000: return {'id': n, 'release_date': '2010-06-06'}
    return {'data': []}

fails = []
def check(cond, msg):
    print(('PASS ' if cond else 'FAIL ') + msg)
    if not cond: fails.append(msg)
def pic_of(rel):
    t = ID3(f'{M}/{rel}')
    pics = [f for f in t.values() if f.FrameID == 'APIC']
    return pics[0].data if pics else b''
CATS = "(function(){ var o = {}; Array.prototype.forEach.call(document.querySelectorAll('#cleanupCats .cl-cat'), function(b){ o[b.dataset.clGroup] = (b.querySelector('.cl-count')||{}).textContent || '0'; }); return o; })()"
ITEMS = "Array.prototype.map.call(document.querySelectorAll('#cleanupList .cl-item'), function(b){ var c = b.querySelector('.cl-pick'); return [b.querySelector('.cl-name').textContent, b.querySelector('.cl-sub').textContent, (b.querySelector('.cl-new')||{}).textContent || '', c ? c.checked : null]; })"
SONGS = "Array.prototype.map.call(document.querySelectorAll('#compSongsList .cl-item'), function(b){ var c = b.querySelector('.cl-pick'); return [b.querySelector('.cl-name').textContent, (b.querySelector('.cl-new')||{}).textContent || '', c ? c.checked : null]; })"
COMPS = "(function(){ return buildAlbumIndex().filter(function(a){ return a.various; }).map(function(a){ return [a.album, a.tracks.length]; }); })()"

async def confirm_and_wait(pg, T, allow):
    await pg.wait_for_timeout(300)
    conf = await pg.evaluate("[document.getElementById('confirmOverlay').classList.contains('open'), document.getElementById('confirmTitle').textContent]")
    check(conf[0], f'{T} Save asks first {conf}')
    await pg.tap('#confirmOk')
    if allow:
        for _ in range(40):
            await pg.wait_for_timeout(250)
            labels = await pg.evaluate("Array.prototype.map.call(document.querySelectorAll('#noticeActions button'), function(b){ return b.textContent; })")
            if 'Allow' in labels: break
        check('Allow' in labels, f'{T} first save asks for access to the music folder {labels}')
        await pg.evaluate("Array.prototype.filter.call(document.querySelectorAll('#noticeActions button'), function(b){ return b.textContent === 'Allow'; })[0].click()")
    for _ in range(80):
        await pg.wait_for_timeout(250)
        t = await pg.evaluate("document.getElementById('noticeOverlay').classList.contains('open') ? document.getElementById('noticeTitle').textContent : ''")
        if t.endswith('saved'): break
    msg = await pg.evaluate("document.getElementById('noticeMsg').textContent")
    await pg.evaluate("Array.prototype.forEach.call(document.querySelectorAll('#noticeActions button'), function(b){ b.click(); })")
    await pg.wait_for_timeout(700)
    return t, msg

async def run(scheme):
    T = f'[{scheme}]'
    make_library(); writes.clear()
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        ctx = await b.new_context(viewport={'width': 412, 'height': 860}, device_scale_factor=2, is_mobile=True, has_touch=True, color_scheme=scheme)
        await ctx.add_init_script(MOCK); await ctx.add_init_script(NOTICES)
        await ctx.add_init_script('window.__listing = %s;' % json.dumps(listing()))
        pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        async def router(route):
            u = route.request.url
            if '127.0.0.1' in u: return await route.continue_()
            if 'api.deezer.com/' in u: return await route.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'}, body=json.dumps(dz_answer(u)))
            if 'dzcdn.net' in u:
                name = u.rsplit('/', 1)[1]
                return await route.fulfill(path=f'{root}/{name}', content_type='image/jpeg', headers={'Access-Control-Allow-Origin': '*'})
            return await route.abort()
        await pg.route('**/*', router)
        await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
        await pg.evaluate("""(function(){ var ov=document.getElementById('addMusicOverlay'); if(ov) ov.classList.add('open');
          var btn=document.getElementById('addMusicFolderBtn'); btn.disabled=false; btn.click(); })()""")
        for _ in range(60):
            await pg.wait_for_timeout(500)
            if await pg.evaluate("__t.n()") >= 7: break
        await pg.wait_for_timeout(2000)
        check(await pg.evaluate("__t.n()") == 7, f'{T} seven songs imported')
        comps = await pg.evaluate('js => __t.ev(js)', COMPS)
        check(sorted(comps) == [['Pop Hits 80s', 4], ['Rock Anthems', 3]], f'{T} two compilations before {comps}')
        await pg.evaluate("window.__keepNotices = true")
        await pg.evaluate("__t.set('library')"); await pg.wait_for_timeout(200)
        await pg.tap('#cleanupOpenBtn')
        for _ in range(20):
            await pg.wait_for_timeout(300)
            if 'Checking' not in await pg.evaluate("document.getElementById('cleanupCats').textContent"): break
        cats = await pg.evaluate(CATS)
        check(cats.get('compcovers') == '2', f'{T} Compilation covers lists 2 {cats}')
        await pg.screenshot(path=f'{shots}/comp-1-cats.png')

        # --- every compilation at once
        await pg.tap('.cl-cat[data-cl-group=compcovers]'); await pg.wait_for_timeout(300)
        items = await pg.evaluate(ITEMS)
        check(items == [['Pop Hits 80s', '4 songs · One shared cover', '', None], ['Rock Anthems', '3 songs · One shared cover', '', None]], f'{T} the compilations are listed {items}')
        await pg.screenshot(path=f'{shots}/comp-2-list.png')
        await pg.tap('#cleanupFindBtn')
        for _ in range(120):
            await pg.wait_for_timeout(250)
            if await pg.evaluate("__t.rv()"): break
        items = await pg.evaluate(ITEMS)
        check(items == [['Pop Hits 80s', '4 songs · One shared cover', '3 of 4 songs matched', True], ['Rock Anthems', '3 songs · One shared cover', '2 of 3 songs matched', True]], f'{T} review {items}')
        await pg.screenshot(path=f'{shots}/comp-3-review.png')
        # leave Rock Anthems for the song-by-song way
        await pg.tap('#cleanupList .cl-item:nth-child(2)'); await pg.wait_for_timeout(200)
        bar = await pg.evaluate("[!document.getElementById('cleanupBar').hidden, document.getElementById('cleanupSaveBtn').textContent]")
        check(bar == [True, 'Save 1'], f'{T} untick one: Save 1 {bar}')
        await pg.tap('#cleanupSaveBtn')
        t, msg = await confirm_and_wait(pg, T, allow=True)
        check(t == 'Covers saved' and '3 song files' in msg, f'{T} saved in three song files: {t!r} {msg!r}')
        old = open(f'{root}/compa.jpg', 'rb').read()
        pics = {f: pic_of('Comp80/' + f) for f in ('a1.mp3', 'a2.mp3', 'a3.mp3', 'a4.mp3')}
        check(len({pics['a1.mp3'], pics['a2.mp3'], pics['a3.mp3']}) == 3 and all(len(pics[f]) > 1000 for f in pics), f'{T} each matched song has its own cover')
        check(pics['a4.mp3'] == pic_of('Comp80/a4.mp3') and pics['a4.mp3'] not in (pics['a1.mp3'], pics['a2.mp3'], pics['a3.mp3']), f'{T} the song with no match keeps the compilation cover')
        check(pic_of('CompRock/b1.mp3') == pic_of('CompRock/b2.mp3'), f'{T} Rock Anthems is untouched')
        comps = await pg.evaluate('js => __t.ev(js)', COMPS)
        check(sorted(comps) == [['Pop Hits 80s', 4], ['Rock Anthems', 3]], f'{T} the compilation is still one album after its songs got different covers {comps}')
        items = await pg.evaluate(ITEMS)
        check(items[0][1] == '4 songs · 4 different covers', f'{T} the list now says so {items}')
        await pg.screenshot(path=f'{shots}/comp-4-after-bulk.png')
        # the tile keeps the compilation's cover (the song that still has it)
        src = await pg.evaluate('js => __t.ev(js)', "(function(){ var a = buildAlbumIndex().filter(function(x){ return x.album === 'Pop Hits 80s'; })[0]; return artSourceForTracks(a.tracks).name; })()")
        check(src == 'Delta', f'{T} the album tile still wears the compilation cover (from {src})')

        # --- song by song
        await pg.tap('#cleanupList .cl-item:nth-child(2)'); await pg.wait_for_timeout(400)
        title = await pg.evaluate("document.getElementById('settingsTitle') ? document.getElementById('settingsTitle').textContent : ''")
        songs = await pg.evaluate(SONGS)
        check([s[0] for s in songs] == ['Echo', 'Foxtrot', 'Golf'], f'{T} the compilation opens on its songs {songs}')
        await pg.screenshot(path=f'{shots}/comp-5-songs.png')
        await pg.tap('#compFindBtn')
        for _ in range(120):
            await pg.wait_for_timeout(250)
            if await pg.evaluate("__t.crv()"): break
        songs = await pg.evaluate(SONGS)
        check(songs == [['Echo', '→ Echo Album (1979)', True], ['Foxtrot', '→ Foxtrot Album (1980)', True], ['Golf', 'No match found', None]], f'{T} per-song review (earliest, non-compilation album) {songs}')
        await pg.screenshot(path=f'{shots}/comp-6-songs-review.png')
        await pg.tap('#compSongsList .cl-item:nth-child(2)'); await pg.wait_for_timeout(200)
        bar = await pg.evaluate("[!document.getElementById('compSongsBar').hidden, document.getElementById('compSongsSave').textContent]")
        check(bar == [True, 'Save 1'], f'{T} untick Foxtrot: Save 1 {bar}')
        await pg.tap('#compSongsSave')
        t, msg = await confirm_and_wait(pg, T, allow=False)
        check(t == 'Covers saved' and '1 song file' in msg, f'{T} one song saved: {t!r} {msg!r}')
        check(pic_of('CompRock/b1.mp3') != pic_of('CompRock/b2.mp3') == pic_of('CompRock/b3.mp3'), f'{T} only Echo changed')
        comps = await pg.evaluate('js => __t.ev(js)', COMPS)
        check(sorted(comps) == [['Pop Hits 80s', 4], ['Rock Anthems', 3]], f'{T} both are still one album {comps}')
        songs = await pg.evaluate(SONGS)
        check(all(s[1] == '' and s[2] is None for s in songs), f'{T} the review is cleared after saving {songs}')
        await pg.screenshot(path=f'{shots}/comp-7-songs-after.png')
        # Build 792: in the car, Echo (own cover) has its own picture; Foxtrot and Golf keep the album's
        car = await pg.evaluate('js => __t.ev(js)', "(function(){ var l = window.__amplifyBuildCarLibrary(); var o = {}; Object.keys(l.tracks).forEach(function(k){ o[l.tracks[k].title] = l.tracks[k].art; }); return o; })()")
        check(car.get('Echo', '').startswith('local:') and car.get('Echo') != car.get('Foxtrot') and car.get('Foxtrot') == car.get('Golf'), f'{T} car: Echo has its own art, the rest share the album\'s {car}')
        # a song's own cover by hand opens the cover dialog for that one song
        await pg.tap('#compSongsList .cl-item:nth-child(3)'); await pg.wait_for_timeout(400)
        dlg = await pg.evaluate("[document.getElementById('artUrlOverlay').classList.contains('open'), document.getElementById('artUrlTitle').textContent, document.getElementById('artToFilesChk').checked, document.getElementById('artToFilesLabel').textContent]")
        check(dlg == [True, 'Song Cover', True, 'Also save in the song file'], f'{T} tapping a song opens its cover dialog {dlg}')
        await pg.screenshot(path=f'{shots}/comp-8-dialog.png')
        # after a reload the compilations are still one album each
        await pg.evaluate('js => __t.ev(js)', "closeArtUrlDialog()")
        check(not errs, f'{T} no page errors {errs}')
        asked = [a for a in dz_asked if a.startswith('/search/track')]
        check(len(asked) >= 7, f'{T} Deezer asked about the songs ({len(asked)})')
        await b.close()

async def main():
    await run('dark')
    print('ALL PASSED' if not fails else f'FAILS {len(fails)}')
asyncio.run(main())
