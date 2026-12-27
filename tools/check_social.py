"""Browser acceptance using an isolated local workspace and local Qwen."""
from pathlib import Path
import time, sys, subprocess, secrets, os, json, urllib.request,zipfile
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright,expect

def check(base):
    with sync_playwright() as pw:
        b=pw.chromium.launch(channel='chrome',headless=True)
        page=b.new_page(viewport={'width':1400,'height':980})
        page.set_default_timeout(12000)
        failures=[]
        page.on('pageerror',lambda e:failures.append(str(e)))
        page.on('response',lambda r: print(r.status,r.url,flush=True) if r.status>=400 else None)
        btn=lambda name:page.get_by_role('button',name=name,exact=True)
        loc=page.locator
        def settled():
            expect(loc('.sjbusy')).to_have_count(0,timeout=190000)
            assert not loc('.sjerror').count(),loc('.sjerror').inner_text()
        try:
            page.goto(base)
            expect(loc('.pHero')).to_be_visible()
            assert loc('header').bounding_box()['y'] < loc('.pHero').bounding_box()['y']
            page.screenshot(path='commerce-home.png',full_page=True)
            btn('视频图文').click()
            expect(loc('.sjintro')).to_be_visible()
            page.screenshot(path='social-home.png',full_page=True)
            page.set_viewport_size({'width':390,'height':844})
            print('mobile',page.evaluate('document.documentElement.scrollWidth'),flush=True)
            page.screenshot(path='social-mobile.png',full_page=True)
            page.set_viewport_size({'width':1400,'height':980})
            btn('配方库').click()
            expect(loc('.recipegrid button')).to_have_count(199)
            loc('.find input').fill('观点解读')
            loc('.recipegrid button').first.click()
            btn('短视频').click()
            page.get_by_label('创作要求').fill('给每天上班的人分享通勤包整理方法。燕麦白帆布、焦糖色提手，展示手账、耳机与钥匙，结尾回到日常通勤。')
            loc('.filebar input').first.set_input_files('assets/demo.mp4')
            expect(loc('.sjmedia img')).to_have_count(1)
            with TemporaryDirectory(dir='.') as photo_dir:
                photos=[Path(photo_dir)/f'demo{i}.jpg' for i in range(1,5)]
                for path in photos:
                    with urllib.request.urlopen(base+'api/images/'+path.stem) as r:
                        path.write_bytes(r.read())
                loc('.filebar input').last.set_input_files(photos)
                settled()
                expect(loc('.sjmedia img')).to_have_count(5)
            btn('生成可编辑工程').click()
            settled()
            expect(loc('.seq')).to_have_count(4)
            expect(loc('.sjcanvas img')).to_be_visible()
            print('DRAFT',loc('.rewrite').last.inner_text(),flush=True)
            page.get_by_label('AI 重写锁定').check()
            title=page.get_by_label('标题',exact=True)
            original=title.input_value()
            loc('.rewrite textarea').fill('改为更简洁的口语')
            btn('重写未锁定文案').click()
            settled()
            assert title.input_value()==original
            page.wait_for_timeout(800)
            page.screenshot(path='social-editor.png',full_page=True)
            btn('生成 MP4').click()
            settled()
            with page.expect_download() as d:loc('.resultrow a').click()
            d.value.save_as('social-demo.mp4')
            print('MP4',Path('social-demo.mp4').stat().st_size,flush=True)
            btn('返回画布').click()
            loc('.playback select').first.select_option('post')
            loc('.playback select').last.select_option('3:4')
            btn('复制').click()
            btn('下移').click()
            btn('删除').click()
            btn('图文与工程包').click()
            settled()
            with page.expect_download() as d:loc('.resultrow a').click()
            d.value.save_as('social-pages.zip')
            with zipfile.ZipFile('social-pages.zip') as z:
                assert all(x in z.namelist() for x in ['01.png','04.png','project.json'])
                Path('social-cover.png').write_bytes(z.read('01.png'))
            btn('我的工程').click()
            loc('.recipegrid button').first.click()
            settled()
            assert title.input_value()==original
            loc('.edright input[type=file]').set_input_files('assets/agent-demo.mp4')
            expect(loc('.edright input[type=number]')).to_be_visible()
            settled()
            btn('另存').click()
            settled()
            loc('select[aria-label=关联商品]').select_option('oat')
            btn('用此创意创建商品任务').click()
            btn('创建任务').click()
            expect(loc('.shotrow')).to_have_count(4,timeout=200000)
            for i,title in enumerate(['清晨，挎上通勤包','近看焦糖色提手','手账和耳机，各归其位','轻装走进日常']):
                page.get_by_label('审核标题'+str(i+1)).fill(title)
            page.get_by_label('已核实图片、授权与文案').check()
            btn('确认生成').click()
            expect(btn('提交成片复核')).to_be_visible(timeout=160000)
            with page.expect_download() as d:page.get_by_text('下载成片',exact=True).click()
            d.value.save_as('commerce-demo.mp4')
            btn('提交成片复核').click()
            loc('.pReview textarea').fill('请再确认商品配色')
            btn('退回').click()
            expect(btn('原片重提')).to_be_visible()
            btn('按意见创建新版').click()
            expect(loc('.backdrop textarea')).to_have_value(__import__('re').compile('请再确认商品配色。创意参考'))
            page.keyboard.press('Escape')
            loc('.pReview textarea').fill('已与实物核对')
            btn('原片重提').click()
            expect(btn('通过复核')).to_be_visible()
            loc('.pReview textarea').fill('字幕、配色及配乐确认')
            btn('通过复核').click()
            page.get_by_label('发布渠道').fill('本地验收')
            page.get_by_label('平台作品编号').fill('demo-01')
            btn('登记已发布作品').click()
            page.get_by_label('实收金额（元）').fill('36.42')
            page.get_by_label('收款凭证号').fill('test-01')
            btn('登记实收').click()
            expect(loc('.pReview h2')).to_contain_text('36.42')
            page.get_by_label('实收金额（元）').fill('99')
            page.get_by_label('收款凭证号').fill('test-01')
            btn('登记实收').click()
            expect(loc('.pReview .warn')).to_contain_text('已登记')
            btn('审核轨迹').click()
            expect(loc('.log')).to_have_count(6)
            page.keyboard.press('Escape')
            btn('工作台').click()
            expect(loc('.pCounts')).to_contain_text('36.42')
            page.screenshot(path='production.png',full_page=True)
            assert not failures,failures
            print('PASS')
        except Exception:
            print(failures,loc('body').inner_text()[:500])
            page.screenshot(path='problem.png',full_page=True)
            raise
        finally:b.close()

if __name__=='__main__':
    base="http://127.0.0.1:19380/"
    with TemporaryDirectory(dir='.') as home, open('social-integration.log','w') as log:
        env=dict(os.environ,SJ_PORT='19380',SJ_ENGINE_PORT='19381',SJ_TOKEN=secrets.token_hex(),SJ_HOME=str(Path(home).resolve()),PYTHONUTF8='1',LANGSMITH_TRACING='false',LANGCHAIN_TRACING_V2='false')
        procs=[]
        try:
            for cmd in [[sys.argv[1],'-m','uvicorn','engine.api:app','--port','19381','--host','127.0.0.1'],['java','-Dfile.encoding=UTF-8','-jar','target/shijing.jar']]:
                procs.append(subprocess.Popen(cmd,env=env,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW))
            for _ in range(38):
                if any(p.poll()!=None for p in procs):raise RuntimeError('Check social-integration.log')
                try:
                    with urllib.request.urlopen(base+'api/health',timeout=4) as r:
                        if json.load(r)['ready']:break
                except OSError:time.sleep(1)
            else:raise RuntimeError('Startup timed out')
            check(base)
        finally:
            for p in procs:p.terminate()
            for p in procs:p.wait(timeout=12)


