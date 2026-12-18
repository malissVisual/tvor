# Krok (oddíl 3 zadání): každá akce se vstupem je jeden ověřený krok – neplatný krok se odmítne bez vstupu,
# po změně prostředí od posledního snímku se vstup nevydá (model dostane nový snímek) a výsledek se rozliší
# na splněno / zamítnuto / přerušeno / chyba / nejasné.
# Spuštění: python3 -m pytest tests/test_krok.py   (jde i python3 tests/test_krok.py)
import os
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "agent")))
os.environ.setdefault("SPIDER_NO_LOG", "1")
import permissions as P  # noqa: E402
import computer_agent as CA  # noqa: E402
import desktop as D  # noqa: E402
import kontakt as K  # noqa: E402

SAFARI = {"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 7}
MAIL = {"name": "Mail", "bundle_id": "com.apple.mail", "pid": 8}


class Desk:
    def __init__(self):
        self.front = SAFARI
        self.cursor = (500.0, 400.0)
        self.clicks, self.typed, self.keys = [], [], []
        self.png = b"\x89PNG-A"
        self.shots = 0
        self.el = {"role": "AXButton", "title": "Hledat"}
        self.focus = {"role": "AXTextField", "value": ""}
        self.wins = [{"id": 11, "pid": 7, "bounds": (100, 50, 1400, 950), "layer": 0, "alpha": 1.0}]
        self.title = "Facebook"
        self.on_click = None

    def screen_size(self): return 1920, 1080

    def screenshot(self, w, h):
        self.shots += 1
        return self.png

    def cursor_position(self): return self.cursor
    def frontmost_app(self): return self.front
    def element_at(self, x, y): return dict(self.el) if self.el else None
    def focused_element(self): return dict(self.focus) if self.focus else None
    def window_title(self, pid=None): return self.title
    def windows(self): return [dict(w) for w in self.wins]
    def app_at(self, x, y): return dict(self.front, window_title=self.title)

    def click(self, x, y, button="left", count=1, mods=()):
        self.clicks.append((round(x), round(y)))
        self.cursor = (x, y)
        if self.on_click:
            self.on_click()

    def type_text(self, text, stop=None):
        self.typed.append(text)
        if self.focus is not None:
            self.focus["value"] = (self.focus.get("value") or "") + text

    def key(self, text, repeat=1, stop=None): self.keys.append(text)


class DialogDesk(Desk):
    def __init__(self):
        super().__init__()
        self.dlg = None

    def dialog_info(self): return self.dlg


class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t


def _ex(desk, visual=None):
    pol = P.Policy(dict(P.FACTORY, computer_control=True, typing=True, see_screen=True, confirm="never"))
    ex = CA.Executor(pol, desktop=desk, visual_cb=visual, sleep=lambda t: None, stop_event=threading.Event())
    ex.ceka_na_mys = False
    ex._hodiny = Clock()
    ex.refresh_geometry()
    return ex


def _xy(ex, x, y):
    return list(ex.geometry.to_api(x, y))


def _txt(out):
    return "\n".join(b["text"] for b in out.content if b.get("type") == "text")


def setup_function(_):
    K._reset_pro_testy()
    D.OWNER_INPUT[0] = 0.0
    CA.PAUSE.clear()


# ------------------------------------------------------------------ Krok: validace (kontakt.py)
def test_krok_validace_v_kontaktu():
    scr = (1456, 819)
    assert "neznámá operace" in K.Krok(action="smaz_vse").over(scr)
    assert "chybí cíl" in K.Krok(action="left_click", target=None).over(scr)
    assert K.Krok(action="left_click", target=K.Cil(kurzor=True)).over(scr) is None
    assert "není konečné" in K.Krok(action="left_click", arguments={"coordinate": [float("nan"), 3]},
                                    target=K.Cil(x=float("nan"), y=3)).over(scr)
    assert "mimo obrazovku" in K.Krok(action="left_click", arguments={"coordinate": [5000, 3]},
                                      target=K.Cil(x=5000, y=3)).over(scr)
    assert "neprázdný text" in K.Krok(action="type", arguments={"text": ""}).over(scr)
    assert "scroll_direction" in K.Krok(action="scroll", arguments={"scroll_direction": "šikmo"},
                                        target=K.Cil(kurzor=True)).over(scr)
    assert "scroll_amount" in K.Krok(action="scroll", arguments={"scroll_direction": "up", "scroll_amount": float("inf")},
                                     target=K.Cil(kurzor=True)).over(scr)
    assert "repeat" in K.Krok(action="key", arguments={"text": "Return", "repeat": 0}).over(scr)
    assert "tažení" in K.Krok(action="left_click_drag", arguments={"coordinate": [1, 1]},
                              target=K.Cil(x=1, y=1)).over(scr)
    assert K.Krok(action="type", arguments={"text": "ahoj"}).over(scr) is None


def test_provest_krok_neplatny_nevyda_vstup_platny_jednou():
    cit = []
    vstup = lambda: cit.append(1) or "ok"
    v, why = K.provest_krok(K.Krok(action="type", arguments={"text": ""}), vstup, overlay_bezi=False)
    assert v == K.ZAMITNUTO and "text" in why and cit == []
    v, val = K.provest_krok(K.Krok(action="type", arguments={"text": "a"}, step="01"), vstup, overlay_bezi=False)
    assert v == K.SPLNENO and val == "ok" and cit == [1]


def test_krok_do_logu_bez_obsahu_textu():
    k = K.Krok(action="type", arguments={"text": "tajné heslo"}, expected={"value": "tajné heslo"}, step="03",
               generation=4, surface=K.Povrch(app="test", window_id="w1", revision=18),
               target=K.Cil(id="p7", role="searchbox", name="Hledat soubor"))
    d = k.to_dict()
    assert "tajné" not in str(d)
    assert d["stepId"] == "03" and d["generation"] == 4 and d["surface"]["revision"] == 18
    assert d["target"]["role"] == "searchbox" and d["onUncertain"] == "observe"
    assert k.to_dict(citlive=True)["arguments"]["text"] == "tajné heslo"


def test_provest_reraise_posle_vyjimku_dal():
    def boom():
        raise RuntimeError("stop uprostřed")
    k = K.Kontakt("type")
    try:
        K.provest(k, boom, overlay_bezi=False, reraise=True)
        raise AssertionError("výjimka se ztratila")
    except RuntimeError:
        pass
    assert K.provest(k, boom, overlay_bezi=False)[0] == K.DUPLICITA


# ------------------------------------------------------------------ Executor: odmítnutí bez vstupu
def test_neznama_akce_nan_a_mimo_obrazovku_odmitnuto_bez_vstupu():
    desk = Desk()
    ex = _ex(desk)
    ex.screenshot_blocks()
    for inp in ({"action": "smaz_disk"},
                {"action": "left_click", "coordinate": [float("nan"), 100]},
                {"action": "left_click", "coordinate": [99999, 100]},
                {"action": "double_click", "coordinate": ["x", 1]},
                {"action": "type", "text": ""},
                {"action": "scroll", "coordinate": [100, 100], "scroll_direction": "up", "scroll_amount": float("nan")}):
        out = ex.execute(inp, screenshot_after=False)
        assert out.is_error, inp
        assert "zamítnuto" in _txt(out).lower(), (inp, _txt(out))
    assert desk.clicks == [] and desk.typed == []
    zaznamy = [e for e in ex.log if e.get("action") == "krok"]
    assert len(zaznamy) == 6 and all(e["vysledek"] == K.ZAMITNUTO for e in zaznamy)


# ------------------------------------------------------------------ Executor: čerstvost pozorování
def test_cerstvy_snimek_jeden_klik():
    desk = Desk()
    ex = _ex(desk)
    ex.screenshot_blocks()
    shots = desk.shots
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert not out.is_error, out.content
    assert desk.clicks == [(600, 500)]
    assert desk.shots == shots                    # žádný snímek navíc v běžném toku


def test_zmena_predni_aplikace_mezi_snimkem_a_klikem():
    desk = Desk()
    ex = _ex(desk)
    ex.screenshot_blocks()
    rev = ex._pozorovani["rev"]
    desk.front = MAIL                             # mezitím majitel přepnul do Mailu
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert desk.clicks == []
    assert out.is_error and "Prostředí se od posledního snímku změnilo" in _txt(out) and "Mail" in _txt(out)
    assert out.images, "model musí dostat nový snímek"
    assert ex._pozorovani["rev"] == rev + 1 and ex._pozorovani["pid"] == MAIL["pid"]
    # rozhodne znovu podle nového snímku → klik projde
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert not out.is_error and len(desk.clicks) == 1


def test_okno_se_posunulo_nebo_otevrel_dialog():
    desk = DialogDesk()
    ex = _ex(desk)
    ex.screenshot_blocks()
    desk.wins[0]["bounds"] = (300, 50, 1400, 950)
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert not desk.clicks and "posunulo" in _txt(out)
    desk.dlg = {"app": "Safari", "title": "Opustit stránku?", "buttons": ["Zůstat", "Odejít"]}
    out = ex.execute({"action": "type", "text": "ahoj"}, screenshot_after=False)
    assert not desk.typed and "Opustit stránku?" in _txt(out)


def test_pocitadlo_v_titulku_neni_zmena():
    desk = Desk()
    desk.title = "(2) Facebook"
    ex = _ex(desk)
    ex.screenshot_blocks()
    desk.title = "(3) Facebook"
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert not out.is_error and len(desk.clicks) == 1
    desk.title = "Přihlášení"                      # jiná stránka, než model viděl
    ex.screenshot_blocks()
    desk.title = "Zpráva"
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert len(desk.clicks) == 1 and "titulek" in _txt(out)


def test_stary_snimek_overi_jednim_snimkem():
    desk = Desk()
    ex = _ex(desk)
    ex.screenshot_blocks()
    ex._hodiny.t += CA.KROK_CERSTVE_S + 5        # model přemýšlel dlouho, obrazovka se nezměnila
    shots = desk.shots
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert not out.is_error and len(desk.clicks) == 1 and desk.shots == shots + 1
    ex.screenshot_blocks()
    ex._hodiny.t += CA.KROK_CERSTVE_S + 5
    desk.png = b"\x89PNG-B"                       # mezitím se stránka změnila
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert len(desk.clicks) == 1 and "uplynulo" in _txt(out) and out.images
    # hned znovu (snímek je čerstvý) → projde
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert not out.is_error and len(desk.clicks) == 2


def test_po_souhlasu_majitele_se_staří_snimku_neposuzuje():
    desk = Desk()
    pol = P.Policy(dict(P.FACTORY, computer_control=True, typing=True, see_screen=True, confirm="always"))
    holder = {}

    def confirm(q):
        holder["ex"]._hodiny.t += CA.KROK_CERSTVE_S + 30   # majitel dlouho četl dotaz, panel je ve snímku
        desk.png = b"\x89PNG-s-panelem"
        return True
    ex = holder["ex"] = CA.Executor(pol, desktop=desk, confirm_cb=confirm, sleep=lambda t: None,
                                    stop_event=threading.Event())
    ex.ceka_na_mys, ex._hodiny = False, Clock()
    ex.refresh_geometry()
    ex.screenshot_blocks()
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert not out.is_error and len(desk.clicks) == 1, out.content


def test_prvek_pod_bodem_se_vymenil_behem_pohybu():
    desk = Desk()

    def visual(kind, x, y, **kw):
        if kind == "click":
            desk.el = {"role": "AXButton", "title": "Smazat účet"}   # během natažení chapadla se prvek vyměnil
    ex = _ex(desk, visual)
    ex.screenshot_blocks()
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert desk.clicks == [] and "prvek pod bodem se vyměnil" in _txt(out) and "Smazat účet" in _txt(out)


def test_click_element_nese_roli_a_nazev():
    desk = Desk()
    desk.find_control = lambda text: {"x": 600.0, "y": 500.0, "role": "AXButton", "label": "Hledat"}
    ex = _ex(desk)
    ex.screenshot_blocks()
    out = ex.run_custom("click_element", {"text": "Hledat"}, screenshot_after=False)
    assert not out.is_error and desk.clicks == [(600, 500)]
    krok = [e for e in ex.log if e.get("action") == "krok"][-1]["krok"]
    assert krok["target"]["role"] == "AXButton" and krok["target"]["name"] == "Hledat"


# ------------------------------------------------------------------ Executor: přerušeno
def test_stop_mezi_pohybem_a_vstupem_je_preruseno():
    desk = Desk()
    holder = {}

    def visual(kind, x, y, **kw):
        if kind == "click":
            holder["ex"].stop_event.set()
    ex = holder["ex"] = _ex(desk, visual)
    ex.screenshot_blocks()
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert desk.clicks == [] and out.is_error and "přerušeno" in _txt(out)
    assert [e for e in ex.log if e.get("action") == "krok"][-1]["vysledek"] == K.PRERUSENO


def test_nova_generace_mezi_pohybem_a_vstupem_je_preruseno():
    desk = Desk()
    ex = _ex(desk, lambda kind, x, y, **kw: K.nova_generace() if kind == "click" else None)
    ex.screenshot_blocks()
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert desk.clicks == [] and "přerušeno" in _txt(out)


# ------------------------------------------------------------------ Executor: odezva a kontrola
def test_identicky_snimek_po_kliku_je_nejasne():
    desk = Desk()
    ex = _ex(desk)
    ex.screenshot_blocks()
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)})
    assert len(desk.clicks) == 1 and not out.is_error
    assert "Výsledek: nejasný" in _txt(out) and out.images
    assert [e for e in ex.log if e.get("action") == "krok"][-1]["vysledek"] == K.NEJASNE


