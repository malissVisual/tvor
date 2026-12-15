# -*- coding: utf-8 -*-
"""
video.py – krok 1 prodejního cyklu: tvor se natočí při práci a sestříhá z toho 30s video na výšku s titulky.

  Natacec      nahrává obrazovku (ffmpeg avfoundation, záloha `screencapture -v`). Tvor na ploše je vidět,
               protože jeho okno se ze záznamu nevylučuje.
  strih()      podle událostí z prodej.udalost (hledá, otevírá, píše, hotovo) vybere nejzajímavější chvíle,
               složí je do 1080×1920 (rozmazané pozadí + obraz + nadpis + titulek), konec s výzvou „Napiš DEMO“,
               a k tomu titulky.srt.
  natoc()      celé dohromady: nahrát → pustit úkol → zastavit → sestříhat → návrh „video“ do fronty ke schválení.

ffmpeg bere z balíčku imageio-ffmpeg (instaluje se s tvorem), jinak z PATH.
"""
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

import prodej

W, H = 1080, 1920
FPS = 30
CIL_S = float(os.getenv("VIDEO_DELKA") or 30)          # cílová délka videa
MAX_NAHRAVANI_S = 900
FONTS = ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
         "/Library/Fonts/Arial.ttf", "/System/Library/Fonts/Helvetica.ttc",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf")
KONEC = os.getenv("VIDEO_VYZVA") or "Chceš ho taky? Napiš DEMO"


class VideoError(Exception):
    pass


def ffmpeg():
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception:
        pass
    exe = shutil.which("ffmpeg")
    if not exe:
        raise VideoError("chybí ffmpeg – přeinstaluj tvora (balíček imageio-ffmpeg)")
    return exe


def _run(cmd, timeout=600):
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if r.returncode != 0:
        raise VideoError("ffmpeg selhal: " + r.stderr.decode("utf-8", "replace")[-400:])
    return r


def delka(path):
    r = subprocess.run([ffmpeg(), "-hide_banner", "-i", path], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr.decode("utf-8", "replace"))
    if not m:
        raise VideoError("nahrávka je poškozená nebo prázdná")
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


_FILTERS = {}


