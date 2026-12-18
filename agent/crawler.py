"""Crawler – hloupé, ale úplné webové nástroje. Žádný model, žádné ořezávání.
Každou akci hlásí přes on_event(kind, data) → doupě, takže je vidět na obrazovce.
Model jen rozhoduje, co zavolat; tenhle modul nic netají a nic nezkracuje.
"""
import gzip, hashlib, html as html_mod, json, os, re, subprocess, tempfile, time, zlib
import urllib.parse, urllib.request, urllib.robotparser
from collections import deque

CHUNK = int(os.getenv("SPIDER_CHUNK_CHARS", "7000"))
MAX_BYTES = int(os.getenv("SPIDER_MAX_BYTES", "12000000"))
TIMEOUT = float(os.getenv("SPIDER_HTTP_TIMEOUT", "20"))
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
      "(KHTML, like Gecko) Version/18.0 Safari/605.1.15")

BLOCK = re.compile(r"</?(p|div|br|li|tr|h[1-6]|section|article|blockquote|pre|td|th|figcaption)\b[^>]*>", re.I)
DROP = re.compile(r"<(script|style|noscript|svg|iframe|template|form)\b[^>]*>.*?</\1>", re.S | re.I)
BOILER = re.compile(r"<(div|aside|section|ul|header|footer)\b[^>]*(?:class|id)=\"[^\"]*"
                    r"(?:cookie|consent|banner|menu|navbar|sidebar|share|social|comment|promo|"
                    r"newsletter|breadcrumb|advert|related|paywall)[^\"]*\"[^>]*>.*?</\1>", re.S | re.I)
PAYWALL = ("přihlaste se", "předplatit", "subscribe to continue", "sign in to read",
           "zbývá vám", "pro předplatitele", "jsme rádi, že vás zajímá")

SOURCES = (
    {"name": "DuckDuckGo", "url": "https://html.duckduckgo.com/html/?q={q}", "parse": "ddg"},
    {"name": "Bing", "url": "https://www.bing.com/search?q={q}&count=30", "parse": "bing"},
    {"name": "Brave", "url": "https://search.brave.com/search?q={q}", "parse": "generic"},
    {"name": "Mojeek", "url": "https://www.mojeek.com/search?q={q}", "parse": "generic"},
    {"name": "Startpage", "url": "https://www.startpage.com/sp/search?query={q}", "parse": "generic"},
    {"name": "Marginalia", "url": "https://search.marginalia.nu/search?query={q}", "parse": "generic"},
    {"name": "Google", "url": "https://www.google.com/search?q={q}&num=30&hl=cs", "parse": "google"},
    {"name": "Wikipedia", "url": "https://cs.wikipedia.org/w/api.php?action=query&list=search&srsearch={q}&format=json&srlimit=10", "parse": "wiki"},
)
SKIP_HOST = re.compile(r"duckduckgo\.com|bing\.com|google\.|brave\.com|mojeek\.com|startpage\.com|"
                       r"marginalia\.nu|wikipedia\.org/w|pinterest\.")

def norm(u):
    return urllib.parse.urlsplit(u)._replace(fragment="").geturl().rstrip("/")

def strip_tags(s):
    return html_mod.unescape(re.sub(r"<[^>]+>", " ", s)).strip()

