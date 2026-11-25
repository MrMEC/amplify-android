"""Build 765: Top Results takes in archive.org results whose title answers the search, ahead of
podcasts that don't. Loose archive hits (title doesn't match) stay on the Archive tab only.
Run: python3 -I tests/test_search_top_archive.py (screenshots in /tmp/claude-0/t/shots)"""
import os, sys, json, asyncio
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
src = open(os.path.join(HERE, 'test_archive_download.py')).read().split('async def notice(pg):')[0]
src = src.replace('PORT = 8881', 'PORT = 8886').replace("ROOT = '/tmp/claude-0/t/srv-iadl'", "ROOT = '/tmp/claude-0/t/srv-iatop'")
src = src.replace("HERE = os.path.dirname(os.path.abspath(__file__))", "HERE = %r" % HERE)
exec(src)
DOCS = [
  {'identifier': 'pulp1', 'title': 'ISLANDS IN THE STREAM BY DR. MARY PULP RADIO HOUR', 'creator': 'LOTHAR TUPPAN/GERI', 'year': '2020', 'mediatype': 'audio'},
  {'identifier': 'wav211', 'title': '2 11 Islands In The Stream', 'mediatype': 'audio'},
  {'identifier': 'aj1', 'title': 'AJ-Handle With Care b/w Islands In The Stream', 'mediatype': 'audio'},
  {'identifier': 'bg1', 'title': "Barry Gibb And Olivia Newton John 'Islands In The Stream'", 'mediatype': 'audio'},
  {'identifier': 'loose1', 'title': 'Tropical Waters Field Recording', 'mediatype': 'audio'},
]
PODS = [{'collectionId': 100 + i, 'collectionName': n, 'artistName': a, 'artworkUrl600': '', 'feedUrl': 'https://x/f%d' % i, 'kind': 'podcast'}
        for i, (n, a) in enumerate([('A Sandwich and Some Lovin’', 'Kellie Rasberry & Allen Evans'), ("Al & Jerry's Postgame Podcast", 'Audacy'), ('Big X Sports Radio 1450/96.1 WXVW', 'Big X Sports')])]
fails = []
def check(ok, msg):
    print(('PASS ' if ok else 'FAIL ') + msg)
    if not ok: fails.append(msg)
async def run(B, theme):
    T = f'[{theme}]'
    c, pg, errs = await page(B, theme, [{'treeUri': 'content://tree/Music', 'name': 'Music'}])
    async def adv(r):
        await r.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'}, body=json.dumps({'response': {'numFound': len(DOCS), 'start': 0, 'docs': DOCS}}))
    await c.route('https://archive.org/advancedsearch.php**', adv)
    async def it(r):
        await r.fulfill(status=200, content_type='application/json', headers={'Access-Control-Allow-Origin': '*'}, body=json.dumps({'resultCount': 3, 'results': PODS}))
    await pg.evaluate("p => { window.__pods = p; }", PODS)
    await pg.evaluate("__t.ev('itunesSearchPodcasts = function(){ return Promise.resolve(window.__pods); }')")
    await pg.evaluate("document.getElementById('stationsGrid').innerHTML = ''; __t.ev('searchByName(\"Islands in the stream\")')"); await pg.wait_for_timeout(2500)
    await pg.evaluate("document.getElementById('noticeOverlay').classList.remove('open'); __t.ev('searchState.tab = \"top\"; applySearchResults()')"); await pg.wait_for_timeout(600)
    rows = await pg.evaluate("Array.prototype.map.call(document.querySelectorAll('#stationsGrid .top-result-row'), function(r){ return [r.dataset.kind, r.querySelector('.song-row-title').textContent]; })")
    print(rows)
    kinds = [k for k, _ in rows]; titles = [t for _, t in rows]
    check('archive' in kinds, f'{T} archive.org results are in Top Results')
    check(kinds[:1] == ['archive'], f'{T} an archive.org title match leads ahead of podcasts that don’t match {kinds}')
    check(not any('Tropical' in t for t in titles), f'{T} a loose archive.org hit stays out of Top Results')
    check(kinds.count('archive') == 4, f'{T} up to four archive.org results {kinds.count("archive")}')
    # rows line up with the other Top Results rows (same left edge, title start like the Archive tab)
    geo = await pg.evaluate("""(function(){ var o = {}; document.querySelectorAll('#stationsGrid .top-result-row').forEach(function(r){
      var a = r.querySelector('.song-row-art').getBoundingClientRect(), b = r.getBoundingClientRect();
      o[r.dataset.kind] = [Math.round(a.left), Math.round(b.left), Math.round(b.width), Math.round(a.height)]; }); return o; })()""")
    check(geo['archive'][1] == geo['podcasts'][1] and geo['archive'][2] == geo['podcasts'][2], f'{T} archive rows share the row box with the rest {geo}')
    await pg.screenshot(path=f'{SHOTS}/iatop-{theme}.png')
    await pg.evaluate("__t.ev('searchState.tab = \"archive\"; applySearchResults()')"); await pg.wait_for_timeout(500)
    await pg.screenshot(path=f'{SHOTS}/iatop-{theme}-tab.png')
    tab = await pg.evaluate("document.querySelectorAll('#stationsGrid .archive-result-row').length")
    check(tab == 5, f'{T} the Archive tab still has all of them {tab}')
    check(not errs, f'{T} no page errors {errs}')
    await c.close()
async def main():
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        B = await p.chromium.launch(executable_path='/opt/pw-browsers/chromium')
        for th in ('light', 'dark'): await run(B, th)
        await B.close()
    print('ALL PASSED' if not fails else f'FAILS {len(fails)}')
asyncio.run(main())
