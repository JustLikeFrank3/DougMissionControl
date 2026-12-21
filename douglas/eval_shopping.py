#!/usr/bin/env python3
"""Run a live public shopping sample and print only outcome and timing metrics."""
import argparse
import json
import os
import statistics
import time
from urllib.error import HTTPError
from urllib.request import Request as HTTPRequest

from shopping.contract import Budget, Request
from shopping.research import Research, TOWER_DOCUMENTS
from urllib.parse import urlsplit

from shopping.policy import HOUSE
from shopping.sources import API, Brave, Excluded, Failure, MAX_BYTES, http_failure, parse_page, retrieve


def official_proxy_fetch(url, checkpoint, selling=False):
    # The managed proxy test is restricted to a fixed set of public Apple URLs.
    # It deliberately never hands arbitrary search or user URLs to a proxy.
    if url not in TOWER_DOCUMENTS.values():
        raise Failure("outside_live_document_sample")
    # No page leaves by any road without the access policy: this one is no exception. Since
    # 2026-12-21 Apple's pages are left out by it, so this road now reads nothing.
    standing = HOUSE.standing(urlsplit(url).hostname)
    if not standing.pages:
        raise Excluded(standing)
    checkpoint()
    try:
        with API.open(HTTPRequest(url, headers={"Accept-Encoding":"identity"}), timeout=12) as response:
            raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise Failure("unsupported_interaction")
            return url, parse_page(raw, response.headers.get_content_type())
    except HTTPError as exc:
        raise http_failure(exc.code) from None
    except OSError:
        raise Failure("source_unavailable") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--official-proxy", action="store_true",
                        help="Use the managed HTTPS proxy for the fixed Apple documentation URLs only.")
    args = parser.parse_args()
    cases = [
        ("2019 Mac Pro", Request("identify", visual_hint="mac_pro_2019"), "mac pro (2019)"),
        ("Intel cheesegrater", Request("identify", visual_hint="mac_pro_2006_2012"), "mac pro (mid 2010)"),
        ("Power Mac G5", Request("identify", visual_hint="power_mac_g5"), "power mac g5"),
        ("AGV K6 S", Request("compatibility", "AGV KS6 S photochromic visor", "AGV K6 S", region="US"), ""),
    ]
    engine = Research(Brave(os.environ.get("SEARCH_KEY", "")).search,
                      official_proxy_fetch if args.official_proxy else retrieve, lambda _: {})
    rows = []
    for title, request, expected in cases:
        deadline = time.monotonic() + 50
        def checkpoint():
            if time.monotonic() >= deadline:
                raise Budget()
        result = engine.run(request, b"", lambda *_: None, checkpoint)
        verification = ([s for s in result["sources"] if expected in s["title"].lower()
                         and s["quality"] == "manufacturer"] if expected else
                        (result.get("compatibility") or {}).get("evidence", []))
        rows.append(dict(case=title, coverage=result["coverage"], verification=bool(verification),
                         sources=[s["url"] for s in result["sources"]],
                         outcomes=sorted({a["status"] for a in result["attempts"]}), **result["metrics"]))
    print(json.dumps({"mode":"live_http_official_proxy" if args.official_proxy else "live_worker_transport",
                      "cases":rows, "verification_successes":sum(row["verification"] for row in rows),
                      "median_workflow_ms":statistics.median(row["workflow_ms"] for row in rows)}, indent=2))


if __name__ == "__main__":
    main()
