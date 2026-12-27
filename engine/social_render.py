"""Shared renderer for stills, contact cards and timed, editable stories."""
import math
import os
import subprocess
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

import numpy as np
from imageio_ffmpeg import get_ffmpeg_exe
from PIL import Image, ImageDraw, ImageOps
from pydantic import Field, model_validator

from .movie import Fields, STORE, font
from .score import compose

from contextvars import ContextVar
ROOT = STORE / 'social'
workspace = ContextVar('social_workspace',default=None)

def root():
    return workspace.get() or ROOT

BIN = os.environ.get('SJ_FFMPEG') or get_ffmpeg_exe()
MEDIA = r'^[0-9a-f]{64}\.(jpg|mp4)$'
FPS = 24
FORMATS = {'9:16':(720,1280),'3:4':(810,1080),'1:1':(900,900),'16:9':(1280,720)}
# Background, highlight, foreground, ink
THEMES = {
    'ridge': ('#abcccf','#ffe3a5','#12484d','#143637'),
    'dusk': ('#ffb18b','#ffdf9d','#462654','#481e39'),
    'orbit': ('#241d46','#efb4ff','#7956eb','#faf3fb'),
    'ocean': ('#042c55','#72e1fb','#1762b2','#f1fcff'),
    'lemon': ('#f6efcc','#ffb800','#14674c','#112f24'),
    'print': ('#ffe9da','#ff532b','#ae2730','#441424'),
    'grid': ('#263dba','#c1ff79','#536ef2','#ffffff'),
    'paper': ('#f3efdf','#ef6138','#243835','#202f29')
}


class Panel(Fields):
    title: str = Field(max_length=40)
    body: str = Field(default='',max_length=108)
    label: str = Field(default='',max_length=26)
    seconds: int = Field(default=3,ge=1,le=12)
    asset: str | None = Field(default=None,pattern=MEDIA)
    offset: float = Field(default=0,ge=0,le=60)
    theme: Literal['ridge','dusk','orbit','ocean','lemon','print','grid','paper']='ridge'
    size: int = Field(default=68,ge=36,le=108)
    position: int = Field(default=18,ge=5,le=85)
    align: Literal['left','center','right']='left'
    motion: Literal['rise','still','zoom']='rise'
    shade: int = Field(default=50,ge=0,le=90)
    ink: str | None = Field(default=None,pattern='^#[a-fA-F0-9]{6}$')
    locked: bool=False


class Project(Fields):
    name: str=Field(min_length=1,max_length=64)
    kind: Literal['video','post']
    ratio: Literal['9:16','3:4','1:1','16:9']
    prompt: str=Field(default='',max_length=900)
    recipe: str=Field(default='',max_length=110)
    source: str=Field(default='',max_length=2048)
    music: bool=True
    pages: list[Panel]=Field(min_length=1,max_length=12)

    @model_validator(mode='after')
    def bounds(self):
        if sum(s.seconds for s in self.pages)>60:
            raise ValueError('最长 60 秒')
        return self


def video_input(src, offset, w, h):
    return [BIN,'-nostdin','-v','error','-protocol_whitelist','file','-f','mov',
            '-enable_drefs','0','-max_pixels','8847360','-threads','2','-ss',str(offset),
            '-i',str(src),'-map','0:V:0','-an','-sn','-dn','-vf',
            f'fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1']


