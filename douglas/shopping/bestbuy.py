"""Best Buy's Products API as a source of offers beside the pages that are read.

Written from Best Buy's published documentation and held by tests with answers in the documented
shape. It has never been run against the real API: that takes a key that is the owner's to sign up
for, and the owner's word that this use is within Best Buy's terms. Until both are in the worker's
private settings (BESTBUY_KEY, and BESTBUY_PERMITTED=yes) this source does not exist for the worker.

What its terms ask, and where that is held:
- An answer is kept "on a temporary basis not to exceed seventy-two (72) hours": `keep_s`, and the
  ledger removes it then (service.Store.expire).
- "Clearly and conspicuously attribute the source of all Content as received from Best Buy":
  `credit`, said under every reply that has a price of theirs in it. (Their logo, which the terms
  also ask for, cannot be shown in a line of text: part of what the owner has to settle with them.)
- Its links are not to be changed: one is passed on as it came, or not at all.
- Five calls a second, 50,000 a day: a job asks once for the product, and at most three times more
  for stores.

The key travels in the address, as the API requires. So the address that is asked is never recorded,
logged or put into an error: `address` is the endpoint without it. A ZIP code is sent only when one
was explicitly set for the worker, only to ask which stores near it have a product for collection,
and only as five digits: no street, no name, nothing else of a place."""
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request

from .sources import API, TIMEOUT, USER_AGENT, Api, Failure, bounded_json, http_failure

SHOW = ("sku,name,salePrice,url,modelNumber,condition,onlineAvailability,inStorePickup,"
        "freeShipping,shippingCost")
NEAR_MILES = 50             # the stores query answers for 250 miles around: that is not "nearby"
ZIP = r"\d{5}"


class BestBuy(Api):
    name, seller, credit = "bestbuy", "Best Buy", "Best Buy"
    title = "Best Buy Products API (an API's answer, not a page that was read)"
    domains, quality = ("bestbuy.com",), "retailer_api"
    address = "https://api.bestbuy.com/v1/products"
    keep_s = 72 * 3600

    def __init__(self, key, zip_code="", opener=None):
        if zip_code and not re.fullmatch(ZIP, zip_code):
            raise ValueError("A ZIP code is five digits and nothing else.")
        self.key, self.zip, self.place = key, zip_code, bool(zip_code)
        self.open = opener or API.open          # no redirects: the key goes to this endpoint only

    def ask(self, path, params):
        if not self.key:
            raise Failure("search_unconfigured")
        asked = self.address + path + "?" + urlencode({**params, "apiKey": self.key}, safe=",")
        try:
            with self.open(Request(asked, headers={"Accept": "application/json", "User-Agent": USER_AGENT}),
                           timeout=TIMEOUT) as response:
                data = bounded_json(response)
        except HTTPError as exc:
            raise http_failure(exc.code) from None         # 403: a bad key, or a call limit; it does not say which
        except (ValueError, OSError, URLError):
            raise Failure("tool_execution_failure") from None
        if not isinstance(data, dict):
            raise Failure("tool_execution_failure")
        return data

    def offers(self, product, region):
        if region not in ("", "US"):
            return []               # its prices are for the United States
        words = re.findall(r"[A-Za-z0-9]+", product)[:8]
        if not words:
            return []
        # Every word has to match: products(search=lifx&search=color&search=bulb).
        data = self.ask("(" + "&".join("search=" + quote(word) for word in words) + ")",
                        {"format": "json", "show": SHOW, "pageSize": 10})
        rows = data.get("products")
        found = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            link, cost, online = row.get("url"), row.get("shippingCost"), row.get("onlineAvailability")
            if not isinstance(link, str) or urlsplit(link).query or urlsplit(link).fragment:
                continue            # a link that could not be passed on unchanged is not passed on
            found.append({
                "title": row.get("name"), "model": row.get("modelNumber"), "price": row.get("salePrice"),
                "currency": "USD", "url": link, "condition": row.get("condition"),
                "shipping": 0 if row.get("freeShipping") is True else cost if type(cost) in (int, float) else None,
                "availability": ("InStock" if online else "OutOfStock") if isinstance(online, bool) else None,
                "pickup": row.get("inStorePickup") is True,
                "ref": str(row["sku"]) if type(row.get("sku")) is int else ""})
        return found

    def stores(self, ref):
        if not self.zip or not re.fullmatch(r"\d{1,12}", str(ref or "")):
            raise Failure("search_unconfigured")
        data = self.ask(f"/{ref}/stores.json", {"postalCode": self.zip})
        rows = data.get("stores")
        # A store's name, town and distance. Its street address comes with the answer and is not kept.
        return [{"name": row.get("name"), "city": row.get("city"), "state": row.get("state"), "miles": row["distance"]}
                for row in (rows if isinstance(rows, list) else [])
                if isinstance(row, dict) and type(row.get("distance")) in (int, float)
                and 0 <= row["distance"] <= NEAR_MILES][:3]
