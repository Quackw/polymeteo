import http.client
import io
import json
from pathlib import Path
import threading

import pytest

from core.bounded_public_market_reads_v1 import PublicReads, NoRedirect


def policy():
    p=json.loads((Path(__file__).resolve().parents[1]/'config/free_paper_strategies_v2.json').read_text())
    p.update(max_http_response_bytes=15,max_http_total_bytes=32)
    return p


class Response(io.BytesIO):
    status=200
    headers={'Date':'Tue, 08 Sep 2026 12:00:00 GMT'}
    def __init__(self,raw,url):super().__init__(raw);self.url=url
    def geturl(self):return self.url


@pytest.mark.parametrize('body,status,charge',[(b'{"ok":true}','OK',11),(b'not json','ERROR',8),(b'x'*100,'ERROR',16)])
def test_complete_bodies_are_charged_even_on_error(monkeypatch,body,status,charge):
    t=PublicReads(policy());monkeypatch.setattr(t,'_open',lambda request,timeout:Response(body,request.full_url))
    result=t.fetch('book','123')
    assert result['status']==status and t.bytes==charge and t.observed_bytes==charge and t.reserved_bytes==0
    assert result['receipt']['response_body_budget_charge_bytes']==charge


@pytest.mark.parametrize('error',[TimeoutError('timeout'),http.client.IncompleteRead(b'abc',10),OSError('disconnected')])
def test_failed_reads_keep_entire_reservation(monkeypatch,error):
    t=PublicReads(policy())
    class Broken(Response):
        def read(self,n):raise error
    monkeypatch.setattr(t,'_open',lambda request,timeout:Broken(b'',request.full_url))
    result=t.fetch('book','123')
    assert result['status']=='ERROR' and t.bytes==16 and t.reserved_bytes==0
    assert t.observed_bytes==(3 if isinstance(error,http.client.IncompleteRead) else 0)
    assert result['receipt']['response_body_charge_is_upper_bound'] is True


def test_concurrent_reads_cannot_spend_the_same_budget(monkeypatch):
    p=policy();p['max_http_total_bytes']=31;t=PublicReads(p)
    entered=threading.Event();release=threading.Event()
    def opener(request,timeout):
        entered.set();assert release.wait(2);return Response(b'x'*100,request.full_url)
    monkeypatch.setattr(t,'_open',opener)
    thread=threading.Thread(target=lambda:t.fetch('book','1'));thread.start();assert entered.wait(2)
    try:
        with pytest.raises(ValueError,match='http_byte_budget'):t.fetch('book','2')
        assert t.reserved_bytes==16 and t.requests==1
    finally:release.set();thread.join(2)
    assert not thread.is_alive() and t.bytes==16 and t.reserved_bytes==0
    with pytest.raises(ValueError,match='http_byte_budget'):t.fetch('book','3')


def test_unused_reservation_is_reusable_and_batches_deduplicate(monkeypatch):
    t=PublicReads(policy());monkeypatch.setattr(t,'_open',lambda request,timeout:Response(b'{}',request.full_url))
    for _ in range(8):assert t.fetch('book','1')['status']=='OK'
    assert t.bytes==16 and t.requests==8
    result=t.batch([('book','2'),('book','2')]);assert len(result)==1 and t.requests==9 and t.bytes==18
    assert t.reserved_bytes==0


def test_redirect_is_stopped_before_second_endpoint():
    stream=io.BytesIO()
    with pytest.raises(ValueError,match='redirect'):NoRedirect().redirect_request(None,stream,302,'',{},'https://other.test')
    assert stream.closed


def test_invalid_identifiers_never_start_network(monkeypatch):
    t=PublicReads(policy());monkeypatch.setattr(t,'_open',lambda *args:pytest.fail('network started'))
    for kind,identifier in [('book','x&other=1'),('event','../../private'),('info','0x1'),('order','123')]:
        with pytest.raises(ValueError):t.fetch(kind,identifier)
    assert t.requests==0 and t.bytes==0 and t.reserved_bytes==0
