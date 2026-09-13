"""Fixed-endpoint, unauthenticated METAR reads with shared body reservations."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import http.client
import threading
import time
import urllib.error
import urllib.request

from core.bounded_public_market_reads_v1 import NoRedirect
from core.free_metar_observations_v1 import query_url, require


class MetarReads:
    def __init__(self, policy):
        self.policy=policy
        self.started=time.monotonic()
        self.lock=threading.Lock()
        self.requests=self.bytes=self.observed_bytes=self.reserved_bytes=0

    def _open(self, request, timeout):
        return urllib.request.build_opener(NoRedirect()).open(request,timeout=timeout)

    def fetch(self, ids, hours=26):
        url=query_url(list(ids),hours)
        reservation=self.policy['max_metar_response_bytes']+1
        with self.lock:
            remaining=self.policy['max_metar_wall_seconds']-(time.monotonic()-self.started)
            require(remaining>0,'metar_http_wall_budget')
            require(self.requests<self.policy['max_metar_requests'],'metar_http_request_budget')
            require(self.bytes+self.reserved_bytes+reservation<=self.policy['max_metar_total_bytes'],'metar_http_body_budget')
            self.requests+=1;self.reserved_bytes+=reservation
        receipt=dict(url=url,request_started_at_utc=datetime.now(timezone.utc).isoformat())
        observed=0;charged=reservation;chunks=[]
        try:
            request=urllib.request.Request(url,headers={'User-Agent':'POLYMETEO-free-weather-research/1.0',
                'Accept-Encoding':'identity'},method='GET')
            with self._open(request,min(remaining,self.policy['http_timeout_seconds'])) as response:
                require(response.geturl()==url,'metar_http_redirect')
                receipt['http_status']=response.status
                receipt['http_headers']={k.lower():response.headers[k] for k in
                    ['Date','Age','Cache-Control','ETag','Content-Encoding'] if k in response.headers}
                require(response.status==200,'metar_http_status')
                require(response.headers.get('Content-Encoding','identity').lower()=='identity','metar_http_encoding')
                while observed<reservation:
                    require(time.monotonic()-self.started<self.policy['max_metar_wall_seconds'],'metar_http_wall_budget')
                    chunk=response.read(min(65536,reservation-observed))
                    if not chunk:break
                    observed+=len(chunk);chunks.append(chunk)
            charged=observed;raw=b''.join(chunks)
            require(len(raw)<=self.policy['max_metar_response_bytes'],'metar_http_response_limit')
            receipt['sha256']=hashlib.sha256(raw).hexdigest()
            return dict(status='OK',raw=raw,receipt=receipt,station_ids=list(ids),hours=hours)
        except (OSError,ValueError,TypeError,http.client.HTTPException) as exc:
            if isinstance(exc,http.client.IncompleteRead):observed+=len(exc.partial)
            if isinstance(exc,urllib.error.HTTPError):exc.close()
            return dict(status='ERROR',error=type(exc).__name__+': '+str(exc),receipt=receipt,station_ids=list(ids),hours=hours)
        finally:
            with self.lock:
                self.reserved_bytes-=reservation;self.bytes+=charged;self.observed_bytes+=observed
            receipt.update(received_at_utc=datetime.now(timezone.utc).isoformat(),
                response_body_observed_bytes=observed,response_body_budget_charge_bytes=charged,
                response_body_charge_is_upper_bound=charged!=observed)

    def batch(self, pairs):
        unique=list(dict.fromkeys(tuple(sorted(ids)) for ids in pairs))
        def one(ids):
            try:return self.fetch(ids)
            except (ValueError,TypeError) as exc:return dict(status='ERROR',error=str(exc),station_ids=list(ids),hours=26)
        with ThreadPoolExecutor(max_workers=4) as pool:
            return dict(zip(unique,pool.map(one,unique)))
