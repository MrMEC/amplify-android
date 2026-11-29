"""Search revised (build 117): tapping the box opens the results page at once, results update
as letters are typed (directories asked once typing pauses), a Top Results tab leads with the
closest matches of every kind (artists, songs, albums, playlists, stations, TV channels,
podcasts), Channels and Playlists tabs, recent searches on an empty box, Back returns to the
same results without searching again, and a pasted link offers to play it.
Run: python3 tests/test_search_live.py (screenshots in /tmp/claude-0/t/shots)"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__))); from notice_auto import AUTO_NOTICE
import asyncio, os, json, threading, http.server, functools, shutil, subprocess
from playwright.async_api import async_playwright

PORT = 8812
root = '/tmp/claude-0/t/srv_radio'
shots = '/tmp/claude-0/t/shots'
os.makedirs(shots, exist_ok=True)
shutil.rmtree(root, ignore_errors=True)
os.makedirs(root)
HOOK = (open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'radio_hook.js')).read() + '\n'
        "window.videoChannelsAdd = function(c){ addVideoChannel(c); };"
        "window.__t = { tracks: function(){ return libraryTracks.map(function(t){ return t.name; }); },"
        " mk: function(){ stationPlaylists.push({ id: 'pl_mix', label: 'Mix', stations: [{ stationuuid: 'st-1', name: 'Radio One', url: 'http://radio.example/one', urlToResolve: 'http://radio.example/one', favicon: '' }] });"
        "   stationPlaylists.push({ id: 'pl_empty', label: 'Empty', stations: [] }); saveStationPlaylists(); renderStationPlaylistList(); },"
        " pl: function(label){ var p = stationPlaylists.filter(function(x){ return x.label === label; })[0]; return p ? p.stations.map(function(s){ return s.name; }) : null; },"
        " stored: function(label){ var p = JSON.parse(localStorage.getItem('radioPlayerStationPlaylists')).filter(function(x){ return x.label === label; })[0]; return p ? p.stations.map(function(s){ return s.name; }) : null; },"
        " openAlbum: function(a){ var al = buildAlbumIndex().filter(function(x){ return x.album === a; })[0]; openAlbumPage(al.key, null); },"
        " ss: function(){ return searchState; }, apply: function(){ applySearchResults(); },"
        " status: function(){ var e = document.getElementById('statusLine') || document.querySelector('.status-line'); return e ? e.textContent : ''; } };\n")
_src = open(os.path.join(os.path.dirname(__file__), '..', 'www', 'index.html')).read()
_mark = '  var coverFlow = null;\n'
assert _src.count(_mark) == 1
open(root + '/index.html', 'w').write(_src.replace(_mark, _mark + HOOK))

M = root + '/Music'
os.makedirs(M, exist_ok=True)
SONGS = [('Purple Rain','Prince','Purple Rain',1),('Kiss','Prince','Parade',2),('Raspberry Beret','Prince','Around the World in a Day',3),('1999','Prince','1999',4),
 ('Billie Jean','Michael Jackson','Thriller',1),('Beat It','Michael Jackson','Thriller',2),('Thriller','Michael Jackson','Thriller',3),
 ('Like a Prayer','Madonna','Like a Prayer',1),('Vogue','Madonna','Erotica',2),('Holiday','Madonna','Madonna',3),
 ('Take Five','Dave Brubeck','Time Out',1)]
for i, (t, a, al, n) in enumerate(SONGS):
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi', '-i', f'sine=frequency={300 + i * 60}:duration=3',
                    '-c:a', 'libmp3lame', '-b:a', '32k', '-metadata', f'title={t}', '-metadata', f'artist={a}',
                    '-metadata', f'album={al}', '-metadata', f'track={n}', f'{M}/{i + 1:02d}.mp3'], check=True)


class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
H = functools.partial(Q, directory=root)
srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
files = [{'uri': f'http://127.0.0.1:{PORT}/Music/{f}', 'name': f, 'relPath': f'Music/{f}', 'type': 'audio/mpeg',
          'size': os.path.getsize(f'{M}/{f}'), 'lastModified': 1700000000000} for f in sorted(os.listdir(M))]
MOCK = """
(function(){
 var picked = %s, listeners = {};
 var impl = {
   pickMusicFolder: function(){ return Promise.resolve({folder:'Music', files:picked, truncated:false}); },
   setCarCatalog: function(a){ window.__cat = JSON.parse(a.json); return Promise.resolve({}); },
   addListener: function(n, f){ (listeners[n] = listeners[n] || []).push(f); return Promise.resolve({remove:function(){}}); }
 };
 var P = new Proxy({}, {get:function(t,k){
   if(k==='then') return undefined;
   if(k==='setCarLibraryPart') return undefined;
   if(impl[k]) return impl[k];
   return function(){ return Promise.resolve({}); };
 }});
 window.Capacitor = { isNativePlatform:function(){return true;}, getPlatform:function(){return 'android';},
   registerPlugin:function(){ return P; }, Plugins:{AmplifyPlayer:P}, convertFileSrc:function(u){return u;} };
})();
""" % json.dumps(files)


from urllib.parse import urlparse, parse_qs
fails = []
def check(cond, msg):
    print(('PASS ' if cond else 'FAIL ') + msg)
    if not cond: fails.append(msg)
IA_DOCS = [{'identifier':'prince-parade','title':'Parade','creator':'Prince','downloads':900,'mediatype':'audio'},
           {'identifier':'prince-tribute','title':'Classic Orchestra Plays Prince','creator':'Prince','downloads':800,'mediatype':'audio'}]
async def route(r):
    u = r.request.url
    if '127.0.0.1' in u: return await r.continue_()
    if 'api.deezer.com/search/artist' in u:
        return await r.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin':'*'}, body=json.dumps({'data':[{'id':7,'name':'Prince'}]}))
    if 'api.deezer.com/artist/7/related' in u:
        return await r.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin':'*'}, body=json.dumps({'data':[{'name':'Michael Jackson'},{'name':'Madonna'},{'name':'Rick James'}]}))
    if 'archive.org/advancedsearch' in u:
        return await r.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin':'*'}, body=json.dumps({'response':{'numFound':2,'docs':IA_DOCS}}))
    if 'archive.org/metadata/' in u:
        ident = u.split('/metadata/')[1].split('?')[0]
        files=[{'name':'%02d Song %d.mp3'%(i,i),'format':'VBR MP3','title':'Song %d'%i,'track':str(i),'length':'200','size':'4000000'} for i in range(1,8)]
        return await r.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin':'*'}, body=json.dumps({'files':files,'metadata':{'title':ident,'creator':'Prince'}}))
    return await r.abort()

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        ctx = await b.new_context(viewport={'width': 390, 'height': 780}, device_scale_factor=2, is_mobile=True, has_touch=True)
        await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
        pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.route('**/*', route)
        await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
        await pg.evaluate("""(function(){ var ov=document.getElementById('addMusicOverlay'); if(ov) ov.classList.add('open');
            var btn=document.getElementById('addMusicFolderBtn'); btn.disabled=false; btn.click(); })()""")
        for _ in range(80):
            await pg.wait_for_timeout(500)
            if len(await pg.evaluate('__t.tracks()')) >= 11: break
        await pg.evaluate("document.getElementById('addMusicOverlay') && document.getElementById('addMusicOverlay').classList.remove('open')")
        # Library > Songs, open a song's menu
        await pg.evaluate("document.querySelector('.mobile-nav-btn[data-nav=library]').click()"); await pg.wait_for_timeout(500)
        await pg.evaluate("(function(){ var b=Array.from(document.querySelectorAll('button,.tile,.row-item')).filter(function(e){return /^Songs/i.test((e.textContent||'').trim());})[0]; if(b) b.click(); })()"); await pg.wait_for_timeout(800)
        await pg.screenshot(path=f'{shots}/radio-songs.png')
        btn = pg.locator('.song-row .row-more-btn').first
        await btn.click(); await pg.wait_for_timeout(300)
        vis = await pg.evaluate("getComputedStyle(document.getElementById('rowMenuRadio')).display")
        check(vis != 'none', 'row menu shows Start Radio (display=%s)' % vis)
        await pg.screenshot(path=f'{shots}/radio-menu.png')
        await pg.evaluate('__r.stub()')
        await pg.evaluate("document.getElementById('rowMenuRadio').click()")
        await pg.wait_for_timeout(1500)
        c = await pg.evaluate('__r.ctx()'); print('ctx', c)
        check(bool(c) and c['kind'] == 'similar', 'radio is the queue')
        q = await pg.evaluate('__r.q()'); print('queue', q[:14])
        artists = set(x.split(' | ')[0] for x in q)
        check(len(artists) >= 2, 'queue has several artists: %s' % sorted(artists))
        await pg.wait_for_timeout(6000)
        q2 = await pg.evaluate('__r.q()'); ia = [x for x in q2 if '[IA]' in x]
        print('after archive', len(q2), 'IA:', ia[:6])
        check(len(ia) >= 1, 'archive.org songs mixed in (%d)' % len(ia))
        check(not any('Orchestra' in x for x in q2), 'no tribute album songs')
        print('saved', await pg.evaluate('__r.saved()'))
        check(len(await pg.evaluate('__r.saved()')) == 1, 'radio kept for the car')
        # never runs out
        for i in range(40):
            await pg.evaluate("__r.step()"); await pg.wait_for_timeout(120)
            if i in (0,5,6,7,8,12,30): print('step', i, await pg.evaluate('__r.ctx()'))
        c2 = await pg.evaluate('__r.ctx()'); print('after 40 skips', c2)
        check(c2['len'] > c2['idx'] + 1, 'queue still has songs ahead after 40 skips')
        nv = await pg.evaluate('__r.seedable()')
        check(nv == [True, True, True], 'archive and library songs can start a radio, Now Playing item exists %s' % nv)
        pr = await pg.evaluate('__r.pop()'); print('popular', pr)
        check(pr['same'] == [True, False, False], 'album matching: %s' % pr['same'])
        check('Purple Rain / Purple Rain' in pr['list'], 'Popular picks the song on its own album')
        check(any(x.startswith('When Doves Cry / Purple Rain') and 'IA' in x for x in pr['list']) and not any('Orchestra' in x or 'Birthday' in x for x in pr['list']), 'Popular takes the archive copy from the right album only')
        # car catalog
        await pg.wait_for_timeout(4500)
        cat = await pg.evaluate("window.__cat ? { mixes: window.__cat.mixes, radioLists: Object.keys(window.__cat.lists).filter(function(k){return k.indexOf('mix:radio:')===0;}).map(function(k){ var l = window.__cat.lists[k]; return [k, l.length, l.filter(function(x){return x.t==='song';}).length, l.filter(function(x){return x.t==='episode';}).length]; }) } : null")
        print('catalog', cat)
        check(bool(cat) and any(m['id'].startswith('mix:radio:') for m in cat['mixes']), 'car catalog carries the radio')
        check(bool(cat) and any(r[2] > 0 and r[3] > 0 for r in cat['radioLists']), 'car radio has library songs and archive songs')
        print('errors', errs[:4])
        await b.close()
asyncio.run(main())
if fails: print('FAILS', fails)
