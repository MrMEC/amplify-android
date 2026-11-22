"""Build 721: Cover Flow in the upright Library (Mark: option A, layout 1). A button beside the filter box on Albums and
Artists swaps the grid for Cover Flow under the tabs, filter and sort row; sideways the full-screen Cover Flow takes over on the
same album, and turning back brings the page's Cover Flow back. Run: python3 tests/test_cf_portrait.py (screenshots in /tmp/claude-0/t/shots)"""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__)))
exec(open(_nos.path.join(_nos.path.dirname(_nos.path.abspath(__file__)), '_cfp_base.py')).read())

LAYOUT = """(()=>{ function r(q){var e=document.querySelector(q); if(!e) return null; var b=e.getBoundingClientRect(); return {l:Math.round(b.left),t:Math.round(b.top),w:Math.round(b.width),h:Math.round(b.height),r:Math.round(b.right),b:Math.round(b.bottom),d:getComputedStyle(e).display}; }
  var host=document.querySelector('.cfp-host');
  var tiles=document.querySelectorAll('#stationsGrid > .tile'); var vis=0; tiles.forEach(function(t){ if(getComputedStyle(t).display!=='none') vis++; });
  var pb=document.querySelector('.player-bar'), nav=document.querySelector('.mobile-nav');
  return { cls:['cfp-ok','cfp-on'].filter(function(c){return document.body.classList.contains(c);}), btn:r('#secFilter .sf-cfbtn'), input:r('#secFilterInput'), host:r('.cfp-host'),
    tabs:r('#stationsGrid > .lib-tabs'), filter:r('#secFilter'), tool:r('#stationsGrid > .lib-toolbar'), pb:r('.player-bar'), nav:r('.mobile-nav'),
    tilesVisible:vis, covers: host?host.querySelectorAll('.cf-cover').length:0, scrollY:Math.round(scrollY), docH:document.documentElement.scrollHeight, winH:innerHeight,
    on: document.querySelector('#secFilter .sf-cfbtn') && document.querySelector('#secFilter .sf-cfbtn').classList.contains('on') }; })()"""
