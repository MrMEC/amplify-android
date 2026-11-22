"""Build 729: Cover Flow has its own page under Appearance (after Theme Settings); the Carousel page keeps only the choice;
Shadow transparency is back; the preview is the carousel at real size (1:1 with Home). 327x709 dpr 3.3, dark and light."""
import sys as _nsys, os as _nos; _nsys.path.insert(0, _nos.path.dirname(_nos.path.abspath(__file__)))
exec(open(_nos.path.join(_nos.path.dirname(_nos.path.abspath(__file__)), '_cfp_base.py')).read())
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
            T = theme + ' '
            await ev(pg, "(function(){ try{ localStorage.setItem('radioPlayerCarousel', JSON.stringify({mode:'flow', size:'m', sizePx:200, tilt:66, reflect:true})); }catch(e){} return 1; })()")
            await pg.reload(); await pg.wait_for_timeout(2500)
            await pg.evaluate("""(function(){ var ov=document.getElementById('addMusicOverlay'); if(ov) ov.classList.add('open');
              var btn=document.getElementById('addMusicFolderBtn'); btn.disabled=false; btn.click(); })()""")
            for _ in range(60):
                await pg.wait_for_timeout(500)
                if await ev(pg, 'libraryTracks.length') >= len(files): break
            await pg.wait_for_timeout(800)
            for ti in (0, 3, 6, 9):
                await ev(pg, "playTrackInList(libraryTracks, libraryTracks[%d], 'x'); 1" % ti); await pg.wait_for_timeout(700)
            await ev(pg, "(function(){ try{ audio.pause(); }catch(e){} return 1; })()"); await pg.wait_for_timeout(500)
            # real size of Home's flow cover
            home = await pg.evaluate("(()=>{ var t=document.querySelector('#npHero .nph-slide'); var m=[].slice.call(document.querySelectorAll('#npHero .nph-slide')).map(function(e){return e.getBoundingClientRect().width;}); return Math.max.apply(null,m); })()")
            await ev(pg, "openSettings('appearance'); 1"); await pg.wait_for_timeout(700)
            order = await pg.evaluate("[].map.call(document.querySelectorAll('[data-set-page=\"appearance\"] .set-cat .set-cat-name'), function(e){return e.textContent;})")
            check(order[:3] == ['Home', 'Theme Settings', 'Cover Flow'], T + 'menu order %s' % order)
            await pg.screenshot(path=f'{shots}/cfset-{theme}-menu.png')
            await ev(pg, "showSettingsCat('appearance-coverflow'); 1"); await pg.wait_for_timeout(1500)
            st = await pg.evaluate("""(()=>{ var pgx=document.querySelector('[data-set-page="appearance-coverflow"]'); var vis=function(id){var e=document.getElementById(id); if(!e) return false; var r=e.getBoundingClientRect(); return r.width>0;};
              var s=document.querySelector('#npHero .nph-slide.nph-mid, #npHero .nph-slide'); var ws=[].map.call(document.querySelectorAll('#npHero .nph-slide'), function(e){return Math.round(e.getBoundingClientRect().width);});
              return { title:document.getElementById('settingsTitle')?document.getElementById('settingsTitle').textContent:null, inPage: pgx.contains(document.getElementById('carPreview')), has:['flowSizeRange','flowTiltRange','flowRadiusRange','flowReflTRange','flowShadeRange','flowReflectSelect','flowInfoSelect','cfInfoSelect'].map(function(i){return [i, !!document.getElementById(i) && pgx.contains(document.getElementById(i))];}), ws:ws, ph:Math.round(document.getElementById('carPreview').getBoundingClientRect().height), mode:JSON.parse(localStorage.getItem('radioPlayerCarousel')||'{}').mode }; })()""")
            check(st['inPage'] and all(x[1] for x in st['has']), T + 'Cover Flow page holds the preview and every setting %s' % st['has'])
            check(st['mode'] == 'flow', T + 'carousel setting untouched %s' % st['mode'])
            await pg.screenshot(path=f'{shots}/cfset-{theme}-page.png')
            # the preview stays put while the settings scroll under it
            top0 = await pg.evaluate("Math.round(document.getElementById('carPreview').getBoundingClientRect().top)")
            await pg.evaluate("(()=>{ var p=document.getElementById('settingsPanel'); p.scrollTop = 220; })()"); await pg.wait_for_timeout(500)
            top1 = await pg.evaluate("Math.round(document.getElementById('carPreview').getBoundingClientRect().top)")
            await pg.evaluate("document.getElementById('settingsPanel').scrollTop = 400"); await pg.wait_for_timeout(400)
            top2 = await pg.evaluate("Math.round(document.getElementById('carPreview').getBoundingClientRect().top)")
            sc = await pg.evaluate("document.getElementById('settingsPanel').scrollTop")
            check(sc > 50 and abs(top1 - 56) <= 2 and abs(top2 - top1) <= 1, T + 'Cover Flow preview sticks under the back arrow while scrolling (%s -> %s -> %s, scrolled %s)' % (top0, top1, top2, sc))
            await pg.screenshot(path=f'{shots}/cfset-{theme}-scrolled.png')
            await pg.evaluate("document.getElementById('settingsPanel').scrollTop = 0")
            # shadow slider changes the side shade
            sh0 = await pg.evaluate("[].map.call(document.querySelectorAll('#npHero .nph-slide'), function(e){return parseFloat(e.style.getPropertyValue('--flow-shade')||0);}).filter(function(x){return x>0;}).slice(0,3)")
            await pg.evaluate("(()=>{var r=document.getElementById('flowShadeRange'); r.value='100'; r.dispatchEvent(new Event('input',{bubbles:true}));})()"); await pg.wait_for_timeout(700)
            sh1 = await pg.evaluate("[].map.call(document.querySelectorAll('#npHero .nph-slide'), function(e){return parseFloat(e.style.getPropertyValue('--flow-shade')||0);}).filter(function(x){return x>0;}).slice(0,3)")
            check(len(sh0) > 0 and len(sh1) == 0, T + 'Shadow transparency 100%% removes the side shade %s -> %s' % (sh0, sh1))
            await pg.evaluate("(()=>{var r=document.getElementById('flowShadeRange'); r.value='0'; r.dispatchEvent(new Event('input',{bubbles:true}));})()"); await pg.wait_for_timeout(500)
            bx = lambda: pg.evaluate("(()=>{ var a=document.querySelector('#npHero .nph-slide .nph-art'); return a ? getComputedStyle(a).boxShadow : null; })()")
            b0 = await bx()
            await pg.evaluate("(()=>{var r=document.getElementById('flowBoxRange'); r.value='100'; r.dispatchEvent(new Event('input',{bubbles:true}));})()"); await pg.wait_for_timeout(500)
            b1 = await bx()
            await pg.evaluate("(()=>{var r=document.getElementById('flowBoxRange'); r.value='50'; r.dispatchEvent(new Event('input',{bubbles:true}));})()"); await pg.wait_for_timeout(500)
            b2 = await bx()
            check(b0 and 'rgba(0, 0, 0, 0.45)' in b0 and b1 and 'rgba(0, 0, 0, 0)' in b1 and b2 and '0.22' in b2, T + 'Cover shadow transparency 0/100/50%%: %s | %s | %s' % (b0, b1, b2))
            await pg.evaluate("(()=>{var r=document.getElementById('flowBoxRange'); r.value='0'; r.dispatchEvent(new Event('input',{bubbles:true}));})()"); await pg.wait_for_timeout(400)
            # carousel page: no flow options, preview real size
            await ev(pg, "showSettingsCat('home-carousel'); 1"); await pg.wait_for_timeout(1500)
            c = await pg.evaluate("""(()=>{ var pgx=document.querySelector('[data-set-page="home-carousel"]'); var ws=[].map.call(document.querySelectorAll('#npHero .nph-slide'), function(e){return Math.round(e.getBoundingClientRect().width);});
              return { flowOpts: !!pgx.querySelector('#carouselFlowOpts'), inPage: pgx.contains(document.getElementById('carPreview')), ws:ws, sw:!!pgx.querySelector('#carouselSwitch [data-carousel-opt="flow"]') }; })()""")
            check(not c['flowOpts'] and c['sw'] and c['inPage'], T + 'Carousel page keeps only the choices %s' % c)
            await pg.screenshot(path=f'{shots}/cfset-{theme}-carousel.png')
            await ev(pg, "closeSettings(); 1"); await pg.wait_for_timeout(900)
            home2 = await pg.evaluate("(()=>{ var m=[].slice.call(document.querySelectorAll('#npHero .nph-slide')).map(function(e){return e.getBoundingClientRect().width;}); return Math.max.apply(null,m); })()")
            check(abs(home2 - home) < 2, T + 'Home carousel the same size as before settings (%s vs %s)' % (home, home2))
            check(not errs, T + 'no page errors %s' % errs)
            await ctx.close()
        await b.close()
asyncio.run(main())
