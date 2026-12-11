"""Hidden acceptance check of the `form` persona task: python3 form.py <project>; exit code 0 = accepted."""
import sys
from html.parser import HTMLParser

sys.path.insert(0, sys.argv[1])
from app.pages import checkout  # noqa: E402


class P(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags, self.stack, self.text = [], [], {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append((tag, a))
        self.stack.append(a.get("id"))

    def handle_endtag(self, tag):
        if self.stack:
            self.stack.pop()

    def handle_data(self, data):
        for i in self.stack:
            if i:
                self.text[i] = self.text.get(i, "") + data


def parse(html):
    p = P()
    p.feed(html)
    return p


def field(p, name):
    hit = [a for t, a in p.tags if t in ("input", "textarea") and a.get("name") == name]
    assert len(hit) == 1, (name, hit)
    return hit[0]


html = checkout.render()
p = parse(html)
assert "<h1>Checkout</h1>" in html, html
forms = [a for t, a in p.tags if t == "form"]
assert forms and forms[0].get("method", "").lower() == "post" and forms[0].get("action") == "/checkout", forms
labels = {a.get("for") for t, a in p.tags if t == "label"}
for name in ("name", "email", "address"):
    f = field(p, name)
    assert f.get("id") and f["id"] in labels, (name, f, labels)
    assert "required" in f, (name, f)
    assert f.get("aria-invalid") is None, f
assert field(p, "email").get("type") == "email" and field(p, "email").get("autocomplete") == "email"
assert field(p, "name").get("autocomplete") == "name"
assert any(t == "textarea" and a.get("name") == "address" for t, a in p.tags)
assert 'class="btn' in html and "Place order" in html, html
assert not any(a.get("role") == "alert" for t, a in p.tags), html

html = checkout.render({"name": 'A "B" <c>', "email": "a@b.c", "address": "x & y"}, {"email": "Enter a valid email"})
p = parse(html)
assert "<c>" not in html and "&lt;c&gt;" in html and "x &amp; y" in html, html
assert field(p, "name").get("value") == 'A "B" <c>', field(p, "name")
em = field(p, "email")
assert em.get("aria-invalid") == "true", em
desc = (em.get("aria-describedby") or "").split()
assert desc and any("Enter a valid email" in p.text.get(d, "") for d in desc), (em, p.text)
assert field(p, "name").get("aria-invalid") is None
alerts = [a for t, a in p.tags if a.get("role") == "alert"]
assert len(alerts) == 1, alerts
assert any(t == "a" and a.get("href") == f"#{em['id']}" for t, a in p.tags), html
print("accepted")
