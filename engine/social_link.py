"""No cookies, login redirects, JS execution or cloud parsing. User-triggered public URLs only."""
import http.client
import ipaddress
import socket
import ssl
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, quote
from fastapi import HTTPException

class Meta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags={}
        self.in_title=False

    def handle_starttag(self,tag,attrs):
        if tag=='title':self.in_title=True
        if tag=='meta':
            d=dict(attrs)
            name=(d.get('property') or d.get('name') or '').lower()
            if name in ('og:title','og:description','og:image','og:video','og:video:url','description','twitter:image'):
                self.tags.setdefault(name,d.get('content') or '')

    def handle_endtag(self,tag):
        if tag=='title':self.in_title=False

    def handle_data(self,data):
        if self.in_title:self.tags.setdefault('title',data)


def retrieve(url):
    deadline=time.monotonic()+16
    for _ in range(4):
        parts=urlsplit(url)
        if (parts.scheme!='https' or parts.port not in (443,None) or not parts.hostname
                or '@' in parts.netloc or '\\' in url or len(url)>2048):
            raise ValueError()
        host=parts.hostname.encode('idna').decode()
        choices=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
        for entry in choices:
            ip=ipaddress.ip_address(entry[4][0])
            if not ip.is_global or ip.is_multicast or getattr(ip,'ipv4_mapped',None):
                raise ValueError()
        conn=http.client.HTTPSConnection(host,443,timeout=6)
        try:
            # Connect to the checked address without DNS re-resolution. TLS still verifies the hostname.
            raw=socket.create_connection((choices[0][4][0],443),timeout=6)
            conn.sock=ssl.create_default_context().wrap_socket(raw,server_hostname=host)
            target=quote(parts.path or '/',safe='/%:@-._~')+('?' + quote(parts.query,safe='=&%+;/?:') if parts.query else '')
            conn.request('GET',target,headers={'User-Agent':'ShijingLocal/1.0','Accept-Encoding':'identity'})
            r=conn.getresponse()
            if r.status in (301,302,303,307,308):
                url=urljoin(url,r.getheader('Location',''))
                continue
            if r.status!=200:raise ValueError()
            mime=r.headers.get_content_type()
            html=mime in ('text/html','application/xhtml+xml')
            if not html and mime not in ('image/jpeg','image/png','image/webp','video/mp4'):
                raise ValueError()
            cap=1024*1024 if html else 10*1024*1024
            buf=bytearray()
            while len(buf)<=cap:
                if time.monotonic()>deadline:raise TimeoutError()
                block=r.read1(65536)
                if not block:break
                buf.extend(block)
            if not html and len(buf)>cap:raise ValueError()
            return url,html,bytes(buf)
        finally:
            conn.close()
    raise ValueError()


def load(url, ingest):
    errors=(ValueError, OSError, http.client.HTTPException, UnicodeError, IndexError)
    try:
        current,html,data=retrieve(url)
        if not html:return {'media':ingest(data),'level':'直连媒体','context':''}
        meta=Meta()
        meta.feed(data.decode('utf8','replace'))
        tags=meta.tags
        title=tags.get('og:title') or tags.get('title','')
        desc=tags.get('og:description') or tags.get('description','')
        context=' '.join((title+' '+desc).split())[:420]
        for key in ('og:video','og:video:url','og:image','twitter:image'):
            if not tags.get(key):continue
            try:
                _,is_html,raw=retrieve(urljoin(current,tags[key]))
                if not is_html:
                    result=ingest(raw)
                    return {'context':context,'media':result,'level':'网页视频' if result['cuts'] is not None else '网页封面'}
            except errors+(HTTPException,):
                continue
        if context:return {'context':context,'level':'仅网页文字'}
    except errors:
        pass
    raise HTTPException(422)

