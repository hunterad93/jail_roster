import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, asdict

import httpx

log = logging.getLogger(__name__)

SCRAPER_API = "https://api.scraperapi.com"
SCRAPER_API_TIMEOUT = 90  # ScraperAPI recommends at least 70s
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
DEFAULT_TIMEOUT = 45
DEFAULT_HEADERS = {"User-Agent": USER_AGENT}


def http_client(**kwargs) -> httpx.Client:
    kwargs.setdefault("timeout", DEFAULT_TIMEOUT)
    kwargs.setdefault("follow_redirects", True)
    headers = {**DEFAULT_HEADERS, **kwargs.pop("headers", {})}
    return httpx.Client(headers=headers, **kwargs)


def http_get(url: str, **kwargs) -> httpx.Response:
    kwargs.setdefault("timeout", DEFAULT_TIMEOUT)
    kwargs.setdefault("follow_redirects", True)
    headers = {**DEFAULT_HEADERS, **kwargs.pop("headers", {})}
    return httpx.get(url, headers=headers, **kwargs)


def scraperapi_get(url: str, params: dict | None = None) -> httpx.Response:
    """GET `url` through ScraperAPI (1 credit per successful request). Needs SCRAPER_API_KEY."""
    if params:
        url = str(httpx.URL(url, params=params))
    resp = httpx.get(
        SCRAPER_API,
        params={"api_key": os.environ["SCRAPER_API_KEY"], "url": url},
        timeout=SCRAPER_API_TIMEOUT,
    )
    resp.raise_for_status()
    return resp


def http_get_with_fallback(
    url: str,
    jail_name: str,
    looks_ok: Callable[[httpx.Response], bool] | None = None,
    **kwargs,
) -> httpx.Response:
    """GET directly; if that fails or the page looks wrong, retry once through ScraperAPI.

    Some county sites block Cloud Run's datacenter IPs (403s, TLS handshake timeouts, or a
    200 block page), so the proxy is only used, and only costs a credit, when blocked.
    `looks_ok` catches block pages that come back 200.
    """
    api_key = os.environ.get("SCRAPER_API_KEY")
    try:
        resp = http_get(url, **kwargs)
        resp.raise_for_status()
        if looks_ok is None or looks_ok(resp):
            return resp
        reason = "unexpected page content"
    except httpx.HTTPError as e:
        if not api_key:
            raise
        reason = str(e) or type(e).__name__
    if not api_key:
        return resp

    log.warning("%s direct fetch failed (%s), falling back to ScraperAPI", jail_name, reason)
    return scraperapi_get(url)


@dataclass
class Inmate:
    jail: str
    last_name: str
    first_name: str
    middle_name: str = ""
    booking_date: str = ""
    charges: str = ""
    bond: str = ""
    status: str = ""

    def to_dict(self) -> dict:
        return asdict(self)
