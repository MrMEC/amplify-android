"""Build 781: search on a phone held upright = scope control + Filter sheet + one ranked list (option B).
OLD: Search revised (build 117): tapping the box opens the results page at once, results update
as letters are typed (directories asked once typing pauses), a Top Results tab leads with the
closest matches of every kind (artists, songs, albums, playlists, stations, TV channels,
podcasts), Channels and Playlists tabs, recent searches on an empty box, Back returns to the
same results without searching again, and a pasted link offers to play it.
Run: python3 tests/test_search_live.py (screenshots in /tmp/claude-0/t/shots)"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__))); from notice_auto import AUTO_NOTICE
import asyncio, os, json, threading, http.server, functools, shutil, subprocess
from playwright.async_api import async_playwright

PORT = 8813
root = '/tmp/claude-0/t/srv_scope'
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
          T = f'[{theme}]'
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
            s.archive=[1,2,3,4,5,6,7,8,9].map(function(i){return {id:'ia'+i,title:'Ray Charles Live in Concert 19'+(70+i),creator:'Ray Charles',mediatype:'movies',year:'19'+(70+i)};});
            s.archivePending=false; s.archiveTotal=82;
            s.musicVideos=[1,2].map(function(i){return {src:'yt',name:'Raye - Escapism '+i,v:{id:'mv'+i,title:'Raye - Escapism '+i,artist:'Raye',still:''}};});
            __t.apply(); })()""")
          await pg.wait_for_timeout(600)
          ROWS = "Array.from(document.querySelectorAll('#stationsGrid > .top-result-row')).map(function(r){ var tg=r.querySelector('.top-result-tag'); return [r.dataset.kind || 'x', (r.querySelector('.song-row-title, .tile-name')||{}).textContent, tg ? tg.textContent : '']; })"
          info = await pg.evaluate("""(()=>{ var tabs=document.querySelector('#searchTabs .search-cat-tabs'), rows=Array.from(document.querySelectorAll('#stationsGrid > .top-result-row')); var arts=rows.map(function(r){ var a=r.querySelector('.tile-art'), b=a.getBoundingClientRect(); return Math.round(b.width)+'x'+Math.round(b.height)+'@'+Math.round(b.left); }); var uniq=arts.filter(function(v,i){return arts.indexOf(v)===i;}); return { tabs: tabs ? Array.from(tabs.querySelectorAll('.home-tab')).length : 0, scrolls: tabs ? tabs.scrollWidth > tabs.clientWidth : false, ov: tabs ? getComputedStyle(tabs).overflowX : '', seg: !!document.querySelector('.search-seg'), tags: document.querySelectorAll('.top-result-tag').length, uniq: uniq, first: tabs.querySelector('.home-tab').getBoundingClientRect().left - tabs.getBoundingClientRect().left, meta: (document.querySelector('.search-scope-meta')||{}).textContent }; })()""")
          check(info['tabs'] >= 6 and info['scrolls'] and info['ov'] in ('auto', 'scroll') and not info['seg'], f'{T} horizontally scrolling category tabs {info}')
          check(info['first'] >= 0, f'{T} first tab not clipped {info["first"]}')
          check(info['tags'] == 0, f'{T} no source labels on rows')
          check(len(info['uniq']) == 1, f'{T} every cover the same size and left edge {info["uniq"]}')
          check((info['meta'] or '').endswith('best matches first'), f'{T} count line {info["meta"]}')
          await pg.screenshot(path=f'{shots}/scope-{theme}-everything.png')
          await pg.evaluate("document.querySelector('#searchTabs .search-cat-tabs .home-tab[data-group=archive]').click()"); await pg.wait_for_timeout(500)
          st = await pg.evaluate("[__t.ss().tab, document.querySelectorAll('#stationsGrid .top-result-row, #stationsGrid .video-result-row').length > 0]")
          check(st[0] == 'archive', f'{T} category tab opens that category {st}')
          await pg.screenshot(path=f'{shots}/scope-{theme}-archive.png')
          await pg.evaluate("document.querySelector('#searchTabs .search-cat-tabs .home-tab[data-group=top]').click()"); await pg.wait_for_timeout(500)
          # filter sheet
          await pg.tap('.search-filter-btn'); await pg.wait_for_timeout(400)
          sh = await pg.evaluate("""(()=>{ var o=document.getElementById('searchFilterOverlay'); return { open:o.classList.contains('open'), opts:Array.from(o.querySelectorAll('.search-filter-opt')).map(function(b){ return [b.querySelector('.search-filter-lb').textContent, b.querySelector('.search-filter-n').textContent, b.classList.contains('on')]; }), done:document.getElementById('searchFilterDone').textContent }; })()""")
          check(sh['open'] and len(sh['opts']) >= 6 and all(o[2] for o in sh['opts']), f'{T} sheet lists the types, all on {sh}')
          await pg.screenshot(path=f'{shots}/scope-{theme}-sheet.png')
          await pg.tap('.search-filter-opt[data-type=songs]'); await pg.wait_for_timeout(500)
          st = await pg.evaluate("[document.querySelector('.search-filter-opt[data-type=songs]').classList.contains('on'), document.querySelectorAll('.search-filter-opt.on').length, document.getElementById('searchFilterDone').textContent, __t.ss().tab]")
          check(st[0] and st[1] == 1 and st[3] == 'songs', f'{T} one tap picks just that type {st}')
          await pg.tap('.search-filter-opt[data-type=artists]'); await pg.wait_for_timeout(500)
          st = await pg.evaluate("[document.querySelectorAll('.search-filter-opt.on').length, __t.ss().tab, document.querySelector('.search-filter-badge') && document.querySelector('.search-filter-badge').textContent]")
          check(st[0] == 2 and st[1] == 'top' and st[2] == '2', f'{T} a second tap adds it: ranked list, badge 2 {st}')
          await pg.tap('#searchFilterDone'); await pg.wait_for_timeout(300)
          rows = await pg.evaluate(ROWS)
          check(rows and all(r[0] in ('songs', 'artists') for r in rows), f'{T} only songs and artists now {[r[0] for r in rows]}')
          await pg.screenshot(path=f'{shots}/scope-{theme}-filtered.png')
          # a type with more than the list shows gets an All N line
          await pg.evaluate("document.querySelector('.search-filter-btn').click()"); await pg.wait_for_timeout(300)
          await pg.tap('#searchFilterAll'); await pg.wait_for_timeout(500)
          sa = await pg.evaluate("Array.from(document.querySelectorAll('#stationsGrid .search-seeall')).map(function(b){ return b.textContent; })")
          check(any('archive' in x.lower() for x in sa), f'{T} All N lines under the list {sa}')
          await pg.evaluate("document.getElementById('searchFilterDone').click()")
          await pg.tap('#stationsGrid .search-seeall'); await pg.wait_for_timeout(500)
          st = await pg.evaluate("[__t.ss().tab, document.querySelector('.search-filter-badge') && document.querySelector('.search-filter-badge').textContent]")
          check(st[0] != 'top' and st[1] == '1', f'{T} an All N line opens just that type {st}')
          await pg.screenshot(path=f'{shots}/scope-{theme}-onetype.png')
          check(not errs, f'{T} no page errors {errs[:2]}')
          await ctx.close()
        # landscape keeps the tabs
        ctx = await b.new_context(viewport={'width': 812, 'height': 375}, is_mobile=True, has_touch=True)
        await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
        pg = await ctx.new_page(); await pg.route('**/*', route)
        await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2000)
        await pg.evaluate("document.querySelector('.mobile-nav-btn[data-nav=search]') && document.querySelector('.mobile-nav-btn[data-nav=search]').click()"); await pg.wait_for_timeout(400)
        await pg.fill('#searchSheetInput', 'ray') if await pg.query_selector('#searchSheetInput') else None
        await pg.wait_for_timeout(1500)
        ls = await pg.evaluate("(()=>{ var t=document.querySelector('#searchTabs .home-tab'), sc=document.querySelector('#searchTabs .search-scope'); return [t ? getComputedStyle(t).display : null, sc ? getComputedStyle(sc).display : null]; })()")
        check(ls[0] not in (None, 'none') and ls[1] == 'none', f'landscape keeps the row of tabs {ls}')
        await b.close()
    print('ALL PASSED' if not fails else 'FAILS %d' % len(fails))
asyncio.run(main())
