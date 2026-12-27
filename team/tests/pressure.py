"""Local-only. Run in team directory against a disposable database."""
from acceptance import login,check,base
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
import httpx, statistics
c=login('owner')
def request(n):
    start=perf_counter()
    r=c.get(['me','catalog','flows','wallet'][n%4])
    check(r)
    return (perf_counter()-start)*1000
start=perf_counter()
with ThreadPoolExecutor(max_workers=10) as pool:
    times=sorted(pool.map(request,range(300)))
elapsed=perf_counter()-start
print('300 GET / 10 workers, all HTTP 200. seconds %.2f RPS %.1f median %.1fms p95 %.1fms max %.1fms'%(elapsed,300/elapsed,statistics.median(times),times[284],times[-1]))
with httpx.Client(trust_env=False) as p:
    print([(x['labels']['job'],x['health']) for x in p.get('http://127.0.0.1:19490/api/v1/targets').json()['data']['activeTargets']])