CENTER = "(()=>{ var s=window.__cfpState(); return s; })()"
async def rot(pg, land):
    await pg.set_viewport_size({'width': 844, 'height': 390} if land else {'width': 390, 'height': 844})
    await pg.wait_for_timeout(1500)

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for theme in ['dark', 'light']:
            ctx = await b.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2, is_mobile=True, has_touch=True, color_scheme=theme)
            await ctx.add_init_script(MOCK); await ctx.add_init_script(AUTO_NOTICE)
            pg = await ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
            await pg.goto(f'http://127.0.0.1:{PORT}/index.html'); await pg.wait_for_timeout(2500)
            await pg.evaluate("""(function(){ var ov=document.getElementById('addMusicOverlay'); if(ov) ov.classList.add('open');
              var btn=document.getElementById('addMusicFolderBtn'); btn.disabled=false; btn.click(); })()""")
            for _ in range(60):
                await pg.wait_for_timeout(500)
                if await ev(pg, 'libraryTracks.length') >= len(files): break
            await pg.wait_for_timeout(1000)
            T = theme + ': '
            await ev(pg, "openLibTab('albums'); 1"); await pg.wait_for_timeout(900)
            L0 = await pg.evaluate(LAYOUT)
            check('cfp-ok' in L0['cls'] and 'cfp-on' not in L0['cls'], T + 'Albums: button offered, grid showing %s' % L0['cls'])
            bt = L0['btn']; inp = L0['input']
            check(bt and bt['w'] == 46 and bt['h'] == 46 and bt['d'] != 'none', T + 'button 46x46 %s' % bt)
            check(bt and inp and bt['l'] >= inp['r'] - 1 and abs(bt['t'] - inp['t']) <= 1 and bt['r'] <= L0['filter']['r'], T + 'beside the filter box, level with it %s %s' % (bt, inp))
            check(L0['tilesVisible'] >= 4, T + 'grid tiles visible %s' % L0['tilesVisible'])
            await pg.screenshot(path=f'{shots}/cfp-{theme}-1-grid.png')
            await ev(pg, "openLibTab('songs'); 1"); await pg.wait_for_timeout(700)
            L1 = await pg.evaluate(LAYOUT)
            check('cfp-ok' not in L1['cls'] and (not L1['btn'] or L1['btn']['d'] == 'none'), T + 'no button on Songs %s' % L1['cls'])
            await ev(pg, "openLibTab('albums'); 1"); await pg.wait_for_timeout(700)
            await pg.click('#secFilter .sf-cfbtn'); await pg.wait_for_timeout(1300)
            L2 = await pg.evaluate(LAYOUT)
            check('cfp-on' in L2['cls'] and L2['on'], T + 'Cover Flow on, button lit %s' % L2['cls'])
            check(L2['tilesVisible'] == 0 and L2['covers'] >= 3, T + 'grid gone, covers drawn %s/%s' % (L2['tilesVisible'], L2['covers']))
            h = L2['host']
            check(h and h['t'] >= L2['tool']['b'] - 2 and h['b'] <= L2['pb']['t'] and h['h'] > 300, T + 'row under the sort row, above the player bar %s toolbar=%s pb=%s' % (h, L2['tool'], L2['pb']))
            check(L2['tabs']['d'] != 'none' and L2['filter']['d'] != 'none' and L2['tool']['d'] != 'none', T + 'tabs, filter and sort row stay')
            check(L2['scrollY'] == 0 and L2['docH'] <= L2['winH'] + 200, T + 'page does not scroll away %s %s' % (L2['scrollY'], L2['docH']))
            await pg.screenshot(path=f'{shots}/cfp-{theme}-2-flow.png')
            st = await pg.evaluate(CENTER)
            check(st['on'] and st['open'] and st['cur'] and st['cur']['order'] == 'album', T + 'state %s' % st['cur'])
            first = st['cur']['key']
            # swipe to the next album
            hb = h
            await pg.evaluate("(()=>{ var cf=document.querySelector('.cfp-host .cf'); cf.focus(); })()")
            await pg.mouse.move(195, hb['t'] + hb['h'] * 0.35); await pg.mouse.down(); await pg.mouse.move(80, hb['t'] + hb['h'] * 0.35, steps=8); await pg.mouse.up(); await pg.wait_for_timeout(900)
            st2 = await pg.evaluate(CENTER)
            check(st2['cur']['key'] != first, T + 'swipe moves on %s -> %s' % (first, st2['cur']['key']))
            # filter narrows the row
            await pg.fill('#secFilterInput', 'zed'); await pg.wait_for_timeout(900)
            n = await pg.evaluate("window.__cfpState().cur && document.querySelectorAll('.cfp-host .cf-cover').length")
            names = await pg.evaluate("Array.from(document.querySelectorAll('.cfp-host .cf-cap.on .cf-cap-title')).map(e=>e.textContent)")
            check(n == 2, T + 'filter "zed" leaves Zed\'s two albums, got %s %s' % (n, names))
            await pg.screenshot(path=f'{shots}/cfp-{theme}-3-filtered.png')
            await pg.fill('#secFilterInput', 'qqqq'); await pg.wait_for_timeout(700)
            msg = await pg.evaluate("(function(){ var e=document.querySelector('.cfp-host .cf-empty'); return e && getComputedStyle(e).display!=='none' ? e.textContent : null; })()")
            check(msg == 'No albums match', T + 'nothing matches -> message %s' % msg)
            await pg.fill('#secFilterInput', ''); await pg.wait_for_timeout(700)
            # tap the middle cover: tracks
            await pg.evaluate("(()=>{ var i=document.getElementById('secFilterInput'); if(i) i.blur(); })()"); await pg.wait_for_timeout(700)
            c = await pg.evaluate("(()=>{ var e=document.querySelector('.cfp-host .cf-cover.cf-center'); var r=e.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; })()")
            await pg.mouse.click(c[0], c[1]); await pg.wait_for_timeout(900)
            pn = await pg.evaluate("(()=>{ var p=document.querySelector('.cfp-host .cf-panel'); var r=p.getBoundingClientRect(); return {open:p.classList.contains('open'), w:Math.round(r.width), l:Math.round(r.left), rr:Math.round(r.right), tracks:p.querySelectorAll('.cf-track').length}; })()")
            check(pn['open'] and pn['tracks'] == 2 and pn['l'] >= 0 and pn['rr'] <= 390, T + 'tap flips to the tracklist, inside the screen %s' % pn)
            await pg.screenshot(path=f'{shots}/cfp-{theme}-4-flipped.png')
            await pg.mouse.click(c[0], c[1]); await pg.wait_for_timeout(700)
            # sort change keeps Cover Flow
            # sideways: full-screen Cover Flow on the same album
            cur = (await pg.evaluate(CENTER))['cur']
            ptitle = await pg.evaluate("document.querySelector('.cfp-host .cf-cap.on .cf-cap-title').textContent")
            await rot(pg, True)
            S = await pg.evaluate("(()=>{ var s=document.getElementById('nowPlayingScreen'); var c=window.__h.ev('coverFlow._state(true)'); return { rot:document.body.classList.contains('rotate-lock'), la:s.classList.contains('la-open'), cf:c }; })()")
            land_center = S['cf']['center'] if S['cf'] else None
            check(S['rot'] and S['la'], T + 'sideways: full-screen Cover Flow opens %s' % {k: S[k] for k in ('rot', 'la')})
            ltitle = await pg.evaluate("(document.querySelector('#npLandAlbums .cf-cap.on .cf-cap-title')||{}).textContent")
            check(ltitle == ptitle and S['cf']['order'] == cur['order'], T + 'same album in front sideways %r vs %r' % (ptitle, ltitle))
            await pg.screenshot(path=f'{shots}/cfp-{theme}-5-land.png')
            await rot(pg, False)
            S2 = await pg.evaluate("(()=>{ return { rot:document.body.classList.contains('rotate-lock'), st: window.__cfpState(), on: document.body.classList.contains('cfp-on') }; })()")
            check(not S2['rot'] and S2['on'] and S2['st']['open'] and S2['st']['cur']['key'] == cur['key'], T + 'upright again: the page\'s Cover Flow, same album %s %s' % (S2['st']['cur'], cur['key']))
            await pg.screenshot(path=f'{shots}/cfp-{theme}-6-back.png')
            # caption opens the album page; back returns to Cover Flow
            cap = await pg.evaluate("(()=>{ var e=document.querySelector('.cfp-host .cf-caption'); var r=e.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; })()")
            await pg.mouse.click(cap[0], cap[1]); await pg.wait_for_timeout(1200)
            ao = await pg.evaluate("[document.body.classList.contains('album-open'), document.body.classList.contains('cfp-on')]")
            check(ao[0] and not ao[1], T + 'caption opens the album page %s' % ao)
            await pg.click("#detailBackBtn"); await pg.wait_for_timeout(1500)
            L3 = await pg.evaluate(LAYOUT)
            check('cfp-on' in L3['cls'] and L3['covers'] >= 3, T + 'back from the album: Cover Flow still on %s covers=%s' % (L3['cls'], L3['covers']))
            # Artists
            await ev(pg, "openLibTab('artists'); 1"); await pg.wait_for_timeout(1300)
            L4 = await pg.evaluate(LAYOUT); s4 = await pg.evaluate(CENTER)
            check('cfp-on' in L4['cls'] and L4['covers'] >= 3 and s4['cur'] and s4['cur']['order'] == 'artist', T + 'Artists: Cover Flow in artist order %s' % (s4['cur'],))
            await pg.screenshot(path=f'{shots}/cfp-{theme}-7-artists.png')
            await ev(pg, "openLibTab('songs'); 1"); await pg.wait_for_timeout(900)
            L5 = await pg.evaluate(LAYOUT)
            check('cfp-on' not in L5['cls'] and L5['tilesVisible'] + len(await pg.query_selector_all('.song-row')) > 0, T + 'Songs unaffected %s' % L5['cls'])
            await ev(pg, "openLibTab('albums'); 1"); await pg.wait_for_timeout(1200)
            # off again
            await pg.click('#secFilter .sf-cfbtn'); await pg.wait_for_timeout(900)
            L6 = await pg.evaluate(LAYOUT)
            check('cfp-on' not in L6['cls'] and L6['tilesVisible'] >= 4 and L6['covers'] == 0, T + 'toggle off: grid back %s' % L6['tilesVisible'])
            await pg.screenshot(path=f'{shots}/cfp-{theme}-8-off.png')
            # sideways Close turns it off for good
            await pg.click('#secFilter .sf-cfbtn'); await pg.wait_for_timeout(900)
            await rot(pg, True)
            await pg.click('#cfCloseBtn'); await pg.wait_for_timeout(900)
            await rot(pg, False)
            L7 = await pg.evaluate(LAYOUT)
            check('cfp-on' not in L7['cls'] and L7['tilesVisible'] >= 4, T + 'Close sideways leaves the grid up %s' % L7['cls'])
            check(not errs, T + 'no page errors %s' % errs[:3])
            await ctx.close()
        await b.close()
    print('ALL PASSED' if not fails else 'FAILED %s' % fails)
    raise SystemExit(1 if fails else 0)
asyncio.run(main())
