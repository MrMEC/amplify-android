"""Build 780: the search rail slides out and back over the results; results never move. (derived from shot_search_rail)
OLD: Search revised (build 117): tapping the box opens the results page at once, results update
as letters are typed (directories asked once typing pauses), a Top Results tab leads with the
closest matches of every kind (artists, songs, albums, playlists, stations, TV channels,
podcasts), Channels and Playlists tabs, recent searches on an empty box, Back returns to the
same results without searching again, and a pasted link offers to play it.
Run: python3 tests/test_search_live.py (screenshots in /tmp/claude-0/t/shots)"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__))); from notice_auto import AUTO_NOTICE
import asyncio, os, json, threading, http.server, functools, shutil, subprocess
from playwright.async_api import async_playwright

PORT = 8812
root = '/tmp/claude-0/t/srv_rail2'
shots = '/tmp/claude-0/t/shots'
os.makedirs(shots, exist_ok=True)
shutil.rmtree(root, ignore_errors=True)
os.makedirs(root)
HOOK = ("window.videoChannelsAdd = function(c){ addVideoChannel(c); };"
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
SONGS = [('Ray of Light', 'Madonna', 'Ray of Light', 1), ('Escapism', 'Raye', 'My 21st Century Blues', 1), ('Black Mascara', 'Raye', 'My 21st Century Blues', 2), ('Lone', 'Lee', 'Other', 1)]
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
calls = {'name': [], 'pod': []}
SEED = """localStorage.setItem('radioPlayerVideoChannels', JSON.stringify([{id:'link:raytv', name:'Ray TV News', url:'http://tv.example/ray.m3u8', logo:'', cats:['news'], catNames:['News'], src:'link'}]));
localStorage.setItem('radioPlayerStationPlaylists', JSON.stringify([{id:'pl_r', label:'Ray Mix', stations:[]}]));"""

async def route(r):
    u = r.request.url
    if '127.0.0.1' in u: return await r.continue_()
    q = parse_qs(urlparse(u).query)
    if 'radio-browser' in u and 'name' in q:
        word = q['name'][0]; calls['name'].append(word)
        return await r.fulfill(status=200, content_type='application/json', body=json.dumps(
            [{'name': '%s FM %d' % (word.title(), i), 'url_resolved': 'http://s/%s%d' % (word, i), 'stationuuid': '%s%d' % (word, i), 'favicon': '', 'tags': 'x', 'codec': 'MP3', 'country': 'UK'} for i in range(3)]))
    if 'itunes.apple.com/' in u and 'term' in q:
        cb = (q.get('callback') or [''])[0]; term = q['term'][0]; calls['pod'].append(term)
        body_ = json.dumps({'resultCount': 1, 'results': [{'wrapperType': 'track', 'kind': 'podcast', 'collectionId': 5, 'collectionName': term.title() + ' Talks', 'artistName': 'Pod Co', 'artworkUrl600': ''}]})
        return await r.fulfill(status=200, content_type='application/javascript', body=cb + '(' + body_ + ');')
    return await r.abort()


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        for theme in ('dark', 'light'):
          ctx = await b.new_context(viewport={'width': 327, 'height': 709}, device_scale_factor=3.3, is_mobile=True, has_touch=True, color_scheme=theme)
          await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
          await ctx.add_init_script("if(!sessionStorage.getItem('seeded')){ sessionStorage.setItem('seeded','1'); " + SEED + " }")
          pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
          await pg.route('**/*', route)
          await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
          await pg.evaluate("""(function(){ var ov=document.getElementById('addMusicOverlay'); if(ov) ov.classList.add('open');
            var btn=document.getElementById('addMusicFolderBtn'); btn.disabled=false; btn.click(); })()""")
          for _ in range(60):
            await pg.wait_for_timeout(500)
            if len(await pg.evaluate('__t.tracks()')) >= 4: break
          await pg.evaluate("document.getElementById('addMusicOverlay') && document.getElementById('addMusicOverlay').classList.remove('open')")
          await pg.evaluate("document.querySelector('.mobile-nav-btn[data-nav=search]').click()"); await pg.wait_for_timeout(400)
          await pg.tap('#searchSheetInput'); await pg.keyboard.type('ray', delay=40); await pg.wait_for_timeout(1500); await pg.evaluate("document.activeElement.blur()"); await pg.wait_for_timeout(500)
          await pg.evaluate("Array.from(document.querySelectorAll('#searchTabs .home-tab')).filter(function(b){ return b.textContent.indexOf('Songs')===0; })[0].click()"); await pg.wait_for_timeout(500)
          await pg.evaluate("setSearchRailOff(false)") if False else None
          # back to open for the first measurements
          await pg.evaluate("document.getElementById('searchRailToggle').click()"); await pg.wait_for_timeout(500)
          T = f'[{theme}]'
          M = """(()=>{ var r=document.getElementById('searchTabs').getBoundingClientRect(), t=document.getElementById('searchRailToggle').getBoundingClientRect(), row=document.querySelector('#stationsGrid > .song-row'), g=row.getBoundingClientRect(), art=row.querySelector('.song-row-art').getBoundingClientRect();
            return { railL: Math.round(r.left), railR: Math.round(r.right), railVis: getComputedStyle(document.getElementById('searchTabs')).visibility, togL: Math.round(t.left), togR: Math.round(t.right), togVis: getComputedStyle(document.getElementById('searchRailToggle')).display,
                     rowL: Math.round(g.left*10)/10, rowT: Math.round(g.top*10)/10, rowW: Math.round(g.width*10)/10, artL: Math.round(art.left*10)/10, cls: document.body.classList.contains('search-rail-off') }; })()"""
          op = await pg.evaluate(M)
          check(op['cls'] is False and op['railL'] == 0 and op['railR'] == 100 and op['togL'] == 100, f'{T} open: rail at the left edge, handle on its right edge {op}')
          await pg.screenshot(path=f'{shots}/railc-{theme}-open.png')
          await pg.tap('#searchRailToggle'); await pg.wait_for_timeout(600)
          cl = await pg.evaluate(M)
          check(cl['cls'] is True and cl['railR'] <= 0 and cl['railVis'] == 'hidden' and cl['togL'] == 0, f'{T} closed: rail gone, handle on the screen edge {cl}')
          check((cl['rowL'], cl['rowT'], cl['rowW']) == (op['rowL'], op['rowT'], op['rowW']), f'{T} the results did not move or resize when the rail slid {op["rowL"], op["rowT"], op["rowW"]} vs {cl["rowL"], cl["rowT"], cl["rowW"]}')
          check(op['artL'] < 100 and op['rowL'] < 20, f'{T} the results run under the open rail (cover art at x={op["artL"]})')
          await pg.screenshot(path=f'{shots}/railc-{theme}-closed.png')
          await pg.tap('#searchRailToggle'); await pg.wait_for_timeout(600)
          op2 = await pg.evaluate(M)
          check(op2['railL'] == 0 and (op2['rowL'], op2['rowT']) == (op['rowL'], op['rowT']), f'{T} slides back in, results still in place')
          # choosing a category slides it away
          await pg.tap('#searchTabs .home-tab:nth-child(2)'); await pg.wait_for_timeout(600)
          c3 = await pg.evaluate("document.body.classList.contains('search-rail-off')")
          check(c3 is True, f'{T} choosing a category slides the rail out of the way')
          await pg.tap('#searchRailToggle'); await pg.wait_for_timeout(500)
          await pg.reload(); await pg.wait_for_timeout(1500)
          check(await pg.evaluate("localStorage.getItem('amplifySearchRailOff')") == '', f'{T} open state remembered')
          check(not errs, f'{T} no page errors {errs[:2]}')
          await ctx.close()
        await b.close()
    print('ALL PASSED' if not fails else 'FAILS %d' % len(fails))
asyncio.run(main())
