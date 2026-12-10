"""Hidden acceptance check of the `api` persona task: python3 api.py <project>; exit code 0 = accepted."""
import copy
import sys

sys.path.insert(0, sys.argv[1])
from app.api import orders as api  # noqa: E402
from app.pricing import order_total  # noqa: E402

api.reset()
lines = [{"price": 1000, "qty": 2}, {"price": 250, "qty": 1}]
st, p = api.handle("POST", "/orders", {"lines": copy.deepcopy(lines)})
assert st == 201, (st, p)
assert isinstance(p.get("id"), str) and p["total"] == order_total([(1000, 2), (250, 1)]), p
st, got = api.handle("GET", f"/orders/{p['id']}")
assert st == 200 and got["id"] == p["id"] and got["total"] == p["total"], got
st, nf = api.handle("GET", "/orders/nope")
assert st == 404 and nf == {"errors": ["order not found"]}, (st, nf)

for bad in ({}, {"lines": []}, {"lines": [{"price": 100}]}, {"lines": [{"price": -1, "qty": 1}]},
            {"lines": [{"price": 100, "qty": 0}]}, {"lines": [{"price": "100", "qty": 1}]},
            {"lines": [{"price": 1.5, "qty": 1}]}):
    st, e = api.handle("POST", "/orders", bad)
    assert st == 400 and isinstance(e.get("errors"), list) and e["errors"], (bad, st, e)
st, e = api.handle("POST", "/orders", {"lines": [{"price": 100, "qty": 1}, {"price": 100, "qty": -2}]})
assert st == 400 and any("lines[1].qty" in str(x) for x in e["errors"]), e
st, e = api.handle("POST", "/orders", {"lines": [{"price": -5, "qty": 1}, {"qty": 0}]})
assert st == 400 and any("lines[0].price" in str(x) for x in e["errors"]) \
    and any("lines[1].price" in str(x) for x in e["errors"]) and any("lines[1].qty" in str(x) for x in e["errors"]), e
st, page = api.handle("GET", "/orders")
assert st == 200 and page["total"] == 1, page          # invalid bodies stored nothing

r1 = api.handle("POST", "/orders", {"lines": [{"price": 500, "qty": 1}]}, {"Idempotency-Key": "k-1"})
r2 = api.handle("POST", "/orders", {"lines": [{"price": 500, "qty": 1}]}, {"Idempotency-Key": "k-1"})
assert r1[0] == 201 and r1 == r2, (r1, r2)
st, page = api.handle("GET", "/orders")
assert page["total"] == 2, page

api.reset()
ids = [api.handle("POST", "/orders", {"lines": [{"price": i, "qty": 1}]})[1]["id"] for i in range(23)]
st, page = api.handle("GET", "/orders")
assert st == 200 and page["page"] == 1 and page["size"] == 10 and page["total"] == 23, page
assert [o["id"] for o in page["items"]] == ids[:10], page
st, page = api.handle("GET", "/orders?page=3&size=10")
assert st == 200 and [o["id"] for o in page["items"]] == ids[20:], page
st, page = api.handle("GET", "/orders?page=2&size=50")
assert st == 200 and page["items"] == [], page
for q in ("page=0", "page=-1", "page=x", "size=0", "size=51", "size=abc"):
    st, e = api.handle("GET", f"/orders?{q}")
    assert st == 400 and e.get("errors"), (q, st, e)
print("accepted")
