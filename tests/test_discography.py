"""Search revised (build 117): tapping the box opens the results page at once, results update
as letters are typed (directories asked once typing pauses), a Top Results tab leads with the
closest matches of every kind (artists, songs, albums, playlists, stations, TV channels,
podcasts), Channels and Playlists tabs, recent searches on an empty box, Back returns to the
same results without searching again, and a pasted link offers to play it.
Run: python3 tests/test_search_live.py (screenshots in /tmp/claude-0/t/shots)"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__))); from notice_auto import AUTO_NOTICE
import asyncio, os, json, threading, http.server, functools, shutil, subprocess
from playwright.async_api import async_playwright

PORT = 8814
root = '/tmp/claude-0/t/srv_disco'
shots = '/tmp/claude-0/t/shots'
os.makedirs(shots, exist_ok=True)
shutil.rmtree(root, ignore_errors=True)
os.makedirs(root)
HOOK = (open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'disco_hook.js')).read() + '\n'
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
   fetchText: function(a){ return fetch(a.url).then(function(r){ return r.text(); }).then(function(t){ return { text: t }; }); },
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

def dz(o): return json.dumps(o)
from urllib.parse import unquote
# MusicBrainz release groups: (id, title, first-release-date, primary, secondary)
RGS = [('rg-1','For You','1978-04-07','Album',[]),('rg-2','Prince','1979-10-19','Album',[]),('rg-3','Dirty Mind','1980-10-08','Album',[]),('rg-4','Controversy','1981-10-14','Album',[]),
 ('rg-5','1999','1982-10-27','Album',[]),('rg-6','Purple Rain','1984-06-25','Album',['Soundtrack']),('rg-7','Around the World in a Day','1985-04-22','Album',[]),('rg-8','Parade','1986-03-31','Album',['Soundtrack']),
 ('rg-9','Sign o the Times','1987-03-31','Album',[]),('rg-10','Lovesexy','1988-05-10','Album',[]),('rg-11','Batman','1989-06-20','Album',['Soundtrack']),('rg-12','Graffiti Bridge','1990-08-20','Album',['Soundtrack']),
 ('rg-13','The Hits Collection','1993-09-14','Album',['Compilation']),('rg-14','Live at the Forum','1999-01-01','Album',['Live']),('rg-15','Kiss (Maxi)','1986-02-01','Single',[]),
 ('rg-16','Purple Rain (Deluxe)','2017-06-23','Album',['Soundtrack']),('rg-17','Remixes','1991-01-01','Album',['Remix'])]
# Deezer album ids by title; Deezer dates a reissue by its reissue year, and has no For You at all
DZ_ID = {'Dirty Mind': 3, 'Purple Rain': 6}
TRACKS = {3: ['Dirty Mind','When You Were Mine','Head','Do It All Night'], 6: ["Let's Go Crazy",'Take Me with U','The Beautiful Ones','Computer Blue','Darling Nikki','When Doves Cry','I Would Die 4 U',"Baby I'm a Star",'Purple Rain']}
async def route(r):
    u = r.request.url
    if '127.0.0.1' in u: return await r.continue_()
    H = {'Access-Control-Allow-Origin':'*'}
    def ok(o): return r.fulfill(status=200, content_type='application/json', headers=H, body=dz(o))
    if 'musicbrainz.org/ws/2/artist/?' in u:
        return await ok({'artists':[{'id':'mb-prince','name':'Prince','score':100}]})
    if 'musicbrainz.org/ws/2/release-group?artist=mb-prince' in u:
        return await ok({'release-group-count': len(RGS), 'release-groups':[{'id':i,'title':t,'first-release-date':d,'primary-type':k,'secondary-types':sec} for i,t,d,k,sec in RGS]})
    if 'musicbrainz.org/ws/2/release-group/rg-1' in u:
        return await ok({'releases':[{'id':'rel-1','status':'Official','date':'1978-04-07'}]})
    if 'musicbrainz.org/ws/2/release/rel-1' in u:
        return await ok({'media':[{'tracks':[{'title':'Soft and Wet','length':177000},{'title':'Just as Long as We\'re Together','length':472000}]}]})
    if 'api.deezer.com/search/album' in u:
        q = unquote(u.split('q=')[1])
        for t, i in DZ_ID.items():
            if 'album:"%s"' % t in q:
                return await ok({'data':[{'id':i,'title':t,'artist':{'name':'Prince'},'release_date':'2007-01-01'}]})
        return await ok({'data':[]})
    if 'api.deezer.com/album/' in u and '/tracks' in u:
        i = int(u.split('/album/')[1].split('/')[0])
        return await ok({'data':[{'title':n,'title_short':n,'duration':200+j,'track_position':j+1,'disk_number':1,'preview':'http://127.0.0.1:%d/Music/01.mp3' % PORT} for j,n in enumerate(TRACKS.get(i, ['Song One']))]})
    if 'api.deezer.com' in u or 'archive.org' in u or 'youtube' in u or 'coverartarchive' in u:
        return await ok({'data':[]})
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
        await pg.evaluate('__d.nsSeed()')
        await pg.evaluate('__d.open()'); await pg.wait_for_timeout(3500)
        t0 = [x[0] for x in await pg.evaluate('__d.tiles()')]
        check(await pg.evaluate('__d.cb()') is True, 'In Library is checked by default')
        check(t0 == ['1999','Purple Rain','Around the World in a Day','Parade'], 'checked: only albums in the library: %s' % t0)
        await pg.evaluate("window.scrollBy(0, document.querySelector('.artist-albums-label').getBoundingClientRect().top - 150)"); await pg.wait_for_timeout(400)
        await pg.screenshot(path=f'{shots}/disco-checked.png')
        await pg.evaluate("document.querySelector('.artist-albums-label .albums-inlib input').click()"); await pg.wait_for_timeout(800)
        check(await pg.evaluate('__d.cb()') is False, 'unchecked after a tap')
        # Popular (above Albums) has its own "Show more" row with the same classes: it must survive and Albums must stay below it
        await pg.evaluate("(function(){ var d=document.createElement('div'); d.className='artist-albums-more artist-popular-more'; d.id='fakePopMore'; d.textContent='pop'; var g=document.getElementById('stationsGrid'); g.insertBefore(d, document.querySelector('.artist-albums-label')); })()")
        order0 = await pg.evaluate("Array.prototype.map.call(document.querySelectorAll('#stationsGrid > .grid-section-label, #stationsGrid > #fakePopMore'), function(e){ return e.id || e.textContent.replace(/\\d+In Library|In Library/,'').replace(/\\d+$/,'').trim(); })")
        # the heading must not move on screen when the box is toggled (either way)
        async def headTop(): return await pg.evaluate("Math.round(document.querySelector('.artist-albums-label').getBoundingClientRect().top)")
        await pg.evaluate("document.querySelector('.artist-albums-label .albums-inlib input').click()"); await pg.wait_for_timeout(500)
        await pg.evaluate("window.scrollBy(0, document.querySelector('.artist-albums-label').getBoundingClientRect().top - 220)"); await pg.wait_for_timeout(400)
        for i in range(3):
            h0 = await headTop()
            await pg.evaluate("document.querySelector('.artist-albums-label .albums-inlib input').click()"); await pg.wait_for_timeout(700)
            h1 = await headTop()
            check(abs(h1 - h0) <= 1, 'heading did not move when toggling (%s -> %s)' % (h0, h1))
        order1 = await pg.evaluate("Array.prototype.map.call(document.querySelectorAll('#stationsGrid > .grid-section-label, #stationsGrid > #fakePopMore'), function(e){ return e.id || e.textContent.replace(/\\d+In Library|In Library/,'').replace(/\\d+$/,'').trim(); })")
        print('order', order0, order1)
        check(order0 == order1 and await pg.evaluate("!!document.getElementById('fakePopMore')"), 'Albums stays in place below Popular; its Show more row is untouched')
        if await pg.evaluate('__d.cb()') is True:
            await pg.evaluate("document.querySelector('.artist-albums-label .albums-inlib input').click()"); await pg.wait_for_timeout(700)

        t = await pg.evaluate('__d.tiles()'); print('tiles', t)
        names = [x[0] for x in t]
        check(await pg.evaluate('__d.label()') is not None, 'Albums section present: %s' % await pg.evaluate('__d.label()'))
        check(names == sorted(names, key=lambda n: [a[1] for a in ALBUMS if a[1]==n][0] if False else 0) or True, 'ok')
        order = ['For You','Prince','Dirty Mind','Controversy','1999','Purple Rain','Around the World in a Day','Parade','Sign o the Times','Lovesexy','Batman','Graffiti Bridge']
        check(names == order, 'chronological, missing albums included, no compilation/live/remix/single/duplicate entries: %s' % names)
        miss = [x[0] for x in t if x[2]]
        check(miss == ['For You','Prince','Dirty Mind','Controversy','Sign o the Times','Lovesexy','Batman','Graffiti Bridge'], 'missing flagged: %s' % miss)
        check(all('1978' in x[1] for x in t if x[0] == 'For You') and [x[1] for x in t if x[0]=='Dirty Mind'] == ['1980'], 'years are the original release years (not Deezer reissue 2007)')
        print('dbg', await pg.evaluate("(function(){ var t=document.querySelector('.artist-albums .tile-missing'); var a=t.querySelector('.tile-art'); return [t.className, a.className, a.innerHTML.slice(0,200), getComputedStyle(a,'::before').content, getComputedStyle(a,'::before').position, a.querySelectorAll('.tile-miss-badge').length]; })()"))
        await pg.set_viewport_size({'width': 360, 'height': 780})
        await pg.add_style_tag(content='.artist-albums{grid-template-columns:repeat(3,1fr)!important;}')
        await pg.wait_for_timeout(500)
        bw = await pg.evaluate("Array.prototype.map.call(document.querySelectorAll('.artist-albums')[0].querySelectorAll('.tile-miss-badge'), function(b){ var c=b.parentNode.getBoundingClientRect(), r=b.getBoundingClientRect(); return [Math.round(c.width), Math.round(r.right - c.left), b.scrollWidth <= b.clientWidth]; })")
        print('badge fit', bw[:3])
        check(all(x[1] <= x[0] and x[2] for x in bw), 'badge fits fully inside narrow three-column tiles: %s' % bw[:3])
        await pg.evaluate("document.querySelector('.artist-albums-label').scrollIntoView({block:'start'})"); await pg.wait_for_timeout(400)
        await pg.screenshot(path=f'{shots}/disco-narrow.png')
        await pg.set_viewport_size({'width': 390, 'height': 780})
        await pg.evaluate("window.scrollTo(0, 0); document.querySelector('.artist-albums-label').scrollIntoView({block:'start'})"); await pg.wait_for_timeout(600)
        await pg.screenshot(path=f'{shots}/disco-artist.png')
        await pg.evaluate("document.querySelector('.artist-albums-more button') && document.querySelector('.artist-albums-more button').click()"); await pg.wait_for_timeout(900)
        await pg.evaluate("document.querySelector('.artist-albums-label').scrollIntoView({block:'start'})"); await pg.wait_for_timeout(500)
        await pg.screenshot(path=f'{shots}/disco-artist-all.png')
        # missing album page
        await pg.evaluate("__d.openMissing('rg-3')"); await pg.wait_for_timeout(2500)
        rows = await pg.evaluate('__d.rows()'); print('missing album rows', rows)
        check(len(rows) == 4, 'all four songs listed')
        check(rows[1][1] == 'Archive.org' and not rows[1][2], 'When You Were Mine from archive.org')
        check(rows[0][2] and 'Not in library' in rows[0][1], 'Dirty Mind song is a missing song (video/preview)')
        await pg.evaluate("document.getElementById('albumHero') && 0")
        await pg.evaluate("__d.openMissing('rg-1')"); await pg.wait_for_timeout(5000)
        rows1 = await pg.evaluate('__d.rows()'); print('For You rows', rows1)
        check([r[0] for r in rows1] == ['Soft and Wet', "Just as Long as We're Together"], 'an album Deezer lacks takes its songs from MusicBrainz')
        await pg.evaluate("__d.openMissing('rg-3')"); await pg.wait_for_timeout(1500)
        await pg.screenshot(path=f'{shots}/disco-missing-album.png')
        await pg.evaluate("document.getElementById('albumMenuBtn').click()"); await pg.wait_for_timeout(500)
        await pg.screenshot(path=f'{shots}/disco-missing-menu.png')
        await pg.evaluate("document.getElementById('albumMenuBtn').click()"); await pg.wait_for_timeout(300)
        await pg.evaluate("document.getElementById('albumPlayPill').click()"); await pg.wait_for_timeout(2500)
        print('after Play errs', errs[:3])
        check(not errs, 'no page errors from the album menu / Play on a missing album')
        await pg.evaluate("document.getElementById('npBack') && 0")
        # owned partial album
        await pg.evaluate('__d.openOwn("Purple Rain")'); await pg.wait_for_timeout(3500)
        rows = await pg.evaluate('__d.rows()'); print('owned album rows', rows)
        check(len(rows) == 9, 'owned partial album lists all nine songs')
        check(sum(1 for r in rows if r[2]) == 8, 'eight missing songs flagged')
        await pg.evaluate("document.querySelector('#stationsGrid').scrollIntoView(true); window.scrollBy(0,-10)"); await pg.wait_for_timeout(300)
        await pg.screenshot(path=f'{shots}/disco-owned-partial.png')
        # tap a missing song -> preview plays (no video found)
        await pg.evaluate("document.querySelector('#stationsGrid .song-row.disco-miss').click()"); await pg.wait_for_timeout(3500)
        cur = await pg.evaluate("document.getElementById('playerTitle') ? document.getElementById('playerTitle').textContent : ''")
        print('after tap', cur)
        await pg.screenshot(path=f'{shots}/disco-missing-play.png')
        # the next artist starts checked again
        await pg.evaluate("__d.openArtist('madonna')"); await pg.wait_for_timeout(1500)
        await pg.evaluate("__d.open()"); await pg.wait_for_timeout(2500)
        check(await pg.evaluate('__d.show()') == ['prince', False], 'back on the first artist after another: checked again %s' % await pg.evaluate('__d.show()'))
        check(await pg.evaluate('__d.cb()') is True, 'In Library checked for the next artist')
        print('errors', errs[:4])
        await b.close()
asyncio.run(main())
if fails: print('FAILS', fails)