def umi(filtr):
    if filtr not in _FILTERS:
        try:
            r = subprocess.run([ffmpeg(), "-hide_banner", "-filters"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
            _FILTERS[filtr] = (" %s " % filtr) in r.stdout.decode("utf-8", "replace")
        except Exception:
            _FILTERS[filtr] = False
    return _FILTERS[filtr]


def font():
    for f in FONTS:
        if os.path.isfile(f):
            return f
    return None


# ---------------------------------------------------------------------------------------- nahrávání
class Natacec:
    def __init__(self):
        self.proc, self.path, self.how = None, None, None

    @staticmethod
    def _screen_index(exe):
        r = subprocess.run([exe, "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        m = re.search(r"\[(\d+)\] Capture screen 0", r.stderr.decode("utf-8", "replace"))
        return m.group(1) if m else "1"

    def start(self, path):
        if sys.platform != "darwin":
            raise VideoError("nahrávat obrazovku umím jen na Macu")
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        exe = ffmpeg()
        idx = self._screen_index(exe)
        for codec in (["-c:v", "libx264", "-preset", "ultrafast", "-crf", "23"], ["-c:v", "h264_videotoolbox", "-b:v", "10M"]):
            cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-f", "avfoundation", "-capture_cursor", "1",
                   "-framerate", str(FPS), "-i", idx + ":none", "-t", str(MAX_NAHRAVANI_S),
                   "-vf", "scale='min(1920,iw)':-2", "-pix_fmt", "yuv420p"] + codec + [path]
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            time.sleep(2.0)
            if p.poll() is None:
                self.proc, self.how = p, "ffmpeg"
                return self
        mov = os.path.splitext(path)[0] + ".mov"          # záloha: vestavěné nahrávání macOS
        p = subprocess.Popen(["screencapture", "-v", "-C", "-x", "-V", str(MAX_NAHRAVANI_S), mov],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        time.sleep(1.5)
        if p.poll() is not None:
            raise VideoError("obrazovku nejde nahrávat – povol Terminálu „Nahrávání obrazovky“ v Nastavení systému")
        self.proc, self.how, self.path = p, "screencapture", mov
        return self

    def stop(self):
        p = self.proc
        if p is None:
            return self.path
        try:
            if self.how == "ffmpeg":
                try:
                    p.stdin.write(b"q")
                    p.stdin.flush()
                except Exception:
                    p.send_signal(signal.SIGINT)
            else:
                p.send_signal(signal.SIGINT)
            p.wait(timeout=30)
        except Exception:
            p.kill()
        self.proc = None
        if not self.path or not os.path.isfile(self.path) or os.path.getsize(self.path) < 1000:
            raise VideoError("nahrávka se neuložila")
        return self.path


# ---------------------------------------------------------------------------------------- výběr chvil
def vyber(dur, events, cil=CIL_S):
    """→ [(od, do, titulek)] – nejzajímavější chvíle, dohromady zhruba `cil` sekund, v pořadí, jak šly."""
    if dur <= cil + 0.5:
        lab = max(events, key=lambda e: e[1])[2] if events else ""
        return [(0.0, dur, lab)]
    okna = []
    for t, w, lab in events:
        a, b = max(0.0, t - 1.2), min(dur, t + 3.8)
        if b - a > 1:
            okna.append((w, a, b, lab))
    okna.append((100, max(0.0, dur - 4.0), dur, next((e[2] for e in events if e[2].startswith("Hotovo")), "Hotovo ✓")))
    okna.append((50, 0.0, min(dur, 3.0), events[0][2] if events else ""))           # začátek: kde to začíná
    okna.sort(key=lambda x: (-x[0], x[1]))
    vybrane = []

    def soucet(xs):
        xs = sorted(xs)
        tot, end = 0.0, -1.0
        for a, b in xs:
            a = max(a, end)
            if b > a:
                tot += b - a
                end = b
        return tot
    for w, a, b, lab in okna:
        if soucet([(x[0], x[1]) for x in vybrane] + [(a, b)]) > cil:
            continue
        vybrane.append((a, b, lab, w))
    n = 16                                                          # doplnit rovnoměrnými výseky do ~cíle
    for i in sorted(range(n), key=lambda i: (i % 2, i)):
        if soucet([(x[0], x[1]) for x in vybrane]) >= cil - 2.5:
            break
        a = (dur - 4.0) * (i + 0.5) / n
        b = min(dur, a + 3.0)
        if soucet([(x[0], x[1]) for x in vybrane] + [(a, b)]) <= cil:
            vybrane.append((a, b, "", 0))
    vybrane.sort()
    out = []                                                        # sloučit překryvy, titulek s nejvyšší váhou
    for a, b, lab, w in vybrane:
        if out and a <= out[-1][1] + 0.3:
            pa, pb, plab, pw = out[-1]
            out[-1] = (pa, max(pb, b), lab if w > pw and lab else plab, max(w, pw))
        else:
            out.append((a, b, lab, w))
    return [(round(a, 2), round(b, 2), lab) for a, b, lab, w in out]


def zalom(text, sirka):
    words, lines, cur = str(text or "").split(), [], ""
    for wd in words:
        if cur and len(cur) + 1 + len(wd) > sirka:
            lines.append(cur)
            cur = wd
        else:
            cur = (cur + " " + wd).strip()
    if cur:
        lines.append(cur)
    return "\n".join(lines[:3])


def _srt_cas(s):
    ms = int(round(s * 1000))
    return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def _q(path):
    return "'" + path.replace("\\", "/").replace("'", "'\\''").replace(":", "\\:") + "'"


# ---------------------------------------------------------------------------------------- střih
def strih(raw, events, out_dir, nadpis, vyzva=KONEC):
    """→ {"video": cesta, "srt": cesta, "delka": s, "titulky": bool}"""
    exe = ffmpeg()
    dur = delka(raw)
    useky = vyber(dur, events)
    os.makedirs(out_dir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="tvor-strih-")
    f = font()
    text_ok = bool(f) and umi("drawtext")
    nadpis = zalom(nadpis, 24)
    parts, srt, cas = [], [], 0.0
    try:
        for i, (a, b, lab) in enumerate(useky):
            ln = max(0.5, b - a)
            last = i == len(useky) - 1
            g = ("[0:v]fps=%d,split[a][b];"
                 "[a]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=12:2,"
                 "eq=brightness=-0.18,scale=%d:%d[bg];"
                 "[b]scale=%d:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2-40" % (FPS, W, H, W - 40))
            if text_ok:
                def dt(name, content, size, y, extra=""):
                    p = os.path.join(tmp, "%s%d.txt" % (name, i))
                    with open(p, "w", encoding="utf-8") as fh:
                        fh.write(content)
                    return (",drawtext=fontfile=%s:textfile=%s:expansion=none:fontsize=%d:fontcolor=white:"
                            "line_spacing=10:borderw=5:bordercolor=black@0.85:x=(w-text_w)/2:y=%s%s" % (_q(f), _q(p), size, y, extra))
                if nadpis:
                    g += dt("n", nadpis, 60, "150")
                if lab:
                    g += dt("t", zalom(lab, 22), 66, "h-430", ":box=1:boxcolor=black@0.55:boxborderw=22")
                if last and vyzva:
                    g += dt("v", zalom(vyzva, 18), 96, "(h-text_h)/2",
                            ":box=1:boxcolor=0x5dff9e@0.92:fontcolor=0x04240f:borderw=0:boxborderw=40:enable='gte(t,%.2f)'" % max(0, ln - 2.8))
            g += "[v]"
            out = os.path.join(tmp, "p%02d.mp4" % i)
            _run([exe, "-hide_banner", "-loglevel", "error", "-y", "-ss", "%.2f" % a, "-t", "%.2f" % ln, "-i", raw,
                  "-filter_complex", g, "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                  "-pix_fmt", "yuv420p", "-r", str(FPS), out])
            parts.append(out)
            if lab:
                srt.append((cas, cas + ln, lab))
            if last and vyzva:
                srt.append((cas + max(0, ln - 2.8), cas + ln, vyzva))
            cas += ln
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w", encoding="utf-8") as fh:
            fh.write("".join("file %s\n" % _q(p).replace("\\:", ":") for p in parts))
        video = os.path.join(out_dir, "video.mp4")
        _run([exe, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst,
              "-c", "copy", "-movflags", "+faststart", video])
        srt_path = os.path.join(out_dir, "titulky.srt")
        with open(srt_path, "w", encoding="utf-8") as fh:
            for n, (s, e, t) in enumerate(srt, 1):
                fh.write("%d\n%s --> %s\n%s\n\n" % (n, _srt_cas(s), _srt_cas(e), t))
        return {"video": video, "srt": srt_path, "delka": round(cas, 1), "titulky": text_ok, "useku": len(useky)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------------------- celé natáčení
def _slug(s):
    s = prodej._norm(s).replace(":", " ")
    return "-".join(s.split()[:6])[:50] or "ukazka"


def natoc(client, spider, run_task, ukol, nahravac=None):
    """Nahraje, jak tvor dělá `ukol`, sestříhá a dá video do fronty ke schválení.  → {"answer", "sources"}"""
    import obchod
    rel_dir = os.path.join(obchod.OUT_DIR, "videa", time.strftime("%Y-%m-%d-%H%M") + "-" + _slug(ukol))
    out_dir = os.path.join(obchod.BASE, rel_dir)
    rec = nahravac or Natacec()
    try:
        rec.start(os.path.join(out_dir, "nahravka.mp4"))
    except VideoError as e:
        return {"answer": "⚠️ Natočit to nejde: %s." % e, "sources": []}
    try:
        spider.overlay.status("🎬 Natáčím ukázku")
    except Exception:
        pass
    prodej.nahravani_start()
    res = None
    try:
        res = run_task(client, spider, ukol)
    finally:
        ev = prodej.nahravani_stop()
        try:
            raw = rec.stop()
        except VideoError as e:
            raw, chyba = None, str(e)
    if raw is None:
        return {"answer": "⚠️ Úkol proběhl, ale nahrávka se neuložila (%s)." % chyba, "sources": []}
    try:
        spider.overlay.status("✂️ Stříhám video")
    except Exception:
        pass
    try:
        info = strih(raw, ev, out_dir, "Tvor: " + ukol[:70])
    except VideoError as e:
        return {"answer": "⚠️ Nahrávka je v `%s`, ale střih selhal: %s" % (os.path.relpath(raw, obchod.BASE), e), "sources": []}
    rel = os.path.relpath(info["video"], obchod.BASE)
    shrnuti = " · ".join(lab for _, _, lab in vyber(delka(raw), ev) if lab)[:600]
    item = prodej.navrh({"typ": "video", "text": "Ukázka: %s\nZáběry: %s" % (ukol, shrnuti or "celá práce zrychleně"),
                         "priloha": rel, "proc": "%s s, %s" % (info["delka"], "s titulky" if info["titulky"] else "bez vypálených titulků (jsou v .srt)")})
    prodej.natoceni_hotovo(ukol, rel)
    prodej._ukaz(spider, "Nové video ke schválení")
    odp = str((res or {}).get("answer") or "")
    return {"answer": "### 🎬 Video je hotové (%s s)\n`%s`\n\nČeká v kartě **Ke schválení** jako %s. "
                      "Původní nahrávka je vedle (`nahravka`).\n\n%s" % (info["delka"], rel, item["id"], odp[:1500]),
            "sources": (res or {}).get("sources") or []}
