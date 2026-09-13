"""Public GET transport with a shared, reserved response-body budget.

The budget covers application response bodies, not TLS/TCP or HTTP headers.
On an interrupted read the whole reservation is charged conservatively.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.request


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        fp.close()
        raise ValueError('unexpected_public_endpoint_redirect')


class PublicReads:
    def __init__(self, policy):
        self.policy = policy
        self.started = time.monotonic()
        self.lock = threading.Lock()
        self.requests = self.bytes = self.observed_bytes = self.reserved_bytes = 0

    def _open(self, request, timeout):
        return urllib.request.build_opener(NoRedirect()).open(request, timeout=timeout)

    def fetch(self, kind, identifier):
        if kind == 'event':
            require(bool(re.fullmatch('[a-z0-9-]{1,250}', identifier)), 'event_identifier')
            url = 'https://gamma-api.polymarket.com/events/slug/' + identifier
        elif kind == 'info':
            require(bool(re.fullmatch('0x[0-9a-fA-F]{64}', identifier)), 'condition_identifier')
            url = 'https://clob.polymarket.com/clob-markets/' + identifier
        elif kind == 'book':
            require(bool(re.fullmatch('[0-9]{1,100}', identifier)), 'token_identifier')
            url = 'https://clob.polymarket.com/book?token_id=' + identifier
        else:
            raise ValueError('public_get_kind')
        reservation = self.policy['max_http_response_bytes'] + 1
        with self.lock:
            require(self.requests < self.policy['max_http_requests'], 'http_request_budget')
            remaining_time = self.policy['max_wall_seconds'] - (time.monotonic()-self.started)
            require(remaining_time > 0, 'http_wall_budget')
            require(self.bytes + self.reserved_bytes + reservation <= self.policy['max_http_total_bytes'], 'http_byte_budget')
            self.requests += 1
            self.reserved_bytes += reservation
        receipt = dict(url=url, request_started_at_utc=datetime.now(timezone.utc).isoformat())
        observed = 0
        charged = reservation
        chunks = []
        try:
            request = urllib.request.Request(url, headers={
                'User-Agent': 'POLYMETEO-public-paper-research/2.0', 'Accept-Encoding': 'identity'}, method='GET')
            with self._open(request, min(self.policy['http_timeout_seconds'], remaining_time)) as response:
                require(response.geturl() == url, 'unexpected_public_endpoint_redirect')
                receipt['http_status'] = response.status
                receipt['http_headers'] = {k.lower(): response.headers[k] for k in
                    ['Date', 'Age', 'Cache-Control', 'CF-Cache-Status', 'ETag', 'Content-Encoding'] if k in response.headers}
                require(response.headers.get('Content-Encoding', 'identity').lower() == 'identity', 'unexpected_content_encoding')
                while observed < reservation:
                    require(time.monotonic()-self.started < self.policy['max_wall_seconds'], 'http_wall_budget')
                    chunk = response.read(min(65536, reservation-observed))
                    if not chunk:
                        break
                    observed += len(chunk)
                    chunks.append(chunk)
            charged = observed
            raw = b''.join(chunks)
            require(len(raw) <= self.policy['max_http_response_bytes'], 'http_response_size_limit')
            body = json.loads(raw)
            receipt['sha256'] = hashlib.sha256(raw).hexdigest()
            return dict(status='OK', body=body, raw=raw, receipt=receipt)
        except (OSError, ValueError, TypeError, http.client.HTTPException) as exc:
            # IncompleteRead.partial is known body data; other interrupted reads
            # may hide bytes already consumed. Never refund uncertain bytes.
            if isinstance(exc, http.client.IncompleteRead):
                observed += len(exc.partial)
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()
            return dict(status='ERROR', error=type(exc).__name__+': '+str(exc), receipt=receipt)
        finally:
            with self.lock:
                self.reserved_bytes -= reservation
                self.bytes += charged
                self.observed_bytes += observed
            receipt.update(received_at_utc=datetime.now(timezone.utc).isoformat(),
                response_body_observed_bytes=observed, response_body_budget_charge_bytes=charged,
                response_body_charge_is_upper_bound=(charged != observed))

    def batch(self, queries):
        unique = list(dict.fromkeys(queries))
        def one(query):
            try:
                return self.fetch(*query)
            except (ValueError, TypeError) as exc:
                return dict(status='ERROR', error=str(exc))
        with ThreadPoolExecutor(max_workers=4) as pool:
            return dict(zip(unique, pool.map(one, unique)))
