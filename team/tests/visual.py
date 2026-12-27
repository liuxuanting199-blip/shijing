"""Browser regression for the studio shell. Only reads data, no generation or financial actions."""
from playwright.sync_api import sync_playwright, expect
from pathlib import Path
import sys

live = '--live' in sys.argv
base = 'http://127.0.0.1:' + ('18380' if live else '19480') + '/'
creds = dict(x.split('=', 1) for x in Path('.runtime/first-login.txt').read_text().splitlines())
errors = []
out = Path('.runtime')
with sync_playwright() as pl:
    br = pl.chromium.launch(channel='msedge', headless=True)
    p = br.new_page(viewport={'width':1440,'height':960})
    p.on('pageerror',lambda e: (print('ERROR', str(e),flush=True),errors.append(str(e))))
    p.set_default_timeout(7000)
    if not live and '--preview' in sys.argv:
        for file in ('team.js','team.css','aura.svg'):
            p.route('**/'+file,lambda route: route.fulfill(path='src/main/resources/static/'+route.request.url.rsplit('/',1)[-1]))
    def click(label):
        p.get_by_role('button',name=label,exact=True).first.click()
    def snap(name):
        p.wait_for_timeout(420)
        width=p.evaluate('document.documentElement.scrollWidth - innerWidth')
        if width>1:
            errors.append((name,width))
            print(name,width,p.evaluate("""Array.from(document.querySelectorAll('body *')).filter(e=>e.getBoundingClientRect().right>innerWidth+1).slice(0,10).map(e=>[e.tagName,e.className?.toString(),Math.round(e.getBoundingClientRect().right)])"""),flush=True)
        p.screenshot(path=out/('ui-'+name+'.png'),full_page=False)
    p.goto(base)
    p.locator('#user').wait_for()
    snap('login')
    p.get_by_label('团队账号').fill('owner')
    p.get_by_label('密码',exact=True).fill(creds['owner'])
    click('登录')
    p.locator('.pHero').wait_for()
    p.wait_for_timeout(800)
    snap('home')
    click('播放样片')
    expect(p.locator('.filmBox video')).to_have_js_property('readyState',4)
    p.keyboard.press('Escape')
    p.keyboard.press('Control+k')
    box=p.locator('.studioOverlay input')
    expect(box).to_be_focused()
    box.fill('LENTO-OAT-S')
    p.locator('.finder').first.click()
    p.locator('.rail').first.wait_for()
    expect(p.locator('.variants .sel')).to_contain_text('LENTO-OAT-S')
    snap('catalog')
    click('全局搜索')
    box.fill('LENTO-BLK-L')
    box.press('Enter')
    expect(p.locator('.variants .sel')).to_contain_text('LENTO-BLK-L')
    click('切换导航')
    expect(p.locator('.frame')).to_have_class(__import__('re').compile('railMini'))
    click('切换导航')
    for k,label in [('flows','创作与审核'),('reference','参考拆解'),('wallet','套餐与积分'),('cash','收益结算'),('members','团队'),('desk','工作台')]:
        click(label)
        snap(k)
    for w in (1024,768,390):
        p.set_viewport_size({'width':w,'height':844})
        snap('home'+str(w))
    for k,label in [('catalog','商品资产'),('flows','创作与审核'),('reference','参考拆解'),('wallet','套餐与积分'),('cash','收益结算'),('members','团队'),('social','视频图文')]:
        click('切换导航')
        click(label)
        snap('small-'+k)
    click('配方库')
    snap('small-recipes')
    br.close()
assert not errors,errors
print('OK navigation, search, sample playback, responsive checks')

