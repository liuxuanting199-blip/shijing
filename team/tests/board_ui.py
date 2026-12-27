"""Check production board end to end. Fixed local ports, no real orders or cloud calls."""
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from zipfile import ZipFile
import sys
import json

interview='--interview' in sys.argv
live='--live' in sys.argv
base='http://127.0.0.1:'+('18480' if interview else '18380' if live else '19480')+'/'
folder=Path('.runtime/interview' if interview else '.runtime')
creds=dict(x.split('=',1) for x in (folder/'first-login.txt').read_text().splitlines())
with sync_playwright() as pl:
    br=pl.chromium.launch(channel='msedge',headless=True)
    errors=[]
    def open_board(role):
        p=br.new_page(viewport={'width':1440,'height':1000})
        p.set_default_timeout(11000)
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.goto(base)
        p.get_by_label('团队账号').fill(role)
        p.get_by_label('密码',exact=True).fill(creds[role])
        p.get_by_role('button',name='登录',exact=True).click()
        p.locator('.shopstrip').wait_for()
        if not interview:
            p.get_by_role('button',name='制片看板',exact=True).click()
        p.locator('.boardKpi').wait_for()
        p.wait_for_timeout(700)
        expect(p.locator('.board .warn')).to_have_count(0)
        return p

    def snap(p,name):
        p.wait_for_timeout(350)
        p.screenshot(path=folder/('board-'+name+'.png'))
        assert p.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    p=open_board('owner')
    snap(p,'home')
    if not live:
        rows=p.locator('.jobRow')
        if interview:
            assert rows.count()>=6
            p.get_by_label('筛选制片任务').fill('BLK-L')
            expect(rows.first).to_contain_text('LENTO-BLK-L')
            p.get_by_label('筛选制片任务').fill('')
        p.get_by_role('button',name='已过审',exact=True).click()
        rows.filter(has_text='已登记发布').first.click()
        p.locator('.trail').first.wait_for()
        p.locator('.filmFacts video').evaluate('v=>{v.muted=true;return v.play()}')
        p.wait_for_timeout(800)
        assert p.locator('.filmFacts video').evaluate('v=>v.currentTime')>0
        p.locator('.filmFacts video').evaluate('v=>v.pause()')
        p.locator('.captionRow').nth(2).click()
        assert p.locator('.filmFacts video').evaluate('v=>v.currentTime')>=4
        snap(p,'trace')
        with p.expect_download() as download:
            p.get_by_role('button',name='下载交付包').click()
        with ZipFile(download.value.path()) as z:
            assert json.loads(z.read('manifest.json'))['duration']==15
        p.locator('.toast').wait_for(state='hidden')
        p.keyboard.press('Escape')
        expect(p.locator('.boardDrawer')).to_have_count(0)
        p.get_by_role('button',name='全部任务',exact=True).click()
        if interview:
            p.get_by_role('button',name='待我处理',exact=True).click()
            rows.filter(has_text='待复核成片').first.click()
            p.locator('.drawerFoot .solid').click()
            expect(p.locator('.pReview textarea')).to_be_visible()
            p.get_by_role('button',name='制片看板',exact=True).click()
            p.get_by_role('button',name='全部任务',exact=True).click()
        for width in (1024,768,390):
            p.set_viewport_size({'width':width,'height':844})
            snap(p,str(width))
        rows.first.click()
        snap(p,'mobile-drawer')
        p.keyboard.press('Escape')
        rev=open_board('reviewer')
        rev.get_by_role('button',name='已过审',exact=True).click()
        rev.locator('.jobRow').first.click()
        expect(rev.locator('.trail').first).to_be_visible()
        expect(rev.get_by_role('button',name='下载交付包')).to_have_count(0)
        if interview:
            ed=open_board('editor')
            ed.get_by_role('button',name='待我处理',exact=True).click()
            ed.locator('.jobRow').filter(has_text='分镜退回').first.click()
            ed.locator('.drawerFoot .solid').click()
            expect(ed.locator('.shotrow').first).to_be_visible()
    br.close()
    assert not errors, errors
    print('PASS board UI',base)
