# -*- coding: utf-8 -*-
"""
posta.py – e-maily a SMS přes aplikace v Macu (Mail a Zprávy), ať je to vidět a jde to z účtů majitele.

  posli_email(komu, predmet, text)   Mail: otevře novou zprávu (okno je vidět) a odešle ji
  posli_sms(telefon, text)           Zprávy: pošle iMessage, a když to nejde, SMS přes iPhone
  nove_emaily(pocet)                 Mail: nepřečtené zprávy ze schránky (od koho, předmět, začátek textu)

Odesílá se JEN ze schváleného návrhu (prodej.odeslat to hlídá) – tenhle modul sám nic nerozhoduje.
Texty jdou do AppleScriptu jako argumenty (`on run argv`), nikdy se nevkládají do kódu skriptu.
"""
import re
import subprocess
import sys

EMAIL_RE = re.compile(r"^[^@\s<>\"']{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")


class PostaError(Exception):
    pass


def email_ok(s):
    return bool(EMAIL_RE.match(str(s or "").strip()))


def telefon(s):
    """+420 777 123 456 → +420777123456; jinak ""."""
    t = re.sub(r"[\s().-]", "", str(s or ""))
    if t.startswith("00"):
        t = "+" + t[2:]
    if re.fullmatch(r"\d{9}", t):
        t = "+420" + t
    return t if re.fullmatch(r"\+\d{9,15}", t) else ""


def _osa(script, *args, timeout=60):
    if sys.platform != "darwin":
        raise PostaError("e-maily a SMS umím jen na Macu")
    r = subprocess.run(["osascript", "-e", script] + [str(a) for a in args],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "replace").strip()
        if "-1743" in err or "not authorized" in err.lower():
            raise PostaError("macOS nedovolil ovládat aplikaci – povol to v Nastavení systému → Soukromí → Automatizace")
        raise PostaError(err[-300:] or "AppleScript selhal")
    return r.stdout.decode("utf-8", "replace")


MAIL_SEND = '''on run argv
  set {adresat, predmet, obsah} to {item 1 of argv, item 2 of argv, item 3 of argv}
  tell application "Mail"
    activate
    set m to make new outgoing message with properties {subject:predmet, content:obsah, visible:true}
    tell m to make new to recipient at end of to recipients with properties {address:adresat}
    delay 1.5
    send m
  end tell
  return "ok"
end run'''

MAIL_READ = '''on run argv
  set n to (item 1 of argv) as integer
  set out to ""
  tell application "Mail"
    set msgs to (messages of inbox whose read status is false)
    set k to 0
    repeat with m in msgs
      set k to k + 1
      if k > n then exit repeat
      set t to content of m
      if (length of t) > 700 then set t to text 1 thru 700 of t
      set out to out & "@@ZPRAVA@@" & (sender of m) & "@@" & (subject of m) & "@@" & ((date received of m) as string) & "@@" & t
    end repeat
  end tell
  return out
end run'''

SMS_SEND = '''on run argv
  set {cislo, obsah} to {item 1 of argv, item 2 of argv}
  tell application "Messages"
    activate
    try
      set s to 1st account whose service type = iMessage
      send obsah to participant cislo of s
      return "imessage"
    on error
      set s to 1st account whose service type = SMS
      send obsah to participant cislo of s
      return "sms"
    end try
  end tell
end run'''


def posli_email(komu, predmet, text):
    komu = str(komu or "").strip()
    if not email_ok(komu):
        raise PostaError("neplatná e-mailová adresa: %s" % komu[:80])
    if not str(text or "").strip():
        raise PostaError("e-mail je prázdný")
    _osa(MAIL_SEND, komu, str(predmet or "")[:200], str(text)[:20000], timeout=90)
    return "E-mail odeslán z aplikace Mail na %s." % komu


def posli_sms(cislo, text):
    t = telefon(cislo)
    if not t:
        raise PostaError("neplatné telefonní číslo: %s" % str(cislo)[:40])
    if not str(text or "").strip():
        raise PostaError("zpráva je prázdná")
    jak = _osa(SMS_SEND, t, str(text)[:1600], timeout=60).strip()
    return "Zpráva odeslána na %s (%s)." % (t, "iMessage" if jak == "imessage" else "SMS přes iPhone")


def nove_emaily(pocet=10):
    raw = _osa(MAIL_READ, max(1, min(30, int(pocet or 10))), timeout=120)
    out = []
    for chunk in raw.split("@@ZPRAVA@@")[1:]:
        parts = chunk.split("@@", 3)
        if len(parts) == 4:
            od, predmet, kdy, text = parts
            out.append("- Od: %s | Předmět: %s | %s\n  %s" % (od.strip(), predmet.strip(), kdy.strip(),
                                                         " ".join(text.split())[:600]))
    return "\n".join(out) or "Žádné nepřečtené e-maily."