def test_zmeneny_snimek_po_kliku_je_splneno():
    desk = Desk()
    desk.on_click = lambda: setattr(desk, "png", b"\x89PNG-po-kliku")
    ex = _ex(desk)
    ex.screenshot_blocks()
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)})
    assert "Výsledek: splněno" in _txt(out)


def test_type_overi_hodnotu_pole():
    desk = Desk()
    ex = _ex(desk)
    ex.screenshot_blocks()
    out = ex.execute({"action": "type", "text": "návrh"}, screenshot_after=False)
    assert desk.typed == ["návrh"] and "splněno" in _txt(out) and "text je v poli" in _txt(out)
    zaznam = [e for e in ex.log if e.get("action") == "krok"][-1]
    assert "návrh" not in str(zaznam)              # obsah pole do diagnostického logu nepatří
    desk.type_text = lambda text, stop=None: desk.typed.append(text)   # text se do pole nedostal
    ex.screenshot_blocks()
    out = ex.execute({"action": "type", "text": "jiný"}, screenshot_after=False)
    assert "nejasný" in _txt(out) and "neobjevil" in _txt(out)


def test_davka_beze_zmeny_obrazovky_je_nejasna():
    desk = Desk()
    desk.focus = None
    ex = _ex(desk)
    ex.screenshot_blocks()
    uses = [{"type": "tool_use", "id": "a", "name": "left_click", "toolset_name": "computer",
             "input": {"coordinate": _xy(ex, 600, 500)}},
            {"type": "tool_use", "id": "b", "name": "key", "toolset_name": "computer", "input": {"text": "Return"}}]
    res = ex.process_tool_uses(uses)
    assert len(desk.clicks) == 1 and desk.keys == ["Return"]
    last = " ".join(b.get("text", "") for b in res[-1]["content"] if isinstance(b, dict))
    assert "Výsledek: nejasný" in last


