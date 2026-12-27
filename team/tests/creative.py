from pipeline import creative
from unittest.mock import patch
from pathlib import Path
import json,httpx
def mock(r):
    b=json.loads(r.content)
    assert b['input']['messages'][0]['content'][0]['image'].startswith('data:image/jpeg')
    assert b['model']=='qwen-image-edit-plus'
    return httpx.Response(200,json={'output':{'choices':[{'message':{'content':[{'image':'https://example.invalid/test.png'}]}}]}})
with patch.object(creative.providers,'download') as download,httpx.Client(transport=httpx.MockTransport(mock)) as c:
    creative.edit(c,Path('assets/lookbook.png'),'test',Path('out.jpg'),'test')
    assert download.call_count==1
print('PASS image edit contract')