def backdrop(p, index, wh):
    w,h=wh
    if p.asset:
        file=root()/p.asset
        if p.asset.endswith('.jpg'):
            with Image.open(file) as original:
                return ImageOps.fit(original.convert('RGB'),wh,method=Image.Resampling.LANCZOS)
        raw=subprocess.run(video_input(file,p.offset,w,h)+['-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','pipe:1'],
                           stdout=subprocess.PIPE,check=True,timeout=15).stdout
        return Image.frombytes('RGB',wh,raw)
    bg,hi,fg,ink=THEMES[p.theme]
    pic=Image.new('RGB',wh,bg)
    d=ImageDraw.Draw(pic)
    q=min(wh)
    def disc(x,y,r,col):
        d.ellipse((x-r,y-r,x+r,y+r),fill=col)
    if p.theme in ('ridge','dusk'):
        disc(w*(.76-.12*(index%4)),h*.61,q*.155,hi)
        for n in range(4):
            a=.36+n*.2
            fill=Image.blend(Image.new('RGB',(1,1),bg),Image.new('RGB',(1,1),fg),a).getpixel((0,0))
            wave=[(x,h*(.67+n*.082)+q*(.066*math.sin(x/q*5+index+n*2)+.036*math.cos(x/q*12+n*4)+.009*math.sin(x/q*36+index))) for x in range(-2,w+4,3)]
            d.polygon([(0,h),*wave,(w,h)],fill=fill)
        for i in range(3):
            x,y=w*.24+i*34,h*.56-i%2*22
            d.line((x-10,y-4,x,y+2,x+10,y-5),ink,2)
    elif p.theme in ('orbit','ocean'):
        for i in range(75):
            x,y=(i*4813+index*13)%w,(i*853+index*5)%h
            disc(x,y,i%3+1,hi)
        x,y=w*.67,h*.73
        for i in range(9):
            r=q*(.35+i*.045)
            d.ellipse((x-r,y-r*.56,x+r,y+r*.56),outline=fg,width=2)
        disc(x,y,q*.28,hi)
        disc(x+q*.085,y-q*.06,q*.25,fg)
        disc(x-q*.31,y-q*.18,q*.045,ink)
    elif p.theme in ('lemon','print'):
        for n in range(3):
            x,y,r=w*(.14+n*.39),h*(.8-.16*((n+index)%2)),q*.23
            disc(x,y,r,fg if n==1 else hi)
            for j in range(10):
                a=math.pi*j/5+index
                d.line((x,y,x+math.sin(a)*r*.89,y+math.cos(a)*r*.89),bg,4)
            disc(x,y,12,bg)
    else:
        for i in range(11):
            x=w*.09+i*w*.076
            y=h*(.65+.09*math.cos(index+i*.65))
            d.rounded_rectangle((x,y,x+w*.055,h*.89),w*.027,fill=hi if i%3==0 else fg)
    return pic


def wrap(draw, value, face, width):
    rows=[]
    endings='。！？；，：、》】”’）…,.!?:;)]'
    for line in value.splitlines():
        parts=[]
        for char in line:
            if parts and char in endings:
                parts[-1]+=char
            else:
                parts.append(char)
        # Balance Chinese lines instead of leaving a lone character on the next line.
        best=[(0.0,[])]*(len(parts)+1)
        for start in range(len(parts)-1,-1,-1):
            choices=[]
            for end in range(start+1,len(parts)+1):
                text=''.join(parts[start:end])
                length=draw.textlength(text,face)
                if length>width and end>start+1:break
                cost,tail=best[end]
                choices.append((cost+(width-length)**2,[text,*tail]))
            best[start]=min(choices,key=lambda item:item[0])
        rows.extend(best[0][1] or [''])
    return rows


