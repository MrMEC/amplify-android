"""Build 831: the song / music video switch on Now Playing (harness of test_music_videos).
Run: python3 tests/test_np_mv_switch.py
--- harness: build 152: videos in the music folders (.mp4 with a picture, .avi, .mkv ...) are listed on their
artist's page under "Videos" -- by "Artist - Title" when that artist is in the library, else by
folder (named after the artist, or mostly their songs) -- and play as videos, one after another.
A sound-only .mp4 is still a song; an .mp4 video added as a song before is taken out of the songs.
Run: python3 tests/test_music_videos.py (screenshots in /tmp/claude-0/t/shots)"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__))); from notice_auto import AUTO_NOTICE
import asyncio, os, json, threading, http.server, functools, shutil, subprocess
from playwright.async_api import async_playwright

PORT = 8878
root = '/tmp/claude-0/t/srv_mvsw'
shots = '/tmp/claude-0/t/shots'
os.makedirs(shots, exist_ok=True)
shutil.rmtree(root, ignore_errors=True)
os.makedirs(root)
HOOK = ("window.__t = { mvPage: function(n){ pushView(); openMusicVideoArtist(artistMatchKey(n)); }, tracks: function(){ return libraryTracks.map(function(t){ return t.name + '|' + t.artist; }); },"
        " openArtist: function(n){ openArtistPage(artistMatchKey(n)); },"
        " q: function(){ return { list: playQueue.map(function(s){ return s.name; }), idx: queueIndex, label: queueLabel, cur: currentStation && currentStation.name, type: currentStation && currentStation.type, kind: currentStation && currentStation.videoKind }; },"
        " mv: function(k){ return musicVideosFor(artistMatchKey(k)).map(function(v){ return v.name; }); },"
        " files: function(){ return musicVideos.files.map(function(f){ return f.name; }); },"
        " clearProbe: function(){ musicVideos.probed = {}; saveMusicVideos(); },"
        " scan: function(){ return scanMusicFolderVideos(); },"
        " next: function(){ return playNextInLine(); },"
        " net: function(){ window.__asked = []; mvNetFound = {}; chartVideos[songKeyOf('Bob', 'Bob Song 3')] = { id: 'abcdefghijk', title: 'Bob - Bob Song 3' };"
        "   extJson = function(u){ window.__asked.push(decodeURIComponent(u)); if(u.indexOf('advancedsearch') >= 0) return Promise.resolve({ response: { docs: decodeURIComponent(u).indexOf('Bob Song 1') >= 0 ? [{ identifier: 'bs1live', title: 'Bob - Bob Song 1 (Live)' }, { identifier: 'bs1', title: 'Bob - Bob Song 1', creator: 'Bob', runtime: '3:10' }] : [] } });"
        "     return Promise.resolve({ files: [{ name: 'v.mp4', format: 'h.264', source: 'original', length: '190' }] }); }; },"
        " album: function(n){ var l = libraryTracks.filter(function(x){ return x.artist === 'Bob'; }).sort(function(a, b){ return a.name < b.name ? -1 : 1; }); var t = l.filter(function(x){ return x.name === n; })[0]; playTrackInList(l, t, 'Bob Album'); openNowPlaying(t, false); },"
        " ended: function(){ onLocalVideoEnded(); },"
        " npList: function(){ return { head: npCollectionHeading.textContent, rows: Array.from(npCollectionGrid.querySelectorAll('.vep-title')).map(function(e){ return e.textContent; }) }; } };\n")
_src = open(os.path.join(os.path.dirname(__file__), '..', 'www', 'index.html')).read()
_mark = '  var coverFlow = null;\n'
assert _src.count(_mark) == 1
open(root + '/index.html', 'w').write(_src.replace(_mark, _mark + HOOK))

def ff(*args):
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y'] + list(args), check=True)
M = root + '/Music'
songs = [('Ann', 'Ann/a1.mp3', 'Ann Song 1'), ('Bob', 'Bob/b1.mp3', 'Bob Song 1'), ('Bob', 'Bob/b2.mp3', 'Bob Song 2'), ('Bob', 'Bob/b3.mp3', 'Bob Song 3'),
         ('Carl', 'Mixed Folder/c1.mp3', 'Carl Song 1'), ('Carl', 'Mixed Folder/c2.mp3', 'Carl Song 2'), ('Carl', 'Mixed Folder/c3.mp3', 'Carl Song 3')]
for i, (a, rel, t) in enumerate(songs):
    os.makedirs(os.path.dirname(f'{M}/{rel}'), exist_ok=True)
    ff('-f', 'lavfi', '-i', f'sine=frequency={300 + i * 40}:duration=2', '-c:a', 'libmp3lame', '-b:a', '32k',
       '-metadata', f'title={t}', '-metadata', f'artist={a}', '-metadata', f'album={a} Album', f'{M}/{rel}')
os.makedirs(f'{M}/Videos', exist_ok=True); os.makedirs(f'{M}/Unknown', exist_ok=True)
# an .mp4 video named "Artist - Title", a plain-named .avi in Bob's folder, a .mkv by name in a Videos folder,
# an .mp4 in a folder of mostly Carl's songs, a sound-only .mp4 song, and one nobody's
vids = {'Bob/Bob - Great Song (Official Video).mp4': 640, 'Bob/Live at Wembley.avi': 640, 'Videos/Ann - Hello [HD].mkv': 640,
        'Mixed Folder/carl_backstage.mp4': 640, 'Bob/Bob - Bob Song 2 (Official Video).mp4': 640, 'Unknown/Someone - Thing.mp4': 640}
for rel in vids:
    ff('-f', 'lavfi', '-i', 'testsrc2=s=160x90:d=2', '-f', 'lavfi', '-i', 'sine=frequency=500:duration=2', '-shortest', '-c:v', 'mpeg4', '-c:a', 'aac', '-f', 'mp4', f'{M}/{rel}')
ff('-f', 'lavfi', '-i', 'sine=frequency=700:duration=2', '-c:a', 'aac', '-metadata', 'title=Ann Song 2', '-metadata', 'artist=Ann', '-f', 'mp4', f'{M}/Ann/a2.mp4')
vids['Ann/a2.mp4'] = 0
ff('-f', 'lavfi', '-i', 'testsrc2=s=320x180:d=1', '-frames:v', '1', f'{root}/still.jpg')

class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(('127.0.0.1', PORT), functools.partial(Q, directory=root))
threading.Thread(target=srv.serve_forever, daemon=True).start()
files = []
for dp, dn, fn in os.walk(M):
    for f in fn:
        rel = os.path.relpath(os.path.join(dp, f), root)
        files.append({'uri': f'http://127.0.0.1:{PORT}/' + rel.replace(' ', '%20'), 'name': f, 'relPath': rel, 'type': '',
                      'size': os.path.getsize(os.path.join(dp, f)), 'lastModified': 1700000000000})
widths = {f['uri']: vids.get(f['relPath'][len('Music/'):], None) for f in files}
MOCK = """
(function(){
 var picked = %s, widths = %s, listeners = {}, cur = null;
 window.__forceVideo = {};
 function emit(n, ev){ (listeners[n] || []).forEach(function(f){ try{ f(ev); }catch(e){} }); }
 var impl = {
   pickMusicFolder: function(){ return Promise.resolve({ folder: 'Music', treeUri: 'tree:music', files: picked, truncated: false }); },
   rescanMusicFolder: function(){ return Promise.resolve({ folder: 'Music', treeUri: 'tree:music', files: picked, truncated: false }); },
   videoInfo: function(o){ window.__probes = (window.__probes || 0) + 1; var w = window.__forceVideo[o.uri] != null ? window.__forceVideo[o.uri] : (widths[o.uri] || 0);
     return Promise.resolve({ duration: 125000, width: w, height: w ? 360 : 0, thumb: w && o.thumb !== false ? 'http://127.0.0.1:%d/still.jpg' : '' }); },
   cacheCheck: function(){ return Promise.resolve({ url: 'file:///cache/x.mp3' }); },
   load: function(o){ cur = o.id; window.__loaded = o; setTimeout(function(){ emit('state', { id: cur, state: 'ready', isPlaying: true, playWhenReady: true, position: 0, duration: 0 }); }, 20); return Promise.resolve({}); },
   addListener: function(n, f){ (listeners[n] = listeners[n] || []).push(f); return Promise.resolve({remove:function(){}}); }
 };
 var P = new Proxy({}, {get:function(t,k){ if(k==='then') return undefined; if(k==='setCarLibraryPart') return undefined; if(impl[k]) return impl[k]; return function(){ return Promise.resolve({}); }; }});
 window.Capacitor = { isNativePlatform:function(){return true;}, getPlatform:function(){return 'android';},
   registerPlugin:function(){ return P; }, Plugins:{AmplifyPlayer:P}, convertFileSrc:function(u){return u;} };
})();
""" % (json.dumps(files), json.dumps(widths), PORT)

fails = []
def check(cond, msg):
    print(('PASS ' if cond else 'FAIL ') + msg)
    if not cond: fails.append(msg)

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        ctx = await b.new_context(viewport={'width': 327, 'height': 675}, device_scale_factor=3.3, is_mobile=True, has_touch=True, color_scheme='dark')
        await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
        pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.route('**/*', lambda route: route.continue_() if '127.0.0.1' in route.request.url else route.abort())
        await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
        await pg.evaluate("""(function(){ var ov=document.getElementById('addMusicOverlay'); if(ov) ov.classList.add('open');
          var btn=document.getElementById('addMusicFolderBtn'); btn.disabled=false; btn.click(); })()""")
        for _ in range(60):
            await pg.wait_for_timeout(500)
            if len(await pg.evaluate('__t.tracks()')) >= 8: break
        await pg.wait_for_timeout(1500)
        await pg.evaluate("document.getElementById('addMusicOverlay').classList.remove('open')")
        SW = """(()=>{ var b=document.getElementById('npMvSwitch'), r=b.getBoundingClientRect(), t=document.getElementById('npSub').getBoundingClientRect(), pl=document.getElementById('npPlayBtn').getBoundingClientRect();
          return { shown: !b.hidden && r.width > 0, on: document.getElementById('npMvVideo').getAttribute('aria-pressed'), label: document.getElementById('npMvVideo').getAttribute('aria-label'),
            box: [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)], subBottom: Math.round(t.bottom), playTop: Math.round(pl.top), w: innerWidth }; })()"""
        await pg.evaluate("__t.album('Bob Song 1')"); await pg.wait_for_timeout(1500)
        s = await pg.evaluate(SW)
        check(not s['shown'], f'a song with no video has no switch {s}')
        await pg.evaluate("__t.album('Bob Song 2')"); await pg.wait_for_timeout(1500)
        s = await pg.evaluate(SW)
        check(s['shown'] and s['on'] == 'false' and 'library' in s['label'], f'a song with a video in the music folder has it, on Song {s}')
        check(s['box'][1] >= s['subBottom'] and s['box'][1] + s['box'][3] <= s['playTop'] and abs(s['box'][0] + s['box'][2] / 2 - s['w'] / 2) <= 2,
              f'centred, under the title and artist, above Play {s}')
        await pg.screenshot(path=f'{shots}/mvsw-song.png')
        await pg.click('#npMvVideo'); await pg.wait_for_timeout(1500)
        q = await pg.evaluate('__t.q()'); s = await pg.evaluate(SW)
        check(q['type'] == 'video' and q['cur'] == 'Bob Song 2' and q['label'] == 'Bob Album' and q['idx'] == 1 and len(q['list']) == 3,
              f'Video plays the video in the song\'s place in the queue {q}')
        check(s['shown'] and s['on'] == 'true', f'the switch stays, on Video {s}')
        await pg.screenshot(path=f'{shots}/mvsw-video.png')
        TOP = """(()=>{ var b=document.getElementById('npMvSwitch'), r=b.getBoundingClientRect(), k=document.getElementById('npBackBtn').getBoundingClientRect();
          return { inTop: b.parentNode.id === 'npFloat', mid: Math.round(r.left + r.width / 2 - innerWidth / 2), dy: Math.round(r.top + r.height / 2 - k.top - k.height / 2), h: Math.round(r.height) }; })()"""
        t = await pg.evaluate(TOP)
        check(t['inTop'] and abs(t['mid']) <= 2 and abs(t['dy']) <= 1 and t['h'] == 40, f'on the video screen it is at the top, level with Minimize {t}')
        await pg.click('#npFootToggle'); await pg.wait_for_timeout(900)
        s = await pg.evaluate(SW)
        check(s['shown'], f'and stays with the details hidden {s}')
        await pg.screenshot(path=f'{shots}/mvsw-video-hidden.png')
        await pg.evaluate("document.documentElement.setAttribute('data-theme', 'light')"); await pg.wait_for_timeout(600)
        await pg.screenshot(path=f'{shots}/mvsw-video-light.png')
        await pg.evaluate("document.documentElement.setAttribute('data-theme', 'dark')")
        await pg.click('#npFootToggle'); await pg.wait_for_timeout(900)
        await pg.set_viewport_size({'width': 678, 'height': 297}); await pg.wait_for_timeout(1500)
        t = await pg.evaluate("""(()=>{ var b=document.getElementById('npMvSwitch'), r=b.getBoundingClientRect(), hit=[];
          document.querySelectorAll('#npFloat button, #npBackBtn').forEach(function(e){ if(b.contains(e)) return; var k=e.getBoundingClientRect(); if(k.width && k.left<r.right && k.right>r.left && k.top<r.bottom && k.bottom>r.top) hit.push(e.id); });
          return { in: r.width>0 && r.left>=0 && r.right<=innerWidth && r.top>=0, hit: hit, box:[Math.round(r.left),Math.round(r.top),Math.round(r.width)] }; })()""")
        check(t['in'] and not t['hit'], f'sideways video screen: the switch is on screen and covers no button {t}')
        await pg.screenshot(path=f'{shots}/mvsw-video-side.png')
        await pg.set_viewport_size({'width': 327, 'height': 675}); await pg.wait_for_timeout(1500)
        await pg.click('#npMvSong'); await pg.wait_for_timeout(1500)
        q = await pg.evaluate('__t.q()'); s = await pg.evaluate(SW)
        check(q['type'] == 'local' and q['cur'] == 'Bob Song 2' and q['idx'] == 1 and s['shown'] and s['on'] == 'false', f'Song goes back to the song in the queue {q} {s}')
        check(await pg.evaluate("document.getElementById('npMvSwitch').previousElementSibling.id") == 'npSub', 'on the song it is back under the title')
        await pg.evaluate("__t.net()")
        await pg.evaluate("__t.album('Bob Song 1')"); await pg.wait_for_timeout(1500)
        s = await pg.evaluate(SW)
        check(s['shown'] and 'Internet Archive' in s['label'], f'no local video: found on archive.org {s}')
        await pg.click('#npMvVideo'); await pg.wait_for_timeout(1500)
        q = await pg.evaluate('__t.q()'); s = await pg.evaluate(SW)
        url = (await pg.evaluate('window.__loaded || {}')).get('url', '')
        check(q['cur'] == 'Bob Song 1' and s['on'] == 'true' and '/download/bs1/v.mp4' in url, f'it plays, the live upload passed over {q} {url}')
        await pg.click('#npMvSong'); await pg.wait_for_timeout(1500)
        q = await pg.evaluate('__t.q()')
        check(q['type'] == 'local' and q['cur'] == 'Bob Song 1', f'and back to the song {q}')
        await pg.evaluate("__t.album('Bob Song 3')"); await pg.wait_for_timeout(1500)
        s = await pg.evaluate(SW)
        check(s['shown'] and 'YouTube' in s['label'], f'not on archive.org: found on YouTube {s}')
        await pg.click('#npMvVideo'); await pg.wait_for_timeout(1500)
        y = await pg.evaluate("[document.body.classList.contains('yt-open'), (document.querySelector('#ytOvFrame iframe') || {}).src || '']")
        check(y[0] and 'abcdefghijk' in y[1], f'YouTube opens its player {y}')
        await pg.screenshot(path=f'{shots}/mvsw-yt.png')
        await pg.click('#ytBackBtn'); await pg.wait_for_timeout(1500)
        q = await pg.evaluate('__t.q()'); y = await pg.evaluate("document.body.classList.contains('yt-open')")
        check(not y and q['cur'] == 'Bob Song 3' and q['type'] == 'local', f'its Back button closes it, still on the song {y} {q}')
        await pg.set_viewport_size({'width': 678, 'height': 297}); await pg.wait_for_timeout(1500)
        await pg.screenshot(path=f'{shots}/mvsw-side.png')
        print('errors', errs)
        check(not errs, 'no page errors')
        await b.close()

asyncio.run(main())
srv.shutdown()
print('FAILS', fails)