class Crawler:
    def __init__(self, on_event=None, delay=1.0, respect_robots=True, store_dir=None):
        self.on_event = on_event
        self.delay = max(0.0, delay)
        self.respect_robots = respect_robots
        self.store_dir = store_dir
        self.docs = {}
        self.seen = set()
        self._robots = {}
        self._last = {}
        if store_dir:
            os.makedirs(store_dir, exist_ok=True)

    def ev(self, kind, **data):
        if not self.on_event:
            return
        try:
            self.on_event(kind, data)
        except Exception:
            pass

    def _robots_ok(self, url):
        if not self.respect_robots:
            return True
        u = urllib.parse.urlsplit(url)
        rp = self._robots.get(u.netloc)
        if rp is None:
            rp = self._robots[u.netloc] = urllib.robotparser.RobotFileParser()
            rp.set_url("%s://%s/robots.txt" % (u.scheme, u.netloc))
            try:
                rp.read()
            except Exception:
                rp.allow_all = True
        try:
            return rp.can_fetch(UA, url)
        except Exception:
            return True

    def _throttle(self, host):
        wait = self.delay - (time.monotonic() - self._last.get(host, 0.0))
        if wait > 0:
            time.sleep(wait)
        self._last[host] = time.monotonic()

    def fetch(self, url):
        self.ev("fetch", url=url)
        host = urllib.parse.urlsplit(url).netloc
        self._throttle(host)
        req = urllib.request.Request(url, headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,*/*;q=0.8",
            "Accept-Language": "cs,en;q=0.8", "Accept-Encoding": "gzip, deflate"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            raw = r.read(MAX_BYTES)
            ctype = r.headers.get("Content-Type", "")
            enc = r.headers.get("Content-Encoding", "")
            final = r.geturl()
        if "gzip" in enc:
            raw = gzip.decompress(raw)
        elif "deflate" in enc:
            raw = zlib.decompress(raw, -zlib.MAX_WBITS)
        return raw, ctype, final

    def extract(self, src, url):
        title = ""
        m = (re.search(r"<title[^>]*>(.*?)</title>", src, re.S | re.I)
             or re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]*)"', src, re.I)
             or re.search(r"<h1[^>]*>(.*?)</h1>", src, re.S | re.I))
        if m:
            title = " ".join(strip_tags(m.group(1)).split())[:200]
        links = []
        for a in re.finditer(r"<a\b[^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", src, re.S | re.I):
            href = urllib.parse.urljoin(url, html_mod.unescape(a.group(1)))
            t = " ".join(strip_tags(a.group(2)).split())
            if href.startswith("http") and len(t) >= 3 and not SKIP_HOST.search(href):
                links.append({"url": href, "text": t[:160]})
        body = DROP.sub(" ", src)
        main = re.search(r"<(article|main)\b[^>]*>(.*?)</\1>", body, re.S | re.I)
        cand = main.group(2) if main and len(main.group(2)) > 1200 else body
        text = strip_tags(BLOCK.sub("\n", BOILER.sub(" ", cand)))
        text = "\n".join(" ".join(l.split()) for l in text.splitlines() if l.strip())
        if len(text) < 400:
            text = "\n".join(" ".join(l.split()) for l in
                             strip_tags(BLOCK.sub("\n", cand)).splitlines() if l.strip())
        try:                                   # řádky cookie / souhlasových oken nejsou obsah (záznam 16. 12.)
            import safari as SF
            text = "\n".join(SF.strip_consent(text.splitlines()))
        except Exception:
            pass
        uniq, seen = [], set()
        for l in links:
            if norm(l["url"]) not in seen:
                seen.add(norm(l["url"]))
                uniq.append(l)
        return {"title": title, "url": url, "text": text, "links": uniq}

    def pdf_text(self, data):
        try:
            from Quartz import PDFDocument
            from Foundation import NSData
            d = PDFDocument.alloc().initWithData_(NSData.dataWithBytes_length_(data, len(data)))
            if d:
                return " ".join((d.stringForPage_(i) or "") for i in range(d.pageCount()))
        except Exception:
            pass
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(data)
            p = f.name
        try:
            return subprocess.run(["pdftotext", "-layout", p, "-"],
                                  capture_output=True, text=True, timeout=60).stdout
        except Exception:
            return ""
        finally:
            os.unlink(p)

    @staticmethod
    def _zakryj(doc):
        """Známé tajné hodnoty (dovednosti.TAJNE) pryč z textu a titulku nálezu – dřív, než se uloží do store_dir
        nebo odejdou modelu / do kartičky.  Jen zaregistrované hodnoty, běžný obsah zůstává."""
        try:
            import dovednosti
        except Exception:
            return doc
        for k in ("title", "text"):
            if isinstance(doc.get(k), str):
                doc[k] = dovednosti.zakryj_znama(doc[k])
        return doc

    def read(self, url, chunk=1):
        url = norm(url)
        doc = self.docs.get(url)
        if not doc:
            raw, ctype, final = self.fetch(url)
            url = norm(final)
            if "pdf" in ctype or url.lower().endswith(".pdf"):
                doc = {"title": os.path.basename(urllib.parse.urlsplit(url).path), "url": url,
                       "text": self.pdf_text(raw), "links": [], "kind": "pdf"}
            elif "json" in ctype:
                doc = {"title": url, "url": url, "links": [], "kind": "json",
                       "text": json.dumps(json.loads(raw.decode("utf-8", "replace")),
                                          ensure_ascii=False, indent=2)[:400000]}
            else:
                doc = self.extract(raw.decode("utf-8", "replace"), url)
                doc["kind"] = "html"
            self._zakryj(doc)
            self.docs[url] = doc
            if self.store_dir:
                name = hashlib.sha1(url.encode()).hexdigest()[:16] + ".txt"
                with open(os.path.join(self.store_dir, name), "w") as f:
                    f.write("%s\n%s\n\n%s" % (doc["title"], url, doc["text"]))
            if any(k in doc["text"].lower() for k in PAYWALL) and len(doc["text"]) < 3000:
                self.ev("paywall", url=url, hint="paywall/přihlášení – zkus Safari majitele")
            self.ev("read", url=url, title=doc["title"], chars=len(doc["text"]),
                    preview=doc["text"][:300], links=len(doc["links"]))
        parts = self._chunks(doc["text"])
        n = max(1, min(int(chunk or 1), len(parts)))
        return {"title": doc["title"], "url": doc["url"], "kind": doc.get("kind", "html"),
                "chars": len(doc["text"]), "chunk": n, "chunks": len(parts),
                "text": parts[n - 1] if parts else "",
                "links": [l["url"] for l in doc["links"][:30]],
                "stored": os.path.join(self.store_dir or "",
                                       hashlib.sha1(doc["url"].encode()).hexdigest()[:16] + ".txt")}

    def prefer_rendered(self, url, text):
        """Stránka vykreslená JavaScriptem (výsledky hledání, detail doplněný skriptem): když prohlížeč ukazuje
        výrazně víc textu, než dalo syrové HTML, platí text z prohlížeče. Vrací True, když se text vyměnil."""
        doc = self.docs.get(norm(url))
        text = (text or "").strip()
        if not doc or doc.get("kind") != "html" or not text:
            return False
        if len(text) < len(doc["text"]) * 1.2 + 100:
            return False
        doc["text"] = text[:400000]
        self._zakryj(doc)
        if self.store_dir:
            name = hashlib.sha1(doc["url"].encode()).hexdigest()[:16] + ".txt"
            with open(os.path.join(self.store_dir, name), "w") as f:
                f.write("%s\n%s\n\n%s" % (doc["title"], doc["url"], doc["text"]))
        return True

    @staticmethod
    def _chunks(text):
        out, cur = [], ""
        for para in text.splitlines():
            if cur and len(cur) + len(para) + 1 > CHUNK:
                out.append(cur)
                cur = ""
            cur += para + "\n"
        if cur.strip():
            out.append(cur)
        return out or [""]

    def search(self, query, limit=10, sources=None):
        q = urllib.parse.quote_plus(" ".join(str(query).split())[:400])
        out, seen = [], set()
        for s in (sources or SOURCES):
            if len(out) >= limit:
                break
            self.ev("search", source=s["name"], query=q)
            try:
                raw, ctype, final = self.fetch(s["url"].format(q=q))
            except Exception as e:
                self.ev("source_fail", source=s["name"], error=str(e)[:120])
                continue
            for r in self._parse(raw.decode("utf-8", "replace"), s["parse"], final):
                k = norm(r["url"])
                if k in seen:
                    continue
                seen.add(k)
                r["source"] = s["name"]
                out.append(r)
                self.ev("found", title=r["title"], url=r["url"], source=s["name"])
                if len(out) >= limit:
                    break
        return out

    def _parse(self, src, how, base):
        res = []

        def add(t, h, snip=""):
            h = urllib.parse.urljoin(base, html_mod.unescape(h))
            t = " ".join(strip_tags(t).split())[:200]
            if t and h.startswith("http") and not SKIP_HOST.search(h):
                res.append({"title": t, "url": h,
                            "snippet": " ".join(strip_tags(snip).split())[:300]})

        if how == "wiki":
            try:
                for r in json.loads(src)["query"]["search"]:
                    add(r["title"], "https://cs.wikipedia.org/wiki/" +
                        urllib.parse.quote(r["title"].replace(" ", "_")),
                        re.sub(r"<[^>]+>", "", r.get("snippet", "")))
            except Exception:
                pass
        elif how == "ddg":
            for m in re.finditer(r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
                                 src, re.S | re.I):
                h = m.group(1)
                if "uddg=" in h:
                    h = urllib.parse.parse_qs(urllib.parse.urlsplit(h).query).get("uddg", [h])[0]
                add(m.group(2), h)
        elif how == "bing":
            for m in re.finditer(r'<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', src, re.S | re.I):
                add(m.group(2), m.group(1))
        elif how == "google":
            for m in re.finditer(r'<a[^>]+href="/url\?q=([^"&]+)[^"]*"[^>]*>(.*?)</a>', src, re.S | re.I):
                add(m.group(2), urllib.parse.unquote(m.group(1)))
        if not res:
            for m in re.finditer(r'<a\b[^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>', src, re.S | re.I):
                if len(strip_tags(m.group(2))) >= 20:
                    add(m.group(2), m.group(1))
        return res

    def crawl(self, start, depth=2, limit=40, same_domain=True):
        start = norm(start)
        host = urllib.parse.urlsplit(start).netloc
        q = deque([(start, 0)])
        self.seen.add(start)
        done = []
        while q and len(done) < limit:
            url, d = q.popleft()
            if not self._robots_ok(url):
                self.ev("skip", url=url, why="robots.txt")
                continue
            try:
                doc = self.read(url)
            except Exception as e:
                self.ev("skip", url=url, why=str(e)[:100])
                continue
            done.append({"url": doc["url"], "title": doc["title"], "chars": doc["chars"]})
            self.ev("crawled", url=doc["url"], done=len(done), limit=limit, chars=doc["chars"])
            if d >= depth:
                continue
            for l in (self.docs.get(url, {}).get("links") or []):
                k = norm(l["url"])
                if seen_or_skip(k, self.seen, host, same_domain):
                    continue
                self.seen.add(k)
                q.append((k, d + 1))
                self.ev("queue", url=k, depth=d + 1, queued=len(q))
        self.ev("crawl_done", pages=len(done), url=start)
        return done


def seen_or_skip(k, seen, host, same_domain):
    return k in seen or (same_domain and urllib.parse.urlsplit(k).netloc != host)
