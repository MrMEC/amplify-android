"""Build 725: sideways Cover Flow on Playlists, Genres, Audiobooks and Zen (Mark) -- the same Cover Flow button as Albums and
Artists, covers are the page's tiles, a portrait Cover Flow carries over on rotation and back. Phone 327x709 dpr 3.3."""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__)))
exec(open(_nos.path.join(_nos.path.dirname(_nos.path.abspath(__file__)), '_cfp_base.py')).read())
S = """(()=>{ var b=document.getElementById('cfOpenBtn'); var r=b.getBoundingClientRect(); var cs=getComputedStyle(b);
 var st=window.__cfpItemsTab&&window.__cfpItemsTab();
 return { avail:document.body.classList.contains('cf-avail'), btn: cs.display!=='none' && r.width>20 && r.right<=innerWidth && r.left>=0, lock:document.body.classList.contains('rotate-lock'),
  cap:(document.querySelector('#npLandAlbums .cf-cap.on .cf-cap-title')||{}).textContent||null, covers:document.querySelectorAll('#npLandAlbums .cf-cover').length,
  empty:(document.querySelector('#npLandAlbums .cf-empty')||{}).textContent, up: !!st, w:innerWidth, h:innerHeight,
  pcap:(document.querySelector('.cfp-host .cf-cap.on .cf-cap-title')||{}).textContent||null }; })()"""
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
            await ev(pg, "stationPlaylists.push({id:'pl1',label:'Road Trip',stations:[{name:'Alpha one',url:'http://x/1.mp3'}]},{id:'pl2',label:'Chill Evening Mix With A Long Name',stations:[]}); 1")
            T = theme + ' '
            for tab in ['playlists', 'genres', 'audiobooks', 'zen']:
                await ev(pg, "openLibTab('%s'); 1" % tab); await pg.wait_for_timeout(1000)
                # 1. sideways with the grid showing: the button, then its Cover Flow
                await pg.set_viewport_size({'width': 709, 'height': 327}); await pg.wait_for_timeout(1500)
                a = await pg.evaluate(S)
                check(a['avail'] and a['btn'] and not a['lock'], T + '%s: sideways button offered %s' % (tab, a))
                await pg.screenshot(path=f'{shots}/cfland-{theme}-{tab}-0-page.png')
                await pg.click('#cfOpenBtn'); await pg.wait_for_timeout(1500)
                a = await pg.evaluate(S)
                check(a['lock'] and a['covers'] >= 2 and a['cap'], T + '%s: sideways Cover Flow of the page tiles %s' % (tab, a))
                await pg.screenshot(path=f'{shots}/cfland-{theme}-{tab}-1-flow.png')
                first = a['cap']
                # step on one, tap the middle: closes and opens that item
                await pg.mouse.click(709 - 20, 150); await pg.wait_for_timeout(900)
                a2 = await pg.evaluate(S)
                check(a2['cap'] != first, T + '%s: edge tap steps (%r -> %r)' % (tab, first, a2['cap']))
                await ev(pg, "document.getElementById('cfCloseBtn').click(); 1"); await pg.wait_for_timeout(1000)
                a3 = await pg.evaluate(S)
                check(not a3['lock'] and a3['avail'], T + '%s: Close returns to the page %s' % (tab, a3))
                # 2. portrait Cover Flow carries over, and back
                await pg.set_viewport_size({'width': 327, 'height': 709}); await pg.wait_for_timeout(1500)
                await pg.click('body.cfp-ok .sf-cfbtn'); await pg.wait_for_timeout(1300)
                pc = await pg.evaluate(S)
                await pg.mouse.move(250, 300); await pg.mouse.down(); await pg.mouse.move(80, 300, steps=8); await pg.mouse.up(); await pg.wait_for_timeout(1000)
                pc = await pg.evaluate(S)
                moved = pc['pcap']
                await pg.set_viewport_size({'width': 709, 'height': 327}); await pg.wait_for_timeout(2200)
                a4 = await pg.evaluate(S)
                check(a4['lock'] and a4['cap'] == moved, T + '%s: turning sideways keeps Cover Flow on the same item (%r vs %r) %s' % (tab, moved, a4['cap'], a4['lock']))
                # tap the middle cover: page of the item opens, Cover Flow gone
                c = await pg.evaluate("(()=>{ var e=document.querySelector('#npLandAlbums .cf-cover.cf-center'); var r=e.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; })()")
                await pg.mouse.click(c[0], c[1]); await pg.wait_for_timeout(1800)
                a5 = await pg.evaluate(S)
                check(not a5['lock'], T + '%s: tapping the middle cover leaves Cover Flow %s' % (tab, a5['lock']))
                await pg.screenshot(path=f'{shots}/cfland-{theme}-{tab}-2-after-tap.png')
                # back upright, then reset for the next tab
                await pg.set_viewport_size({'width': 327, 'height': 709}); await pg.wait_for_timeout(1200)
                if tab == 'zen':
                    await ev(pg, "(function(){ try{ zenClose(); }catch(e){} return 1; })()"); await pg.wait_for_timeout(600)
                await ev(pg, "cfPortOn=false; 1")
                await ev(pg, "(function(){ try{ localStorage.setItem('radioPlayerCfPort','0'); }catch(e){} document.body.classList.remove('cfp-on'); if(window.__cfpSync) window.__cfpSync(); return 1; })()")
                await ev(pg, "openLibTab('%s'); 1" % tab); await pg.wait_for_timeout(800)
            check(not errs, T + 'no page errors %s' % errs)
            await ctx.close()
        await b.close()
    print('done')
asyncio.run(main())
