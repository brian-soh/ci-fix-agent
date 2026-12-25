import json
from urllib3.util.url import Url, parse_url
out = {}
def t(k, f):
    try: out[k] = str(f())
    except Exception as e: out[k] = f"{type(e).__name__}: {e}"
for u in ["mailto:a@b.c", "urn:isbn:0451450523", "http://example.com", "http://example.com:80/path?x#y", "file:///etc/hosts", "//host/path",
          "/path", "http:///path", "HTTP://user:pw@host:1/", "tel:+1-816", "data:text/plain,hi", "mailto:", "a:b/c", "http:", "unix:/run/x.sock",
          "javascript:alert(1)", "http://", "http://[::1]/x", "mailto:a@b.c?subject=x", "http://user@/x", "http://:80/x", "urn:a:b#frag", "x://y?z", "?q", "a.b.c/d"]:
    t(f"parse {u}", lambda: (parse_url(u).url, tuple(parse_url(u))))
for kw in [dict(scheme="http", path="/x"), dict(scheme="http", host="h"), dict(scheme="http", auth="u", path="/"), dict(scheme="http", port=80, path="/a"),
           dict(scheme="mailto", path="a"), dict(scheme="http", host=""), dict(scheme="file", host="", path="/etc"), dict(scheme="http"), dict(host="h", path="p")]:
    t(f"Url {kw}", lambda: Url(**kw).url)
print("@@PROBE@@" + json.dumps(out))
