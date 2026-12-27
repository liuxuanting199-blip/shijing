"""15-second motion template. Static source files are never modified."""
import json
import os
from functools import lru_cache
from pathlib import Path
from subprocess import Popen, PIPE, DEVNULL
from tempfile import TemporaryDirectory
from typing import Literal

from PIL import Image, ImageDraw, ImageFont, ImageOps
from pydantic import BaseModel, Field, ConfigDict, model_validator
from imageio_ffmpeg import get_ffmpeg_exe
from .score import compose

BASE = Path(__file__).resolve().parents[1]
STORE = Path(os.getenv("SJ_HOME", BASE / "data")).resolve()
W, H, FPS = 1080, 1920, 30
ASSET = r'^(demo[1-4]|[0-9a-f]{64})$'
Image.MAX_IMAGE_PIXELS = 24000000


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Shot(Fields):
    asset: str = Field(pattern=ASSET)
    caption: str = Field(min_length=1, max_length=16)
    detail: str = Field(max_length=28)
    seconds: int = Field(ge=2, le=9)
    direction: str = Field(default="",max_length=140)
    motion: Literal["push","pull","still","slide","auto"]="auto"
    cloud: bool=False


class Plan(Fields):
    name: str = Field(min_length=1, max_length=36)
    brand: str = Field(min_length=1, max_length=16)
    music: bool
    style: Literal['editorial','fresh']
    shots: list[Shot] = Field(min_length=3,max_length=7)

    @model_validator(mode="after")
    def valid(self):
        if sum(s.seconds for s in self.shots) != 15:
            raise ValueError("四镜合计应为 15 秒")
        for s in [self.brand,self.name]+[t for shot in self.shots for t in (shot.caption,shot.detail)]:
            if not s.isprintable():
                raise ValueError("仅允许可打印的单行文字")
        return self


