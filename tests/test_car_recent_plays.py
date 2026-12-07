"""Build 493 (Mark): Android Auto's Listen > Continue Listening is one list of songs, stations and
unfinished episodes in the order they were played (Recent Songs folded into it); Podcasts' own
Continue Listening stays episodes only. Run: python3 tests/test_car_recent_plays.py"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__))); from notice_auto import AUTO_NOTICE
import os, sys, json
_here = os.path.dirname(os.path.abspath(__file__))
_src = open(os.path.join(_here, 'test_custom_station_fav.py')).read()
_src = _src[:_src.index('\nasync def main():')].replace('PORT = 8833', 'PORT = 8841').replace('srv_csfav', 'srv_carrecent').replace('window.__c = {\n', 'window.__c = {\n ev: function(c){ return eval(c); },\n', 1)
__file__ = os.path.join(_here, 'test_custom_station_fav.py')
exec(_src)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        ctx = await b.new_context(viewport={'width': 412, 'height': 900}, is_mobile=True, has_touch=True)
        await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
        pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.route('**/*', directory)
        await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
        await pg.evaluate("""(function(){ var ov=document.getElementById('addMusicOverlay'); if(ov) ov.classList.add('open');
          var btn=document.getElementById('addMusicFolderBtn'); btn.disabled=false; btn.click(); })()""")
        for _ in range(60):
            await pg.wait_for_timeout(500)
            if len(await pg.evaluate('__t.tracks()')) >= 4: break
        await pg.evaluate("(function(){ var ov=document.getElementById('addMusicOverlay'); if(ov) ov.classList.remove('open'); })()")
        SEED = """(function(){ recentStations = [
            libraryTracks[1],
            { stationuuid: 'st-kiss', name: 'KISS FM', url: 'http://radio.example/kiss', urlToResolve: 'http://radio.example/kiss', favicon: '', tags: 'pop' },
            { type: 'podcast', guid: 'ep-1', name: 'Episode One', collectionName: 'The Show', episodeUrl: 'http://pod.example/1.mp3', favicon: '' },
            libraryTracks[0],
            { stationuuid: 'st-jazz', name: 'Jazz FM', url: 'http://radio.example/jazz', urlToResolve: 'http://radio.example/jazz', favicon: '', tags: 'jazz' }
          ]; saveRecent(); return [favKey(libraryTracks[1]), 'KISS FM', 'Episode One', favKey(libraryTracks[0]), 'Jazz FM']; })()"""
        want = await pg.evaluate("c => __c.ev(c)", SEED)
        await pg.evaluate('__c.car()')
        for _ in range(20):
            await pg.wait_for_timeout(500)
            if await pg.evaluate("!!(window.__cat && window.__cat.lists && window.__cat.lists.recentPlays)"): break
        got = await pg.evaluate("(window.__cat && window.__cat.lists.recentPlays || []).map(function(x){ return x.t + ':' + (x.t === 'song' ? x.id : x.title); })")
        print('recentPlays', got)
        check([g.split(':', 1)[1] for g in got] == want, f'songs, stations and episodes in play order {got} vs {want}')
        check([g.split(':')[0] for g in got] == ['song', 'station', 'episode', 'song', 'station'], 'each plays as its kind')
        cont = await pg.evaluate("(window.__cat.lists['continue'] || []).map(function(x){ return x.t; })")
        check(all(t == 'episode' for t in cont), f"Podcasts' Continue Listening stays episodes only {cont}")
        # Mark: archive.org videos stay out of both Continue Listening lists (in Recent or only in
        # progress); archive.org songs and video podcasts stay.
        IA = """(function(){
            function ep(g, n, v, f){ return { type: 'podcast', guid: g, name: n, collectionName: 'C', episodeUrl: 'http://x.example/' + f, favicon: '', isVideo: v, archiveVideo: v && /^ia:/.test(g) }; }
            var vid = ep('ia:film/film.mp4', 'IA Film', true, 'film.mp4'), song = ep('ia:alb/1.mp3', 'IA Song', false, '1.mp3'),
                pod = ep('vp-1', 'Video Podcast', true, 'v.mp4'), gone = ep('ia:old/old.mp4', 'IA Old Film', true, 'old.mp4');
            recentStations = [vid, song, pod]; saveRecent();
            return Promise.all([vid, song, pod, gone].map(function(e){ return savePodcastProgress(e, 60, 600); })); })()"""
        await pg.evaluate("c => __c.ev(c)", IA)
        await pg.evaluate('window.__cat = null; __c.car()')
        for _ in range(30):
            await pg.wait_for_timeout(500)
            if await pg.evaluate("JSON.stringify((window.__cat && window.__cat.lists.recentPlays) || []).indexOf('IA Song') >= 0"): break
        for name in ('recentPlays', 'continue'):
            titles = await pg.evaluate("n => ((window.__cat && window.__cat.lists[n]) || []).map(function(x){ return x.title; })", name)
            print(name, titles)
            check('IA Film' not in titles and 'IA Old Film' not in titles, f'{name}: no archive.org videos')
            check('IA Song' in titles and 'Video Podcast' in titles, f'{name}: archive songs and video podcasts stay')
        check(not errs, f'no page errors {errs[:2]}')
        await b.close()
    print('ALL PASS' if not fails else f'FAILED {fails}')

asyncio.run(main())