def overlay(p,i,n,wh):
    w,h=wh
    q=min(w,h)/720
    col=p.ink or ('#ffffff' if p.asset else THEMES[p.theme][3])
    layer=Image.new('RGBA',wh)
    d=ImageDraw.Draw(layer)
    margin=round(w*.075)
    width=w-2*margin
    small=font(round(23*q),'body')
    for scale in range(100,23,-4):
        head=font(max(12,round(p.size*q*scale/100)),'head')
        body=font(max(12,round(33*q*scale/100)),'body')
        rows=[(line,face) for value,face in ((p.title,head),(p.body,body)) for line in wrap(d,value,face,width)]
        height=sum(round(f.size*1.42) for _,f in rows)+20
        if height<h*.75:break
    y=min(int(h*p.position/100),h-height-margin//2)
    y=max(y,int(q*92))
    if p.label:
        label_font=small
        while label_font.size>10 and d.textlength(p.label,label_font)>width-140*q:
            label_font=font(label_font.size-1,'body')
        d.text((margin,round(53*q)),p.label,font=label_font,fill=col,anchor='lm')
    d.text((w-margin,round(53*q)),f'{i+1:02}  /  {n:02}',font=small,fill=col,anchor='rm')
    d.line((margin,round(82*q),w-margin,round(82*q)),fill=col,width=1)
    last=None
    for line,face in rows:
        if last and last!=face:y+=16
        x={'left':margin,'center':w//2,'right':w-margin}[p.align]
        d.text((x,y),line,font=face,fill=col,anchor=p.align[0].replace('c','m')+'t')
        y+=round(face.size*1.42)
        last=face
    return layer


def frame(pic, layer, p, t=None):
    w,h=pic.size
    if t is not None and p.motion=='zoom':
        dx,dy=int(w*t*.045),int(h*t*.045)
        pic=pic.resize((w,h),Image.Resampling.BILINEAR,(dx,dy,w-dx,h-dy))
    else:pic=pic.copy()
    if p.asset and p.shade:
        pic=pic.point([round(v*(1-p.shade/100)) for v in range(256)]*3)
    delta=0 if t is None or p.motion!='rise' else round(h*.08*max(0,1-t*p.seconds*2.1)**3)
    pic.paste(layer,(0,delta),layer)
    return pic


def still(plan,i):
    p=plan.pages[i]
    wh=FORMATS[plan.ratio]
    return frame(backdrop(p,i,wh),overlay(p,i,len(plan.pages),wh),p)


def animate(p,i,n,wh):
    layer=overlay(p,i,n,wh)
    count=p.seconds*FPS
    proc=None
    if p.asset and p.asset.endswith('.mp4'):
        proc=subprocess.Popen(video_input(root()/p.asset,p.offset,*wh)+['-frames:v',str(count),
             '-pix_fmt','rgb24','-f','rawvideo','pipe:1'],stdout=subprocess.PIPE)
        pic=None
    else:pic=backdrop(p,i,wh)
    try:
        for j in range(count):
            if proc:
                data=proc.stdout.read(wh[0]*wh[1]*3)
                if data:pic=Image.frombytes('RGB',wh,data)
                if pic is None:raise ValueError('素材起点超出视频')
            yield frame(pic,layer,p,j/count)
    finally:
        if proc:
            proc.stdout.close()
            if proc.poll() is None:proc.kill()
            proc.wait()


def publish(plan, dest, progress):
    with TemporaryDirectory(dir=root()) as folder:
        temp=Path(folder)
        path=temp/dest.name
        if dest.suffix=='.zip':
            with zipfile.ZipFile(path,'w') as z:
                z.writestr('project.json',plan.model_dump_json(indent=2))
                for key in {p.asset for p in plan.pages if p.asset}:z.write(root()/key,'media/'+key)
                for i in range(len(plan.pages)):
                    png=temp/f'{i+1:02}.png'
                    still(plan,i).save(png)
                    z.write(png,png.name)
                    progress(round(98*(i+1)/len(plan.pages)))
        else:
            w,h=FORMATS[plan.ratio]
            total=sum(s.seconds for s in plan.pages)
            cmd=[BIN,'-nostdin','-v','error','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-r',str(FPS),'-i','pipe:0']
            if plan.music:
                compose(temp/'bg.wav')
                cmd+=['-stream_loop','-1','-i',str(temp/'bg.wav'),'-c:a','aac','-b:a','160k']
            cmd+=['-t',str(total),'-c:v','libx264','-threads','4','-crf','18','-preset','veryfast','-pix_fmt','yuv420p','-movflags','faststart',str(path)]
            with subprocess.Popen(cmd,stdin=subprocess.PIPE) as enc:
                done=0
                try:
                    for i,p in enumerate(plan.pages):
                        for img in animate(p,i,len(plan.pages),(w,h)):
                            enc.stdin.write(img.tobytes())
                            done+=1
                            if done%FPS==0:progress(int(98*done/(FPS*total)))
                    enc.stdin.close()
                    if enc.wait(timeout=45):raise ValueError('编码失败')
                finally:
                    if enc.poll() is None:enc.kill()
        os.replace(path,dest)

