# -*- coding: utf-8 -*-
"""
pomocnici.py – pomocní pavouci: přečtou víc stránek NAJEDNOU (souběžně), aby tvor nemusel chodit stránku po
stránce.  Majitel to chtěl („použij svoje subagenty, ať ti pomůžou najít informace rychleji“, záznam 16. 12.)
– šest článků po jednom v Safari trvalo minuty, každý s cookie lištou přes půl obrazovky.

Čtou přímo přes HTTP (bez prohlížeče, bez cookie oken): text článku bez menu, patičky a souhlasových lišt.
Stránka „nenalezeno“ (404) se hlásí jako chyba, ne jako nález.

    read_many(["https://…", …]) → [{"url", "final_url", "title", "text", "error"}, …]   (pořadí jako vstup)
"""
import concurrent.futures as cf
import gzip
import html as html_mod
import re
import ssl
import urllib.request
import zlib

import safari as SF

MAX_PAGES = 8
MAX_BYTES = 2_000_000
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
      "Version/18.0 Safari/605.1.15")

_DROP = re.compile(r"<(script|style|noscript|svg|template|iframe|nav|header|footer|aside|form|button|select)\b.*?</\1\s*>",
                   re.S | re.I)
_DROP_BLOCK_ATTR = re.compile(
    r"<(div|section|ul|p)\b[^>]*\b(?:id|class)\s*=\s*\"[^\"]*(?:cookie|consent|gdpr|cmp|newsletter|popup|modal|"
    r"breadcrumb|share|social|related|comment|menu|navbar|sidebar)[^\"]*\"[^>]*>", re.I)
_BLOCK = re.compile(r"</?(p|div|br|li|h[1-6]|tr|section|article|main|blockquote|pre|dd|dt|table|ul|ol)\b[^>]*>", re.I)


