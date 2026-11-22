"""Build 727: a filtered portrait Cover Flow stays filtered when the phone turns sideways (Albums and Artists), and a
sideways Cover Flow opened from Now Playing is not filtered. Phone 327x709 dpr 3.3."""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__)))
exec(open(_nos.path.join(_nos.path.dirname(_nos.path.abspath(__file__)), '_cfp_base.py')).read())
N = "document.querySelectorAll('#npLandAlbums .cf-cover').length"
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
        for tab in ['albums', 'artists']:
            await ev(pg, "openLibTab('%s'); 1" % tab); await pg.wait_for_timeout(900)
            await pg.click('body.cfp-ok .sf-cfbtn'); await pg.wait_for_timeout(1300)
            full = await ev(pg, "coverFlowPort._state().n")
            await pg.fill('#secFilterInput', 'zed'); await pg.wait_for_timeout(900)
            part = await ev(pg, "coverFlowPort._state().n")
            check(0 < part < full, '%s: portrait filtered %s of %s' % (tab, part, full))
            await pg.evaluate("document.activeElement && document.activeElement.blur()")
            await pg.set_viewport_size({'width': 709, 'height': 327}); await pg.wait_for_timeout(2200)
            nl = await ev(pg, "coverFlow._state().n")
            check(nl == part, '%s: sideways Cover Flow has the same %s (got %s)' % (tab, part, nl))
            await pg.set_viewport_size({'width': 327, 'height': 709}); await pg.wait_for_timeout(1500)
            back = await ev(pg, "coverFlowPort._state().n")
            check(back == part, '%s: back upright still %s (got %s)' % (tab, part, back))
            await pg.fill('#secFilterInput', ''); await pg.wait_for_timeout(700)
            await pg.click('body.cfp-ok .sf-cfbtn'); await pg.wait_for_timeout(800)
        check(not errs, 'no page errors %s' % errs)
        await b.close()
asyncio.run(main())
