"""Android Auto's Listen > Featured (Mark): the season, the last Zen preset and the genre of the day,
each with a cover; the season's songs and stations; nothing when Featured is off.
Run: python3 tests/test_car_featured.py"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__))); from notice_auto import AUTO_NOTICE
import os, sys, json, base64
_here = os.path.dirname(os.path.abspath(__file__))
_src = open(os.path.join(_here, 'test_custom_station_fav.py')).read()
_src = _src[:_src.index('\nasync def main():')].replace('PORT = 8833', 'PORT = 8877').replace('srv_csfav', 'srv_carfeat').replace('window.__c = {\n', 'window.__c = {\n ev: function(c){ return eval(c); },\n', 1)
__file__ = os.path.join(_here, 'test_custom_station_fav.py')
exec(_src)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        ctx = await b.new_context(viewport={'width': 327, 'height': 700}, is_mobile=True, has_touch=True)
        await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
        pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.route('**/*', directory)
        await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
        ev = lambda c: pg.evaluate("c => __c.ev(c)", c)
        async def publish():
            await ev("window.__cat = null; __c.car()")
            for _ in range(40):
                await pg.wait_for_timeout(500)
                if await pg.evaluate("!!(window.__cat && window.__cat.lists && window.__cat.lists.featured)"): break
            return await pg.evaluate("({f: window.__cat.lists.featured, s: window.__cat.lists.featSeason})")
        await ev("""(function(){
          seasons = [{ id: 'christmas', name: 'Christmas', blurb: 'Carols and classics.', start: '01-01', end: '12-31', genre: 'Christmas', tags: ['christmas'], c1: '#0f3d2a', c2: '#a3242b', icon: 'tree', on: true }];
          seasonHidden = {}; saveSeasons();
          zenRecentItems = function(){ return [{ zenId: 'campfire' }]; };
          featTopGenre = function(){ return 'Jazz'; };
          genreStations = function(g){ return Promise.resolve([{ stationuuid: 'x1', name: 'Santa Radio', url: 'http://radio.example/santa', urlToResolve: 'http://radio.example/santa', favicon: '', tags: 'christmas' }]); };
        })()""")
        r = await publish()
        print([(c['t'], c.get('node'), c['title'], c['art'][:16]) for c in r['f']])
        check([c['title'] for c in r['f']] == ['Christmas', 'Campfire', 'Jazz'], 'season, Zen, genre in order')
        check(all(c['art'] for c in r['f']), 'every card has a cover')
        genre = 'genre:' + base64.urlsafe_b64encode(b'Jazz').decode().rstrip('=')
        check(r['f'][0]['node'] == 'feat:season' and r['f'][2]['node'] == genre, 'card ids match CarLibrary')
        check([x.get('title') for x in r['s'] if x['t'] == 'station'] == ['Santa Radio'], f"season page lists its stations {r['s']}")
        await ev("setFeatExtra('zen', false); setFeatExtra('genres', false)")
        r = await publish()
        check([c['title'] for c in r['f']] == ['Christmas'], 'cards switched off on the phone are left out')
        await ev("featuredOn = false")
        r = await publish()
        check(r['f'] == [] and r['s'] == [], 'nothing when Featured is off')
        check(not errs, f'no page errors {errs[:2]}')
        await b.close()
    print('ALL PASS' if not fails else f'FAILED {fails}')

asyncio.run(main())
