"""Isolated UI smoke run, invoked from project root after packaging."""
from pathlib import Path
import time, sys, subprocess, secrets, os, json, urllib.request
from playwright.sync_api import sync_playwright,expect
from tempfile import TemporaryDirectory

def check(base):
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True)
        page=browser.new_page(viewport={"width":1400,"height":930})
        page.set_default_timeout(12000)
        failures=[]
        page.on('pageerror',lambda e:failures.append(str(e)))
        page.on('response',lambda r:print(r.status,r.url,flush=True) if r.status>=400 else None)
        page.goto(base+'#reference')
        btn=lambda name:page.get_by_role('button',name=name,exact=True)
        try:
            btn('分析通勤包示例').click()
            expect(page.locator('.refShots article')).to_have_count(4)
            if '--vision' in sys.argv:
                page.get_by_label('分析时请本地模型建议构图').check()
            page.get_by_label('选择本地 MP4').set_input_files('assets/agent-demo.mp4')
            expect(page.locator('.refLab section h2')).to_have_text('agent-demo.mp4',timeout=135000)
            if '--vision' in sys.argv:
                expect(page.locator('.refNote')).to_contain_text('Token')
            expect(page.locator('.refShots article')).to_have_count(4)
            page.get_by_label('目标规格').select_option("black")
            expect(page.locator('.refShots')).to_contain_text('需要补图')
            page.get_by_label('目标规格').select_option("oat")
            page.get_by_label('场景秒数').select_option(label='2 秒')
            expect(btn('按此节奏创作')).to_be_disabled()
            page.get_by_label('功能秒数').select_option(label='5 秒')
            expect(btn('按此节奏创作')).to_be_enabled()
            page.screenshot(path='lab.png',full_page=True)
            page.set_viewport_size({'width':390,'height':844})
            assert page.evaluate("document.documentElement.scrollWidth")<=390
            page.screenshot(path='mobile.png',full_page=True)
            page.set_viewport_size({'width':1400,'height':930})
            with page.expect_download() as d:btn('下载拍摄单').click()
            plan=json.loads(d.value.path().read_text('utf8'))
            assert [s['seconds'] for s in plan['shots']]==[2,4,5,4]
            btn('按此节奏创作').click()
            if '--vision' not in sys.argv:
                page.locator('.formpanel select').select_option('manual')
            btn('创建任务').click()
            expect(page.locator('.shotrow')).to_have_count(4,timeout=210000)
            for i,(sec,title) in enumerate(zip([2,4,5,4],['晨光里，轻装出门','焦糖色的细节','随身小物，各有位置','今天就带它出门'])):
                expect(page.locator('.shotrow').nth(i)).to_contain_text(str(sec)+' 秒')
                page.get_by_label('审核标题'+str(i+1)).fill(title)
            page.get_by_label('已核实图片、授权与文案').check()
            btn('确认生成').click()
            expect(page.locator('.finished video')).to_be_visible(timeout=140000)
            with page.expect_download() as d:page.get_by_text("下载成片",exact=True).click()
            d.value.save_as('reference-demo.mp4')
            assert Path('reference-demo.mp4').stat().st_size>100000
            assert not failures,failures
            print('PASS reference > checklist > SKU > approval > video',flush=True)
        except Exception:
            print('errors',failures,page.locator('body').inner_text()[:850])
            raise
        finally:
            browser.close()

if __name__=='__main__':
    base="http://127.0.0.1:19380/"
    with TemporaryDirectory(dir='.') as home, open('integration.log','w') as log:
        env=dict(os.environ,SJ_PORT='19380',SJ_ENGINE_PORT='19381',SJ_TOKEN=secrets.token_hex(),SJ_HOME=str(Path(home).resolve()),PYTHONUTF8='1',LANGSMITH_TRACING='false',LANGCHAIN_TRACING_V2='false')
        procs=[]
        try:
            for cmd in [[sys.argv[1],'-m','uvicorn','engine.api:app','--port','19381','--host','127.0.0.1'],['java','-Dfile.encoding=UTF-8','-jar','target/shijing.jar']]:
                procs.append(subprocess.Popen(cmd,env=env,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW))
            for _ in range(38):
                if any(p.poll()!=None for p in procs):raise RuntimeError('Check integration.log')
                try:
                    with urllib.request.urlopen(base+'api/health',timeout=4) as r:
                        if json.load(r)['ready']:break
                except OSError:time.sleep(1)
            else:raise RuntimeError('Startup timed out')
            check(base)
        finally:
            for p in procs:p.terminate()
            for p in procs:p.wait(timeout=12)
