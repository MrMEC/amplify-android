"""Build 729: the Cover Flow button is coloured only while Cover Flow is showing, on every tab; one button per page. 327x709."""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__)))
exec(open(_nos.path.join(_nos.path.dirname(_nos.path.abspath(__file__)), '_cfp_base.py')).read())
Q = """(()=>{ var out=[]; document.querySelectorAll('#stationsGrid .sf-cfbtn').forEach(function(b){ var r=b.getBoundingClientRect(); var cs=getComputedStyle(b);
  if(cs.display==='none'||r.width<5) return; out.push({on:b.classList.contains('on'), bg:cs.backgroundColor}); }); 
  var acc=getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(); return {btns:out, acc:acc}; })()"""
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for theme in ['dark', 'light']:
            ctx = await b.new_context(viewport={'width': 327, 'height': 709}, device_scale_factor=3.3, is_mobile=True, has_touch=True, color_scheme=theme)
            await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
            pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
            await pg.evaluate("""(function(){ var ov=document.getElementById('addMusicOverlay'); if(ov) ov.classList.add('open');
              var btn=document.getElementById('addMusicFolderBtn'); btn.disabled=false; btn.click(); })()""")
            for _ in range(60):
                await pg.wait_for_timeout(500)
                if await ev(pg, 'libraryTracks.length') >= len(files): break
            await pg.wait_for_timeout(800)
            await ev(pg, "stationPlaylists.push({id:'pl1',label:'Road Trip',stations:[{name:'A',url:'http://x/1.mp3'}]}); 1")
            for tab in ['albums', 'artists', 'playlists', 'genres', 'audiobooks', 'zen']:
                await ev(pg, "openLibTab('%s'); 1" % tab); await pg.wait_for_timeout(1000)
                s0 = await pg.evaluate(Q)
                check(len(s0['btns']) == 1 and not s0['btns'][0]['on'], '%s %s: one button, plain while off %s' % (theme, tab, s0))
                await pg.screenshot(path=f'{shots}/cfbtn-{theme}-{tab}-off.png')
                await pg.click('body.cfp-ok .sf-cfbtn:not([style*="none"])'); await pg.wait_for_timeout(1300)
                s1 = await pg.evaluate(Q)
                check(len(s1['btns']) == 1 and s1['btns'][0]['on'] and s1['btns'][0]['bg'] != s0['btns'][0]['bg'], '%s %s: coloured while on %s' % (theme, tab, s1))
                await pg.screenshot(path=f'{shots}/cfbtn-{theme}-{tab}-on.png')
                await pg.click('body.cfp-ok .sf-cfbtn:not([style*="none"])'); await pg.wait_for_timeout(900)
                s2 = await pg.evaluate(Q)
                check(len(s2['btns']) == 1 and not s2['btns'][0]['on'], '%s %s: plain again off %s' % (theme, tab, s2))
            check(not errs, 'no page errors %s' % errs)
            await ctx.close()
        await b.close()
asyncio.run(main())
