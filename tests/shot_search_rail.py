"""Search revised (build 117): tapping the box opens the results page at once, results update
as letters are typed (directories asked once typing pauses), a Top Results tab leads with the
closest matches of every kind (artists, songs, albums, playlists, stations, TV channels,
podcasts), Channels and Playlists tabs, recent searches on an empty box, Back returns to the
same results without searching again, and a pasted link offers to play it.
Run: python3 tests/test_search_live.py (screenshots in /tmp/claude-0/t/shots)"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__))); from notice_auto import AUTO_NOTICE
import asyncio, os, json, threading, http.server, functools, shutil, subprocess
from playwright.async_api import async_playwright

PORT = 8811
root = '/tmp/claude-0/t/srv_rail'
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
          await pg.evaluate("""(function(){ var s=__t.ss();
            s.archive=[1,2,3,4].map(function(i){return {id:'ia'+i,title:'Ray Charles Live in Concert 19'+(70+i),creator:'Ray Charles',mediatype:'movies',year:'19'+(70+i)};});
            s.archivePending=false; s.archiveTotal=82;
            s.musicVideos=[1,2].map(function(i){return {path:'/v'+i,title:'Raye - Escapism '+i,name:'Raye - Escapism '+i,artist:'Raye',id:'mv'+i};});
            __t.apply(); })()""")
          await pg.wait_for_timeout(600)
          info = await pg.evaluate("""(()=>{ var t=document.getElementById('searchTabs'), r=t.getBoundingClientRect(), g=document.getElementById('stationsGrid').getBoundingClientRect(), n=document.getElementById('mobileNav').getBoundingClientRect();
            return { tabs: Array.from(t.querySelectorAll('.home-tab')).map(function(b){return b.textContent;}), rail:[r.left,r.top,r.width,r.height], navTop:n.top, gridLeft:g.left, scrollH:t.scrollHeight, clientH:t.clientHeight, bodyCls: document.body.className }; })()""")
          print(theme, json.dumps(info))
          print('edges', await pg.evaluate("""(()=>{ var W=innerWidth, o={}; function mx(sel){ var m=0; document.querySelectorAll(sel).forEach(function(e){ var r=e.getBoundingClientRect(); if(r.width) m=Math.max(m,r.right); }); return m? Math.round((W-m)*10)/10 : null; }
            o.W=W; o.grid=mx('#stationsGrid'); o.rows=mx('#stationsGrid > .song-row'); o.kebab=mx('#stationsGrid .row-more-btn'); o.chev=mx('#stationsGrid .top-result-chev');
            var t=document.querySelector('#searchTabs .home-tab .st-lb'); o.railTextLeft=Math.round(t.getBoundingClientRect().left*10)/10; return o; })()"""))
          print('tops', await pg.evaluate("""(()=>{ var t=document.querySelector('#searchTabs .home-tab'), r=t.getBoundingClientRect(), g=document.getElementById('stationsGrid'), k=Array.from(g.children).filter(function(e){return e.getBoundingClientRect().height>0;}).slice(0,3).map(function(e){var b=e.getBoundingClientRect(); return [e.className.slice(0,40), Math.round(b.top*10)/10, Math.round(b.height*10)/10];}); var cs=getComputedStyle(g); return {tab:[Math.round(r.top*10)/10, Math.round(r.height*10)/10], gridTop:Math.round(g.getBoundingClientRect().top*10)/10, padTop:cs.paddingTop, marginTop:cs.marginTop, kids:k}; })()"""))
          await pg.screenshot(path=f'{shots}/rail-{theme}-top.png')
          for tab in ('Songs', 'Stations', 'Archive', 'Podcasts'):
            await pg.evaluate("(function(t){ Array.from(document.querySelectorAll('#searchTabs .home-tab')).filter(function(b){ return b.textContent.indexOf(t)===0; })[0].click(); })('%s')" % tab); await pg.wait_for_timeout(500)
            if tab == 'Songs':
              print('song row tops', await pg.evaluate("Array.from(document.querySelectorAll('#stationsGrid > .song-row')).map(function(r){var b=r.getBoundingClientRect();return [Math.round(b.top),Math.round(b.height)];})"), 'grid gap', await pg.evaluate("getComputedStyle(document.getElementById('stationsGrid')).rowGap"))
            print('top@'+tab, await pg.evaluate("(()=>{var g=document.getElementById('stationsGrid'),k=Array.from(g.children).filter(function(e){return e.getBoundingClientRect().height>0;})[0];return [Math.round(document.querySelector('#searchTabs .home-tab').getBoundingClientRect().top), k&&Math.round(k.getBoundingClientRect().top*10)/10, k&&k.className.slice(0,30)];})()"))
            await pg.screenshot(path=f'{shots}/rail-{theme}-{tab.lower()}.png')
          print('errors', errs[:3])
          await ctx.close()
        await b.close()
asyncio.run(main())