def test_klik_otevrel_okno_dalsi_vstup_davky_se_nevyda():
    desk = Desk()

    def nove_okno():
        desk.wins.insert(0, {"id": 12, "pid": 7, "bounds": (400, 200, 600, 400), "layer": 0, "alpha": 1.0})
        desk.png = b"\x89PNG-okno"
    desk.on_click = nove_okno
    ex = _ex(desk)
    ex.screenshot_blocks()
    uses = [{"type": "tool_use", "id": "a", "name": "left_click", "toolset_name": "computer",
             "input": {"coordinate": _xy(ex, 600, 500)}},
            {"type": "tool_use", "id": "b", "name": "type", "toolset_name": "computer", "input": {"text": "ahoj"}},
            {"type": "tool_use", "id": "c", "name": "key", "toolset_name": "computer", "input": {"text": "Return"}}]
    res = ex.process_tool_uses(uses)
    assert len(desk.clicks) == 1 and desk.typed == [] and desk.keys == []
    assert res[1].get("is_error") and any(isinstance(b, dict) and b.get("type") == "image" for b in res[1]["content"])
    assert res[2]["content"] == CA.NOT_EXECUTED


def test_bez_predchoziho_snimku_se_nic_neblokuje():
    desk = Desk()
    ex = _ex(desk)
    desk.front = MAIL
    out = ex.execute({"action": "left_click", "coordinate": _xy(ex, 600, 500)}, screenshot_after=False)
    assert not out.is_error and len(desk.clicks) == 1


if __name__ == "__main__":
    import inspect
    chyb = 0
    for n, f in sorted(globals().items()):
        if n.startswith("test_") and inspect.isfunction(f):
            setup_function(f)
            try:
                f()
                print("ok  ", n)
            except Exception as e:
                chyb += 1
                print("FAIL", n, repr(e))
    print("\n%d chyb" % chyb)
    sys.exit(1 if chyb else 0)