def _ssl_context():
    """Certifikáty z certifi (je u anthropic/httpx) – Python z python.org na Macu jinak HTTPS neověří."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


_CTX = None


def _open(req, timeout):
    global _CTX
    if _CTX is None:
        _CTX = _ssl_context()
    return urllib.request.urlopen(req, timeout=timeout, context=_CTX)


def _decode(raw, ctype):
    m = re.search(r"charset=([\w-]+)", ctype or "", re.I) or re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", raw[:4000], re.I)
    enc = m.group(1) if m else "utf-8"
    if isinstance(enc, bytes):
        enc = enc.decode("ascii", "ignore")
    try:
        return raw.decode(enc, "replace")
    except LookupError:
        return raw.decode("utf-8", "replace")


def _strip_block(src, m):
    """Vyhodí celý <div class="cookie…">…</div> (počítá vnoření stejné značky)."""
    tag = m.group(1).lower()
    depth, i = 1, m.end()
    rx = re.compile(r"<(/?)%s\b[^>]*>" % tag, re.I)
    while depth and i < len(src):
        n = rx.search(src, i)
        if not n:
            return src[:m.start()]
        depth += -1 if n.group(1) else 1
        i = n.end()
    return src[:m.start()] + " " + src[i:]


def extract(src, limit=6000):
    """HTML → (titulek, čitelný text).  Přednost má <article> / <main>, když v něm je dost textu."""
    src = str(src or "")
    t = re.search(r"<title[^>]*>(.*?)</title>", src, re.S | re.I)
    title = " ".join(html_mod.unescape(re.sub(r"<[^>]+>", " ", t.group(1))).split()) if t else ""
    body = _DROP.sub(" ", src)
    for _ in range(40):
        m = _DROP_BLOCK_ATTR.search(body)
        if not m:
            break
        body = _strip_block(body, m)
    for tag in ("article", "main"):
        m = re.search(r"<%s\b[^>]*>(.*)</%s>" % (tag, tag), body, re.S | re.I)
        if m and len(re.sub(r"<[^>]+>", "", m.group(1))) > 600:
            body = m.group(1)
            break
    body = _BLOCK.sub("\n", body)
    text = html_mod.unescape(re.sub(r"<[^>]+>", " ", body))
    return title, SF.clean_text(text, limit)


def fetch(url, timeout=12.0, limit=6000, opener=None):
    """Jedna stránka → {"url", "final_url", "title", "text", "error"}."""
    out = {"url": url, "final_url": url, "title": "", "text": "", "error": None}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "cs,en;q=0.7",
                                                   "Accept": "text/html,application/xhtml+xml",
                                                   "Accept-Encoding": "gzip, deflate"})
        with (opener or _open)(req, timeout) as r:
            out["final_url"] = getattr(r, "url", None) or url
            ctype = r.headers.get("Content-Type", "") if getattr(r, "headers", None) else ""
            if ctype and not re.search(r"html|text", ctype, re.I):
                out["error"] = "není to stránka (%s)" % ctype.split(";")[0]
                return out
            raw = r.read(MAX_BYTES)
            encd = (r.headers.get("Content-Encoding", "") if getattr(r, "headers", None) else "").lower()
            if "gzip" in encd:
                raw = gzip.decompress(raw)
            elif "deflate" in encd:
                raw = zlib.decompress(raw)
        out["title"], out["text"] = extract(_decode(raw, ctype), limit)
        if SF.not_found(out["title"], out["text"]):
            out["error"] = "stránka neexistuje (404)"
        elif len(out["text"]) < 200:
            out["error"] = "stránka nemá skoro žádný text (možná potřebuje prohlížeč – zkus open_url)"
    except urllib.error.HTTPError as e:
        out["error"] = "stránka neexistuje (404)" if e.code in (404, 410) else "server odpověděl chybou %s" % e.code
    except Exception as e:
        out["error"] = "nejde načíst (%s)" % (str(e)[:120] or type(e).__name__)
    return out


def read_many(urls, limit=6000, timeout=12.0, fetch_fn=None, stop=None, on_done=None):
    """Až MAX_PAGES stránek souběžně.  stop() → True = přestat čekat; on_done(výsledek) po každé stránce."""
    seen, todo = set(), []
    for u in urls or []:
        u = str(u or "").strip()
        if not u:
            continue
        if not re.match(r"^https?://", u, re.I):
            u = "https://" + u
        if u not in seen:
            seen.add(u)
            todo.append(u)
    todo = todo[:MAX_PAGES]
    res = {}
    fn = fetch_fn or (lambda u: fetch(u, timeout=timeout, limit=limit))
    ex = cf.ThreadPoolExecutor(max_workers=max(1, len(todo)), thread_name_prefix="pomocnik")
    try:
        futs = {ex.submit(fn, u): u for u in todo}
        pending = set(futs)
        while pending:
            done, pending = cf.wait(pending, timeout=0.25, return_when=cf.FIRST_COMPLETED)
            for f in done:
                u = futs[f]
                try:
                    res[u] = f.result()
                except Exception as e:
                    res[u] = {"url": u, "final_url": u, "title": "", "text": "", "error": str(e)[:120]}
                if on_done:
                    on_done(res[u])
            if stop and stop():
                break
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return [res[u] for u in todo if u in res]


def report(results):
    """Výsledky pro model: každá stránka zvlášť, chyby na konci."""
    ok = [r for r in results if not r["error"]]
    bad = [r for r in results if r["error"]]
    parts = ["=== [%d] %s\nURL: %s\n\n%s" % (i + 1, r["title"] or r["final_url"], r["final_url"], r["text"])
             for i, r in enumerate(ok)]
    if bad:
        parts.append("NEPOVEDLO SE (tyhle zdroje nepočítej, případně je zkus přes open_url nebo vyber jiné z "
                     "výsledků hledání):\n" + "\n".join("- %s – %s" % (r["url"], r["error"]) for r in bad))
    return ("Pomocní pavouci přečetli %d z %d stránek.\n\n" % (len(ok), len(results))) + "\n\n".join(parts)
