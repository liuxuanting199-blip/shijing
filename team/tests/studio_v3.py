"""Isolated regression for manual categories, duplicate files, bin and multiline AI brief."""
from acceptance import login,check,post,uid,base
from playwright.sync_api import sync_playwright,expect
from pathlib import Path
import sys

root=Path(sys.argv[1]) if len(sys.argv)>1 else Path('../docs/LUMO-ORANGE')
files=sorted(root.glob('*.png'))
assert len(files)==4
staff=login('editor')
rev=login('reviewer')
n=uid()[:7].upper()
p=post(staff,'catalog/products',dict(name='落日蘑菇灯 '+n,brand='LUMO',active=True))
sku=post(staff,'catalog/skus',dict(product=p['id'],code='LUMO-'+n,active=True,color='柿子橙',spec='床头触控款',
  facts='床头暖光氛围｜橘红亮面半球灯罩｜轻触灯顶开灯｜奶白色喇叭形灯座'))
def media():
    return [m for m in check(staff.get('catalog'))['media'] if m['sku']==sku['id']]
angles=['场景','细节','功能','主图']
brief="""制作一条15秒竖屏家居种草短视频，主题是把日落搬进卧室。

开头用深蓝卧室中的橘色光晕制造悬念，吸引用户停留。
第二镜展示橘红色亮面灯罩与弧形细节。
第三镜展示手指触碰灯顶的使用方式。
最后展示完整蘑菇灯，留下温暖的品牌记忆。

文案像朋友分享，简短、有情绪、有画面感。
避免生硬推销，不虚构价格、功率、护眼或助眠效果。"""
def upload(k):
    button('添加素材').click()
    # Distinct QA file fingerprint on each test run. Image pixels stay identical.
    page.locator('input[type=file]').first.set_input_files(dict(name=files[k].name,mimeType='image/png',buffer=files[k].read_bytes()+n.encode()))
    expect(page.locator('.drop img')).to_be_visible()
errors=[]
with sync_playwright() as pl:
    browser=pl.chromium.launch(channel='msedge',headless=True)
    page=browser.new_page(viewport={'width':1440,'height':960})
    page.set_default_timeout(10000)
    page.on('pageerror',lambda err:errors.append(str(err)))
    page.on('response',lambda r:errors.append(r.url) if r.status==409 else None)
    def button(name):
        return page.get_by_role('button',name=name,exact=True).first
    creds=dict(x.split('=',1) for x in Path('.runtime/first-login.txt').read_text().splitlines())
    page.goto(base[:-4])
    page.get_by_label('团队账号').fill('editor')
    page.get_by_label('密码',exact=True).fill(creds['editor'])
    button('登录').click()
    button('商品资产').click()
    page.locator('.entry').filter(has_text=n).first.click()
    for k,angle in enumerate(angles):
        button(angle).click()
        upload(k)
        expect(page.get_by_label('镜头类型')).to_have_value(angle)
        if k==0:
            page.route('**/api/vision',lambda route:route.fulfill(json={'angle':'主图','tags':'建议标签','model':'stub'}))
            button('AI 识图').click()
            button('只用标签').click()
            expect(page.get_by_label('镜头类型')).to_have_value('场景')
        page.get_by_label('画面标签').fill(['卧室 落日光晕','亮面 橘红灯罩','手指轻触 灯顶','正面 蘑菇灯'][k])
        page.get_by_label('来源或授权依据').fill('本地演示')
        page.locator('.formpanel .duo select').select_option('ok')
        button('保存素材').click()
        expect(page.locator('.formpanel')).to_have_count(0)
        button(angle).click()
        expect(page.locator('.gallery .tile')).to_have_count(1)
    button('全部').click()
    expect(page.locator('.launch')).to_contain_text('4 / 4')
    upload(0)
    expect(page.locator('.mediaHint')).to_contain_text('正在编辑原记录')
    page.get_by_label('镜头类型').select_option('主图')
    button('保存素材').click()
    expect(page.locator('.formpanel')).to_have_count(0)
    assert len(media())==4
    button('场景').click()
    upload(0)
    button('改为场景').click()
    button('保存素材').click()
    expect(page.locator('.launch')).to_contain_text('4 / 4')
    button('细节').click()
    page.once('dialog',lambda d:d.accept())
    button('删除').click()
    expect(page.locator('.launch')).to_contain_text('3 / 4')
    button('回收站 1').click()
    button('恢复').click()
    expect(page.locator('.launch')).to_contain_text('4 / 4')
    button('全部').click()
    page.set_viewport_size({'width':390,'height':844})
    page.wait_for_timeout(300)
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    page.set_viewport_size({'width':1440,'height':960})
    button('发起 Agent 创作').click()
    expect(page.get_by_label('创作要求')).to_have_value(__import__('re').compile('.*落日蘑菇灯.*'))
    page.get_by_label('创作要求').fill('长'*201)
    expect(button('创建任务')).to_be_disabled()
    page.get_by_label('创作要求').fill(brief)
    page.get_by_label('导演分镜').select_option('6')
    button('创建任务').click()
    expect(page.locator('.shotrow')).to_have_count(4,timeout=180000)
    print('PASS categories, AI suggestion, repeated uploads, bin, multiline Qwen',flush=True)
    page.locator('button:has(img)').filter(has=page.locator('img[style*="80px"]')).first.click()
    expect(button('关闭运镜预览')).to_be_visible(timeout=12000)
    expect(page.locator('img[src^="data:image/webp"]')).to_be_visible()
    button('关闭运镜预览').click()
    button('后移').first.click()
    page.get_by_label('已核实图片、授权与文案').check()
    button('提交审核').click()
    expect(page.locator('.judge')).to_contain_text('已提交')
    assert not errors,errors
    browser.close()

from acceptance import wait
i=next(row['id'] for row in check(staff.get('flows')) if row['sku']==sku['id'])
pending=wait(rev,i,'pending')
assert pending['result']['order']==[1,0,2,3]
post(rev,'flows/'+i,dict(action='approve',rev=pending['rev'],confirmed=True,estimate=0))
ready=wait(staff,i,'approved')
assert len(staff.get('video/'+i).content)>100000
Path('.runtime/lumo6.mp4').write_bytes(staff.get('video/'+i).content)
print(ready['result']['campaign'],[x['caption'] for x in ready['result']['plan']['shots']],flush=True)
assert len(ready['result']['inspection'])==4
print(ready['result']['inspection'])
print(post(staff,'match',dict(sku=sku['id'],angle='场景',query='深蓝卧室橙光')))
m=media()[0]
body=dict(id=m['id'],action='archive',rev=m['rev'])
post(rev,'catalog/media',body,403)
gone=post(staff,'catalog/media',body)
post(staff,'catalog/media',body,409)
assert staff.get('video/'+i,headers={'Range':'bytes=0-63'}).status_code==206
post(staff,'catalog/media',dict(id=m['id'],action='restore',rev=gone['rev']))
assert len(media())==4
print('PASS local MP4, role, stale edit and archived-media playback')



