"""Build 722: portrait Cover Flow stays between the sort row and the player bar at Mark's phone size (327 CSS px wide, dpr 3.3)
whatever the filter box does (a match, no match, cleared), on Artists and Albums, and the caption is never under the bar.
Run: python3 tests/test_cf_portrait_fit.py"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__)))
exec(open(_nos.path.join(_nos.path.dirname(_nos.path.abspath(__file__)), '_cfp_base.py')).read())
GEO = """(()=>{ var h=document.querySelector('.cfp-host'); if(!h) return null; var hr=h.getBoundingClientRect(); var pb=document.querySelector('.player-bar'); var pr=pb?pb.getBoundingClientRect():{top:innerHeight};
  var tb=document.querySelector('#stationsGrid > .lib-toolbar').getBoundingClientRect(); var cap=document.querySelector('.cfp-host .cf-caption'); var cr=cap.getBoundingClientRect();
  var cov=document.querySelector('.cfp-host .cf-cover.cf-center'); var vr=cov?cov.getBoundingClientRect():null;
  var note=document.querySelector('#secFilter .sf-empty'); 
  return { hostTop:Math.round(hr.top), hostBottom:Math.round(hr.bottom), pbTop:Math.round(pr.top), tbBottom:Math.round(tb.bottom), capBottom:Math.round(cr.bottom), capVisible:getComputedStyle(cap).display!=='none',
    coverTop: vr?Math.round(vr.top):null, coverBottom: vr?Math.round(vr.bottom):null, note: note?getComputedStyle(note).display:null, scrollY:Math.round(scrollY) }; })()"""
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
        await pg.wait_for_timeout(1000)
        for tab in ['artists', 'albums']:
            await ev(pg, "openLibTab('%s'); 1" % tab); await pg.wait_for_timeout(900)
            await pg.click('#secFilter .sf-cfbtn'); await pg.wait_for_timeout(1300)
            for label, q in [('open', ''), ('no match', 'music on special'), ('match', 'zed'), ('no match again', 'qqqq'), ('cleared', ''), ('no match 3', 'zzzz zzzz')]:
                await pg.fill('#secFilterInput', q); await pg.wait_for_timeout(900)
                # the player bar is hidden while the box has focus (keyboard open); it comes back when the box is left
                await pg.evaluate("document.activeElement && document.activeElement.blur()"); await pg.wait_for_timeout(1000)
                g = await pg.evaluate(GEO)
                ok = g and g['hostTop'] >= g['tbBottom'] - 2 and g['hostBottom'] <= g['pbTop'] + 1 and g['capBottom'] <= g['pbTop'] and g['note'] in (None, 'none') and g['scrollY'] == 0
                check(ok, '%s / %s: row between sort row and player bar, caption clear %s' % (tab, label, g))
                if q in ('', 'zed') and label in ('open', 'match'):
                    await pg.screenshot(path=f'{shots}/cfpfit-{tab}-{label.replace(" ","_")}.png')
            await pg.click('#secFilter .sf-cfbtn'); await pg.wait_for_timeout(700)
            await pg.click('#secFilter .sf-cfbtn'); await pg.wait_for_timeout(1000)
            g = await pg.evaluate(GEO)
            check(g and g['hostBottom'] <= g['pbTop'] + 1, '%s: off and on again, still above the bar %s' % (tab, g))
            await pg.click('#secFilter .sf-cfbtn'); await pg.wait_for_timeout(500)
        # build 723: turning Cover Flow off puts the page back exactly where it was scrolled to
        POS = "(()=>{ var t=document.querySelector('#stationsGrid > .tile'); var r=t?t.getBoundingClientRect():{top:-1}; var tabs=document.querySelector('#stationsGrid > .lib-tabs').getBoundingClientRect(); return { y:Math.round(scrollY), tile:Math.round(r.top), tabs:Math.round(tabs.top), docH:document.documentElement.scrollHeight }; })()"
        for tab in ['albums', 'artists']:
            await ev(pg, "openLibTab('%s'); 1" % tab); await pg.wait_for_timeout(1000)
            await pg.fill('#secFilterInput', ''); await pg.evaluate("document.activeElement && document.activeElement.blur()"); await pg.wait_for_timeout(600)
            if await pg.evaluate("document.querySelector('.cfp-host')"): await pg.click('#secFilter .sf-cfbtn'); await pg.wait_for_timeout(600)
            await pg.evaluate("window.scrollTo(0, 40)"); await pg.wait_for_timeout(500)
            before = await pg.evaluate(POS)
            await pg.click('#secFilter .sf-cfbtn'); await pg.wait_for_timeout(1000)
            mid = await pg.evaluate(POS + ' && window.scrollY')
            await pg.click('#secFilter .sf-cfbtn'); await pg.wait_for_timeout(1000)
            after = await pg.evaluate(POS)
            check((before['y'] > 20 or tab == 'artists') and abs(after['y'] - before['y']) <= 1 and abs(after['tile'] - before['tile']) <= 1 and abs(after['tabs'] - before['tabs']) <= 1,
                  '%s: grid back where it was scrolled to %s -> %s (Cover Flow up at scroll %s)' % (tab, before, after, mid))
            await pg.screenshot(path=f'{shots}/cfpfit-{tab}-restored.png')
        check(not errs, 'no page errors %s' % errs[:3])
        await b.close()
    print('ALL PASSED' if not fails else 'FAILED %s' % fails)
    raise SystemExit(1 if fails else 0)
asyncio.run(main())
