"""Build 724: portrait Cover Flow on Playlists, Genres, Audiobooks and Zen (Mark). At his phone size (327 CSS px wide, dpr 3.3):
the button is reachable on each tab, the row sits between the toolbar and the player bar, shows the page's own tiles in order,
tapping the middle cover opens what the tile opens, Back returns to Cover Flow on the same item, and off puts the grid back.
Run: python3 tests/test_cf_portrait_tabs.py (screenshots in /tmp/claude-0/t/shots)"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__)))
exec(open(_nos.path.join(_nos.path.dirname(_nos.path.abspath(__file__)), '_cfp_base.py')).read())
GEO = """(()=>{ var h=document.querySelector('.cfp-host'); var btn=document.querySelector('body.cfp-ok .sf-cfbtn'); var br=btn?btn.getBoundingClientRect():null;
  var pb=document.querySelector('.player-bar'); var pr=pb&&pb.offsetHeight?pb.getBoundingClientRect():{top:innerHeight};
  var hr=h?h.getBoundingClientRect():null; var tabs=document.querySelector('#stationsGrid > .lib-tabs'); var tr=tabs?tabs.getBoundingClientRect():null;
  var cap=document.querySelector('.cfp-host .cf-cap.on .cf-cap-title'); var sub=document.querySelector('.cfp-host .cf-cap.on .cf-cap-artist');
  var vis=0; document.querySelectorAll('#stationsGrid > *').forEach(function(e){ if(getComputedStyle(e).display!=='none' && !e.matches('.lib-tabs,.sec-filter,.lib-toolbar,.cfp-solo,.cfp-host')) vis++; });
  var names=Array.from(document.querySelectorAll('.cfp-host .cf-cover')).length;
  return { on: document.body.classList.contains('cfp-on'), ok: document.body.classList.contains('cfp-ok'), btn: br?{l:Math.round(br.left),t:Math.round(br.top),r:Math.round(br.right),b:Math.round(br.bottom),w:Math.round(br.width),h:Math.round(br.height),lit:btn.classList.contains('on'),parent:btn.parentElement.className.slice(0,22)}:null,
    host: hr?{t:Math.round(hr.top),b:Math.round(hr.bottom)}:null, pbTop:Math.round(pr.top), covers:names, cap:cap?cap.textContent:null, sub:sub?sub.textContent:null, hiddenExtras:vis, tabsVisible: !!tr && tr.height>0,
    scrollY:Math.round(scrollY), w:innerWidth }; })()"""
FIRST = {
 'playlists': "(()=>{ var t=document.querySelector('#stationsGrid > .tile[data-entity=\"playlist\"] .tile-name'); return t?t.textContent:null; })()",
 'zen': "(()=>{ var t=document.querySelector('#stationsGrid .zen-row-tiles > .tile .tile-name'); return t?t.textContent:null; })()",
 'genres': "(()=>{ var t=document.querySelector('#stationsGrid .gb-grid > .gb-card .gb-card-name'); return t?t.textContent:null; })()",
 'audiobooks': "(()=>{ var t=document.querySelector('#stationsGrid .gb-grid > .gb-card .gb-card-name'); return t?t.textContent:null; })()",
}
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
                await ev(pg, "openLibTab('%s'); 1" % tab); await pg.wait_for_timeout(1300)
                G0 = await pg.evaluate(GEO)
                first = await pg.evaluate(FIRST[tab])
                bt = G0['btn']
                check(G0['ok'] and bt and bt['w'] > 30 and bt['h'] > 30 and bt['r'] <= G0['w'] and bt['l'] >= 0 and bt['t'] > 0, T + '%s: button offered and on screen %s' % (tab, bt))
                await pg.screenshot(path=f'{shots}/cfptab-{theme}-{tab}-0-grid.png')
                await pg.click('body.cfp-ok .sf-cfbtn'); await pg.wait_for_timeout(1400)
                G1 = await pg.evaluate(GEO)
                check(G1['on'] and G1['btn'] and G1['btn']['lit'], T + '%s: on, button lit' % tab)
                check(G1['covers'] >= 2 and G1['hiddenExtras'] == 0, T + '%s: covers drawn, page content hidden (%s covers, %s leftovers)' % (tab, G1['covers'], G1['hiddenExtras']))
                check(G1['host'] and G1['host']['b'] <= G1['pbTop'] + 1 and G1['host']['b'] - G1['host']['t'] > 250 and G1['tabsVisible'], T + '%s: row above the player bar %s pb=%s' % (tab, G1['host'], G1['pbTop']))
                check(first and G1['cap'] == first, T + '%s: first cover is the first tile (%r vs %r)' % (tab, G1['cap'], first))
                await pg.screenshot(path=f'{shots}/cfptab-{theme}-{tab}-1-flow.png')
                # swipe on, then tap the middle cover
                hb = G1['host']
                await pg.mouse.move(180, hb['t'] + (hb['b'] - hb['t']) * 0.35); await pg.mouse.down(); await pg.mouse.move(70, hb['t'] + (hb['b'] - hb['t']) * 0.35, steps=8); await pg.mouse.up(); await pg.wait_for_timeout(1000)
                G2 = await pg.evaluate(GEO)
                check(G2['cap'] != G1['cap'], T + '%s: swipe moves on (%r -> %r)' % (tab, G1['cap'], G2['cap']))
                await pg.screenshot(path=f'{shots}/cfptab-{theme}-{tab}-2-moved.png')
                moved = G2['cap']
                c = await pg.evaluate("(()=>{ var e=document.querySelector('.cfp-host .cf-cover.cf-center'); var r=e.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; })()")
                await pg.mouse.click(c[0], c[1]); await pg.wait_for_timeout(1500)
                after = await pg.evaluate("({ tabs: !!document.querySelector('#stationsGrid > .lib-tabs'), heading: document.getElementById('stationsHeading').textContent, cls: document.body.className, np: document.getElementById('nowPlayingScreen').style.display, nowName: (window.currentStation&&currentStation.name)||null, flow: !!document.querySelector('.cfp-host .cf-cover'), zen: !!(document.getElementById('zenScreen') && document.getElementById('zenScreen').classList.contains('open')) })")
                opened = (not after['tabs']) or after['np'] == 'flex' or after['nowName'] is not None or after['heading'] != 'Library' or after['zen']
                check(opened, T + '%s: tapping the middle cover does what its tile does %s' % (tab, {k: after[k] for k in ('tabs', 'heading', 'np', 'nowName')}))
                await pg.screenshot(path=f'{shots}/cfptab-{theme}-{tab}-3-opened.png')
                if after['zen']:
                    await ev(pg, "zenClose(); 1"); await pg.wait_for_timeout(900)
                    G3 = await pg.evaluate(GEO)
                    check(G3['on'] and G3['covers'] >= 2 and G3['cap'] == moved, T + '%s: closing the Zen player returns to the same preset (%r -> %r)' % (tab, moved, G3['cap']))
                    await ev(pg, "(window.zenStop||function(){})(); 1")
                elif not after['tabs']:
                    if after['np'] == 'flex': await ev(pg, "closeNowPlaying && closeNowPlaying(true); 1"); await pg.wait_for_timeout(600)
                    bb = await pg.query_selector('#detailBackBtn')
                    if bb and await bb.is_visible(): await bb.click(); await pg.wait_for_timeout(1500)
                    G3 = await pg.evaluate(GEO)
                    check(G3['on'] and G3['covers'] >= 2 and G3['cap'] == moved, T + '%s: Back returns to Cover Flow on the same item (%r -> %r)' % (tab, moved, G3['cap']))
                    await pg.screenshot(path=f'{shots}/cfptab-{theme}-{tab}-4-back.png')
                else:
                    await ev(pg, "openLibTab('%s'); 1" % tab); await pg.wait_for_timeout(1200)
                await pg.click('body.cfp-ok .sf-cfbtn'); await pg.wait_for_timeout(1000)
                G4 = await pg.evaluate(GEO)
                check(not G4['on'] and G4['covers'] == 0, T + '%s: off, grid back' % tab)
                # leave it off for the next tab
            check(not errs, T + 'no page errors %s' % errs[:3])
            await ctx.close()
        await b.close()
    print('ALL PASSED' if not fails else 'FAILED %s' % [f[:140] for f in fails])
    raise SystemExit(1 if fails else 0)
asyncio.run(main())
