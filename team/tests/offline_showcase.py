"""Build a local, public-screen demo from the isolated studio. Never bundle credentials."""
import hashlib
import html
import json
import shutil
from zipfile import ZipFile
from io import BytesIO
from interview import login, get, root
from pathlib import Path

out=Path('../docs/interview')
out.mkdir(exist_ok=True,parents=True)
client=login('owner')
record=next(x for x in get(client,'board')['rows'] if x['id']==(root/'case-0').read_text())
payload=client.post('handoff/'+record['eid'],json={}).raise_for_status().content
client.post('logout',json={})
client.close()
with ZipFile(BytesIO(payload)) as z:
    assert not z.testzip()
    doc=json.loads(z.read('manifest.json'))
    video=z.read('video.mp4')
    assert hashlib.sha256(video).hexdigest()==doc['sha256']
    (out/'video.mp4').write_bytes(video)
(out/'handoff.zip').write_bytes(payload)
images=['board-home.png','board-trace.png','board-390.png']
for image in images:
    shutil.copyfile(root/image,out/image)
buttons=[]
t=0
for i,s in enumerate(doc['shots']):
    buttons.append(f"""<button onclick="video.currentTime={t+.35}; video.play()"><b>0{i+1}</b> {html.escape(s['caption'])} <small>{s['seconds']}s</small></button>""")
    t+=s['seconds']
page="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>拾镜 Studio · 制片工作流</title>
<style>
*{box-sizing:border-box}body{background:#f7f8fc;color:#202133;font:15px/1.7 'Segoe UI','Microsoft YaHei',sans-serif;margin:0}
main{width:min(1060px,92%);margin:auto;padding:36px 0}header,button,section{display:flex;align-items:center;gap:16px}
header{justify-content:space-between;margin-bottom:26px;font-size:20px}small,p{font-size:14px;color:#65657b}
section{padding:4% 7%;gap:9%;background:linear-gradient(130deg,#fff,#efeeff);border-radius:28px;border:1px solid #e5e6f5}
article{flex:1}video{width:35%;border-radius:20px;background:#19192b}h1{font-size:clamp(26px,3vw,39px);letter-spacing:-1px;line-height:1.4}
button{width:100%;border:none;border-radius:14px;margin:8px auto;cursor:pointer;background:white;padding:13px;font:inherit;color:inherit}
button:hover{background:#e3deff}b{color:#604bcc}button small{margin-left:auto}a{color:#5f4ed8;text-decoration:none}
article a{display:inline-block;padding:10px 24px;background:#6851df;color:white;border-radius:32px;margin:20px 10px 0 0}
img{width:100%;border-radius:22px;border:1px solid #e5e6f5}h2{margin-top:38px}
@media(max-width:700px){section{flex-direction:column}video{width:70%}article{width:100%}}
</style><main><header><strong>拾镜 Studio</strong><small>电商内容生产 · 离线演示</small></header>
<section><video id="video" src="video.mp4" controls playsinline preload="auto" muted></video><article>
<b>LENTO-OAT-S　 /　 15 秒　 /　 V1</b><h1>早八通勤<br>一只托特包装下出门必备</h1>
<p>本地 Qwen 规划分镜，人工审核后由 FFmpeg 合成。点击分镜可直接播放对应片段。</p>""" + ''.join(buttons) + """
<a href="handoff.zip" download>下载交付包 ↓</a> <small>MP4 · SRT · JSON</small></article></section>
<h2>从任务分配到成片复核</h2><p>以下为演示店铺的实际界面截图。第三方视频接口、渠道发布与资金记录均为模拟。</p>
<img src="board-home.png" alt="制片看板"><h2>逐镜检查与交付追溯</h2><img src="board-trace.png" alt="生产记录">
<p><a href="board-390.png">查看移动端截图 ↗</a></p></main></html>"""
(out/'index.html').write_text(page,encoding='utf-8')
with ZipFile(out.parent/'Shijing-Interview.zip','w') as z:
    for name in [*images,'index.html','video.mp4','handoff.zip']:
        z.write(out/name,arcname='Shijing/'+name)
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge',headless=True)
    page=browser.new_page()
    page.goto((out/'index.html').resolve().as_uri())
    page.locator('button').nth(2).click()
    page.wait_for_timeout(600)
    assert page.locator('video').evaluate('v=>v.currentTime>7 && !v.paused && Math.abs(v.duration-15)<0.2')
    assert page.locator('img').evaluate_all('imgs=>imgs.every(x=>x.naturalWidth>0)')
    browser.close()
print('PASS offline preview, archive and playback',len(video),doc['sha256'][:12])
