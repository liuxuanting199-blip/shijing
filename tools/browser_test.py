"""Run on a local studio with Ollama and Edge installed; creates a real demo movie."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import sys, time

def check(p):
    browser = p.chromium.launch(channel="msedge", headless=True)
    page = browser.new_page(viewport={"width":1440,"height":900})
    def await_media(prop,value):
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            if page.locator('video').evaluate("e=>e."+prop)>=value:
                return
            page.wait_for_timeout(150)
        raise AssertionError('Video not ready: '+prop)
    failures=[]
    page.on('pageerror',lambda err: failures.append(str(err)))
    page.on('console',lambda msg: failures.append(msg.text) if msg.type=='error' else None)
    page.set_default_timeout(12000)
    isolated='--isolated' in sys.argv
    home=Path('trial' if isolated else 'data')
    page.goto('http://127.0.0.1:19280/' if isolated else 'http://127.0.0.1:18280/',wait_until='domcontentloaded')
    page.wait_for_selector('article')
    assert page.locator("article").count()==4
    btn=lambda text:page.get_by_role('button',name=text,exact=True)
    page.locator('.play').click()
    await_media("currentTime",1.35)
    btn('暂停').click()
    page.locator('[title="预览静音"]').click()
    assert page.locator("video").evaluate("e=>e.muted")
    page.locator('[title="预览静音"]').click()
    btn('增加一秒').first.click()
    assert btn('生成视频').is_disabled()
    btn('减少一秒').first.click()
    page.locator("input[type=file]").set_input_files(home/"images/demo2.jpg")
    page.wait_for_selector('.photo img:not([src*="demo"])')
    before = page.locator('.photo img').first.get_attribute('src')
    page.locator("input[type=file]").set_input_files(home/"images/demo1.jpg")
    page.locator('.photo img[src="'+before+'"]').wait_for(state='detached')
    btn('视频设置').click()
    page.get_by_label('商品名称').fill('燕麦白 · 晨间漫步')
    btn('返回分镜').click()
    btn('AI 写文案').click()
    page.locator('textarea').fill('燕麦白帆布通勤托特包，焦糖色提手，细密车线。收纳手账、耳机和钥匙。顺序为早晨上肩，提手细节，收纳，定妆。')
    btn('生成文案').click()
    btn('应用四镜文案').wait_for(timeout=110000)
    print(page.locator('.dialog').inner_text(),flush=True)
    assert page.locator('.suggest').count()==4
    for line in page.locator('.suggest').all_inner_texts():
        assert '耐磨' not in line and '耐晒' not in line and '防水' not in line
    btn('应用四镜文案').click()
    page.get_by_label('镜头1主标题').fill('早安，今天也轻装')
    page.locator('.still').wait_for()
    await_media("duration",15)
    assert page.locator('.still').evaluate("async img=>{await img.decode();return img.naturalWidth}") == 540
    btn('查看上一版').click()
    assert page.locator('.play').is_visible()
    btn('查看草稿').click()
    assert page.locator('.still').is_visible()
    with page.expect_response(lambda r:r.url.endswith('/api/movies') and r.request.method=='POST') as response:
        btn('生成视频').click()
    m=response.value.json()
    assert m['plan']['shots'][0]['caption']=='早安，今天也轻装'
    mid=m['id']
    page.reload(wait_until='domcontentloaded')
    page.wait_for_selector('video[src$="'+mid+'"]',timeout=160000)
    await_media("readyState",2)
    page.locator('.play').click()
    await_media("currentTime",1.45)
    btn('暂停').click()
    with page.expect_download() as dl:
        page.get_by_role('link',name='下载视频').click()
    assert dl.value.path().read_bytes()==(home/'renders'/(mid+'.mp4')).read_bytes()
    btn('作品记录').click()
    page.locator('.record button').first.click()
    assert page.get_by_label('镜头1主标题').input_value()=='早安，今天也轻装'
    btn('恢复示例').click()
    page.locator('.dialog .solid').click()
    assert page.locator('h1').inner_text()=='燕麦白 · 通勤托特包'
    for width,height in [(1440,900),(1280,720),(390,844)]:
        page.set_viewport_size({'width':width,'height':height})
        page.wait_for_timeout(300)
        assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
        if '--screenshots' in sys.argv:page.screenshot(path=home/('view-'+str(width)+'.png'),full_page=True)
    assert not failures,failures
    print('Browser test OK, movie',mid)
    browser.close()

if __name__=='__main__':
    with sync_playwright() as p:
        check(p)
