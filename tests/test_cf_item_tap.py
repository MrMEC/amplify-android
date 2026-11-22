"""Build 727: tapping the middle cover on Playlists opens the playlist and plays nothing (the tap must not land on the page).
Phone 327x709 dpr 3.3; touch taps and mouse clicks."""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__)))
exec(open(_nos.path.join(_nos.path.dirname(_nos.path.abspath(__file__)), '_cfp_base.py')).read())
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={'width': 327, 'height': 709}, device_scale_factor=3.3, is_mobile=True, has_touch=True, color_scheme='dark')
        await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
        pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
        await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
        await pg.evaluate("""(function(){ var ov=document.getElementById('addMusicOverlay'); if(ov) ov.classList.add('open');
          var btn=document.getElementById('addMusicFolderBtn'); btn.disabled=false; btn.click(); })()""")
        for _ in range(60):
            await pg.wait_for_timeout(500)
            if await ev(pg, 'libraryTracks.length') >= len(files): break
        await pg.wait_for_timeout(800)
        await ev(pg, "stationPlaylists.push({id:'pl1',label:'Road Trip',stations:[{name:'Alpha one',url:'http://x/1.mp3'},{name:'Alpha two',url:'http://x/2.mp3'},{name:'Alpha three',url:'http://x/3.mp3'},{name:'Alpha four',url:'http://x/4.mp3'},{name:'Alpha five',url:'http://x/5.mp3'},{name:'Alpha six',url:'http://x/6.mp3'}]},{id:'pl2',label:'Second',stations:[]}); 1")
        await ev(pg, "openLibTab('playlists'); 1"); await pg.wait_for_timeout(1000)
        await pg.click('body.cfp-ok .sf-cfbtn'); await pg.wait_for_timeout(1300)
        before = await ev(pg, "currentStation ? (currentStation.name||currentStation.url) : null")
        for kind in ['touch', 'mouse']:
            c = await pg.evaluate("(()=>{ var e=document.querySelector('.cfp-host .cf-cover.cf-center'); var r=e.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; })()")
            if kind == 'touch': await pg.touchscreen.tap(c[0], c[1])
            else: await pg.mouse.click(c[0], c[1])
            await pg.wait_for_timeout(1500)
            st = await pg.evaluate("({page: !document.body.classList.contains('cfp-on') || !!document.querySelector('.playlist-page, .detail-back-btn:not([style*=none])'), cs: (typeof currentStation!=='undefined' && currentStation) ? (currentStation.name||currentStation.url) : null, h: (document.getElementById('stationsHeading')||{}).textContent})")
            check(st['cs'] == before, '%s tap: nothing started playing (%r -> %r), heading %r' % (kind, before, st['cs'], st['h']))
            await pg.screenshot(path=f'{shots}/cfitem-{kind}.png')
            await ev(pg, "(function(){ var b=document.getElementById('detailBackBtn'); if(b) b.click(); return 1; })()"); await pg.wait_for_timeout(1200)
            await ev(pg, "openLibTab('playlists'); 1"); await pg.wait_for_timeout(1000)
        check(not errs, 'no page errors %s' % errs)
        await b.close()
asyncio.run(main())