def split_demo():
    folder = STORE / "images"
    folder.mkdir(parents=True, exist_ok=True)
    with Image.open(BASE/'assets/lookbook.png') as sheet:
        w,h = sheet.width//2, sheet.height//2
        for i in range(4):
            x,y = (i%2)*w,(i//2)*h
            sheet.crop((x+2,y+2,x+w-2,y+h-2)).convert('RGB').save(folder/f'demo{i+1}.jpg',quality=97,subsampling=0)


@lru_cache(maxsize=100)
def font(size, kind):
    folder = Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    normal = os.getenv('SJ_FONT', str(folder/'msyh.ttc'))
    bold = os.getenv('SJ_BOLD',str(folder/'msyhbd.ttc'))
    serif = os.getenv('SJ_SERIF',str(folder/'georgia.ttf'))
    return ImageFont.truetype(dict(body=normal,head=bold,latin=serif)[kind],size)


def label(draw, x, y, text, size, kind='body', width=910, color='#ffffff', anchor='ls'):
    face = font(size,kind)
    if draw.textlength(text,font=face)>width:
        face = font(int(size*width/draw.textlength(text,font=face)),kind)
    draw.text((x,y),text,font=face,fill=color,anchor=anchor)


def graphics(plan, i):
    s = plan.shots[i]
    fresh = plan.style == 'fresh'
    shade = Image.new('L',(1,H))
    shade.putdata([int(114*max(0,1-y/480)**2+205*min(1,max(0,(y-1080)/740))**1.35) for y in range(H)])
    bg = Image.new('RGB',(W,H),'#081716' if fresh else '#1c100b')
    top = Image.new('RGBA',(W,250))
    d = ImageDraw.Draw(top)
    brand = plan.brand
    label(d,78,136,brand,48,'latin' if brand.isascii() else 'head',700)
    label(d,996,132,f'0{i+1}    /    0{len(plan.shots)}',29,'latin',220,anchor='rs')
    d.line((78,175,1000,175),(255,255,255,145),2)
    lower = Image.new('RGBA',(W,420))
    d = ImageDraw.Draw(lower)
    x = W//2 if fresh else 78
    anchor = 'ms' if fresh else 'ls'
    label(d,x,182,s.caption,86,'head',920,'#FAFFEA' if fresh else '#FFFCF5',anchor)
    label(d,x,279,s.detail,43,'body',920,'#f6eee2',anchor)
    return bg,shade.resize((W,H)),top,lower


def frames(plan, preview_index=None, opening=None, animate=False):
    # Pre-scale once for a subpixel camera move, then animate type on a separate layer.
    for i,s in enumerate(plan.shots):
        if preview_index is not None and preview_index != i:
            continue
        with Image.open(STORE/'images'/(s.asset+'.jpg')) as src:
            image = ImageOps.fit(src.convert('RGB'), (1260,2240), method=Image.Resampling.LANCZOS)
        bg,shade,top,lower = graphics(plan,i)
        total=s.seconds*FPS
        # Draft previews use a single frame from the same animation, without encoding a video.
        samples = range(total) if preview_index is None else range(0,total,5) if animate else [total//2]
        for f in samples:
            p=f/(total-1)
            t=f/FPS
            u=(1-p if i in (1,3) else p)
            if s.motion!='auto':
                u={'push':p,'pull':1-p,'still':0,'slide':1}[s.motion]
            zoom=1+.085*u
            ww,hh=1260/zoom,2240/zoom
            xx=(1260-ww)*(p if s.motion=="slide" else .66 if i==0 else .45)
            yy=(2240-hh)*(.35 if i==1 else .54)
            frame=image.resize((W,H),Image.Resampling.BILINEAR,box=(xx,yy,xx+ww,yy+hh))
            if isinstance(opening,dict):
                if i in opening:frame=next(opening[i])
            elif i==0 and opening is not None:
                frame=next(opening)
            frame.paste(bg,(0,0),shade)
            frame.paste(top,(0,0),top)
            intro=1-(1-min(1,max(0,t-.08)/.58))**3
            outro=max(0,1-(total-1-f)/9)**2
            pos=1405+round(100*(1-intro)-38*outro)
            visible=intro*(1-outro)
            if visible>.999:
                frame.paste(lower,(0,pos),lower)
            elif visible>0:
                frame.paste(lower,(0,pos),lower.getchannel('A').point(lambda a: int(a*visible)))
            length=int(140*min(1,t*2.2)*(1-outro))
            if length:
                x=540-length//2 if plan.style=='fresh' else 80
                ImageDraw.Draw(frame).rounded_rectangle((x,1464,x+length,1472),radius=4,
                    fill='#C6FFA8' if plan.style=='fresh' else '#FFD097')
            # Short dip through warm black at the cuts. Leave the first frame useful as a poster.
            fade=min(1,(total-1-f)/(12 if i==len(plan.shots)-1 else 4))
            if i: fade=min(fade,(f+1)/5)
            if fade<1: frame=Image.blend(bg,frame,fade)
            yield frame


def encode(plan, path, progress=lambda _:None, opening=None):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as d:
        tmp=Path(d)
        video=tmp/'result.mp4'
        cmd=[os.getenv('SJ_FFMPEG') or get_ffmpeg_exe(),'-nostdin','-loglevel','error',
             '-f','rawvideo','-vcodec','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}',
             '-r',str(FPS),'-i','pipe:0']
        if plan.music:
            compose(tmp/'audio.wav')
            cmd+=['-i',str(tmp/'audio.wav'),'-c:a','aac','-b:a','192k']
        cmd+=['-c:v','libx264','-crf','18','-preset','veryfast','-threads','4',
              '-pix_fmt','yuv420p','-movflags','+faststart',str(video)]
        with Popen(cmd,stdin=PIPE,stdout=DEVNULL) as proc:
            try:
                for n,img in enumerate(frames(plan,opening=opening),1):
                    proc.stdin.write(img.tobytes())
                    if n%15==0: progress(n*99//450)
                proc.stdin.close()
                if proc.wait(timeout=60): raise RuntimeError('视频编码失败')
            finally:
                if proc.poll() is None: proc.kill()
        os.replace(video,path)
        progress(100)


if __name__ == '__main__':
    split_demo()
    demo=Plan.model_validate(json.loads((BASE/'assets/demo.json').read_text('utf8')))
    encode(demo,BASE/'assets/demo.mp4',lambda n:print(n,flush=True))
