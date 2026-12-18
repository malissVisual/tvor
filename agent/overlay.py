#!/usr/bin/env python3
"""
overlay.py - macOS renderer + launcher panel for the Web Spider creature (PyObjC/AppKit).

All animation lives in spider_core.SpiderSim (pure Python); this file only
  * reads JSON lines from stdin (thread -> queue),
  * runs a 60 fps NSTimer on the main thread: queue -> sim.handle, sim.update(dt),
    acks -> stdout (one JSON per line, flushed),
  * draws spider_core.paint_ops(geometry) into a transparent, click-through,
    borderless window that moves with the creature,
  * shows the launcher panel: the creature's den ("Doupě", an HTML conversation from den_ui.py in a
    WKWebView - class DenPanel) or, when WebKit is not usable / SPIDER_DEN=0, the plain native
    panel "Web Spider" (class Panel).  Both speak the same protocol.

stdout messages:  {"ready":true,"screen":[w,h],...}   {"ack":id,"event":...}
                  {"task":"..."}   {"key":"..."}   {"reply":id,"text":"..."}   {"stop":true}   {"quit":true}
Panel commands (stdin): need_key, status, answer, busy, panel, ask, ask_close, note, user, computer,
confirm, permissions, settings.  Creature commands: see spider_core.

    python overlay.py            # driven by agent.py over stdin
    python overlay.py --demo     # scripted demo, no stdin
    python overlay.py --no-panel # creature only
"""
import json
import math
import os
import queue
import re
import subprocess
import signal
import sys
import threading
import time
import traceback
import urllib.parse

import objc
import AppKit as AK
from AppKit import (
    NSAffineTransform, NSApplication, NSApplicationActivationPolicyAccessory, NSBackingStoreBuffered,
    NSBezierPath, NSButton, NSColor, NSCompositingOperationClear, NSFont, NSFontAttributeName,
    NSColorSpace, NSForegroundColorAttributeName, NSGradient, NSGraphicsContext, NSMakeRect, NSMenu, NSMenuItem,
    NSMutableParagraphStyle, NSPanel,
    NSParagraphStyleAttributeName, NSRectFillUsingOperation, NSScreen, NSScrollView, NSSecureTextField,
    NSStatusWindowLevel, NSFloatingWindowLevel, NSString, NSTextField, NSTextView, NSView, NSWindow,
    NSWindowCollectionBehaviorCanJoinAllSpaces, NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSWindowCollectionBehaviorStationary, NSWindowStyleMaskBorderless, NSWindowStyleMaskClosable,
    NSWindowStyleMaskTitled,
)
from Foundation import NSObject, NSRunLoop, NSRunLoopCommonModes, NSTimer, NSURL

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spider_core as sc  # noqa: E402
import skins  # noqa: E402
import locker  # noqa: E402

FPS = 60.0
PANEL_W, PANEL_H = 400.0, 300.0
PANEL_CMDS = ("need_key", "status", "answer", "busy", "panel",
              "confirm", "confirm_close", "computer", "permissions", "settings", "ask", "ask_close", "biz",
              "note", "user", "queue", "social", "ucty", "setup", "uhni", "prace")
# the den (DenPanel): commands the HTML page renders itself ("status" reaches it through set_status)
DEN_CMDS = ("answer", "busy", "need_key", "ask", "ask_close", "computer", "note", "user", "biz", "queue", "social",
            "setup", "prace")
DEN_W, DEN_H = 440.0, 620.0
DEN_MIN_W, DEN_MIN_H = 340.0, 420.0
DEN_BG = (0.027, 0.035, 0.043, 1.0)             # the page's own background (#07090b): no white flash
try:                                            # s the page has to say {"ready":true}, else the native panel
    DEN_READY_TIMEOUT = min(60.0, max(1.0, float(os.getenv("SPIDER_DEN_TIMEOUT") or 6.0)))
except ValueError:
    DEN_READY_TIMEOUT = 6.0
STYLE_RESIZABLE = getattr(AK, "NSWindowStyleMaskResizable", 1 << 3)
TITLE_VISIBLE = getattr(AK, "NSWindowTitleVisible", 0)
TITLE_HIDDEN = getattr(AK, "NSWindowTitleHidden", 1)
WINDOW_BUTTON_MINIATURIZE = getattr(AK, "NSWindowMiniaturizeButton", 1)
WINDOW_BUTTON_ZOOM = getattr(AK, "NSWindowZoomButton", 2)
# secondary windows stay BELOW the creature (NSStatusWindowLevel + 2): desktop.py treats own windows at
# layer >= 25 as the click-through creature, everything lower as "own UI" the creature may never touch
DIALOG_LEVEL = getattr(AK, "NSModalPanelWindowLevel", 8)
STYLE_UTILITY = getattr(AK, "NSWindowStyleMaskUtilityWindow", 1 << 4)
STYLE_NONACTIVATING = getattr(AK, "NSWindowStyleMaskNonactivatingPanel", 1 << 7)
STYLE_FULL_CONTENT = getattr(AK, "NSWindowStyleMaskFullSizeContentView", 1 << 15)
OCCLUSION_VISIBLE = getattr(AK, "NSWindowOcclusionStateVisible", 1 << 1)
BTN_SWITCH = getattr(AK, "NSButtonTypeSwitch", 3)
STATE_ON = getattr(AK, "NSControlStateValueOn", 1)
STATE_OFF = getattr(AK, "NSControlStateValueOff", 0)
KEY_DOWN_MASK = getattr(AK, "NSEventMaskKeyDown", 1 << 10)
ESC_KEYCODE = 53
SETTINGS_W, SETTINGS_H = 500.0, 392.0
BUBBLE_W, BUBBLE_H = 340.0, 150.0             # talk bubble next to the creature
SHIFT_NA_PAVOUKA = os.getenv("TVOR_SHIFT_NA_PAVOUKA", "1") != "0"   # myš na pavouka jen se Shiftem (Pavel)
HIT_SHIFT_X = 2.2                             # se Shiftem tolikrát větší klikací místo
HIT_R = 24.0                                  # half size (pt, before scale) of the clickable spot on the creature
CONFIRM_W, CONFIRM_H = 440.0, 178.0
PERM_W, PERM_H = 480.0, 330.0
SETTINGS_PATH = os.getenv("SPIDER_SETTINGS") or None      # agent.py passes its settings.json path
CMD_KEY = getattr(AK, "NSEventModifierFlagCommand", 1 << 20)
SHIFT_KEY = getattr(AK, "NSEventModifierFlagShift", 1 << 17)
OPT_KEY = getattr(AK, "NSEventModifierFlagOption", 1 << 19)
CTRL_KEY = getattr(AK, "NSEventModifierFlagControl", 1 << 18)
KEY_DOWN = getattr(AK, "NSEventTypeKeyDown", 10)
_ERRORS = {}


def report(where):
    """Print a traceback to stderr, but at most 3x per place (the 60 fps loop must not flood the Terminal)."""
    n = _ERRORS.get(where, 0) + 1
    _ERRORS[where] = n
    if n <= 3:
        sys.stderr.write("[overlay] chyba v %s:\n" % where)
        traceback.print_exc(file=sys.stderr)
        sys.stderr.flush()
ROUND_CAP = 1            # NSLineCapStyleRound / NSRoundLineCapStyle
ROUND_JOIN = 1
STR_DRAW_LINE_FRAG = 1 << 0   # NSStringDrawingUsesLineFragmentOrigin
BEZEL_ROUNDED = getattr(AK, "NSBezelStyleRounded", getattr(AK, "NSRoundedBezelStyle", 1))
BEZEL_BORDER = getattr(AK, "NSBezelBorder", 2)
VIEW_W_SIZABLE = getattr(AK, "NSViewWidthSizable", 2)
VIEW_H_SIZABLE = getattr(AK, "NSViewHeightSizable", 16)
TRUNC_TAIL = getattr(AK, "NSLineBreakByTruncatingTail", 4)
WORD_WRAP = getattr(AK, "NSLineBreakByWordWrapping", 0)

_COLORS = {}
_FAST_PTS = True
_GRADS = {}
GRAD_EXTEND = 1 | 2      # NSGradientDrawsBeforeStartingLocation | NSGradientDrawsAfterEndingLocation


def rgba(c, mul=1.0):
    """Cached NSColor for an (r,g,b,a) tuple (alpha quantised so the cache stays small)."""
    key = (c[0], c[1], c[2], round(max(0.0, min(1.0, c[3] * mul)), 2))
    col = _COLORS.get(key)
    if col is None:
        col = NSColor.colorWithSRGBRed_green_blue_alpha_(key[0], key[1], key[2], key[3])
        _COLORS[key] = col
    return col


def gradient(stops):
    """Cached NSGradient for ((offset, (r,g,b,a)), ...) - stops are static tuples in spider_core
    (only the pulsing glow varies, quantised to 0.01 alpha)."""
    g = _GRADS.get(stops)
    if g is None:
        cols = [NSColor.colorWithSRGBRed_green_blue_alpha_(*c) for _, c in stops]
        locs = [float(o) for o, _ in stops]
        try:
            g = NSGradient.alloc().initWithColors_atLocations_colorSpace_(cols, locs, NSColorSpace.sRGBColorSpace())
        except Exception:
            g = None
        if g is None:            # fallback: evenly spaced stops
            g = NSGradient.alloc().initWithColors_(cols)
        if len(_GRADS) > 400:
            _GRADS.clear()
        _GRADS[stops] = g
    return g


# ======================================================== creature view ====
class CreatureView(NSView):
    def initWithFrame_(self, frame):
        self = objc.super(CreatureView, self).initWithFrame_(frame)
        if self is None:
            return None
        self._ops = None
        self._bubble = None
        self._org = (0.0, 0.0)          # window top-left in screen coords (top-left origin)
        self._bounds_scr = None         # rect the bubble must stay in (screen coords)
        self._clip_depth = 0
        return self

    def isFlipped(self):                # draw in top-left coordinates like spider_core
        return True

    def isOpaque(self):
        return False

    def drawRect_(self, rect):
        # full-screen, never-moving layer: AppKit hands us only the dirty rect (old + new creature box)
        NSColor.clearColor().set()
        NSRectFillUsingOperation(rect, NSCompositingOperationClear)
        ops = self._ops
        if not ops:
            return
        ctx = NSGraphicsContext.currentContext()
        ctx.saveGraphicsState()
        try:
            t = NSAffineTransform.transform()
            t.translateXBy_yBy_(-self._org[0], -self._org[1])
            t.concat()
            self.drawOps(ops)
            if self._bubble:
                try:
                    self.drawBubble(self._bubble)
                except Exception:
                    report("drawBubble")
        except Exception:
            report("drawRect")
        finally:
            ctx.restoreGraphicsState()

    @objc.python_method
    def pathFrom(self, pts, close, p=None):
        global _FAST_PTS
        if p is None:
            p = NSBezierPath.bezierPath()
        else:
            p.moveToPoint_(pts[0])        # start a new subpath (no connecting segment)
        if _FAST_PTS:
            try:   # one bridge call: NSPoint C-array from a list of tuples
                p.appendBezierPathWithPoints_count_(pts, len(pts))
            except Exception:      # nothing was appended; fall back to per-point calls
                _FAST_PTS = False
        if not _FAST_PTS:
            p.moveToPoint_(pts[0])
            for q in pts[1:]:
                p.lineToPoint_(q)
        if close:
            p.closePath()
        return p

    @objc.python_method
    def drawOps(self, ops):
        self._clip_depth = 0
        try:
            self._drawOps(ops)
        finally:                       # never leave the graphics state unbalanced (even after an error)
            while self._clip_depth > 0:
                self._clip_depth -= 1
                NSGraphicsContext.currentContext().restoreGraphicsState()

    @objc.python_method
    def _drawOps(self, ops):
        for op in ops:
            k = op[0]
            if k == "poly":
                p = self.pathFrom(op[1], True)
                rgba(op[2]).set()
                p.fill()
            elif k == "polys":
                if not op[1]:
                    continue
                p = NSBezierPath.bezierPath()
                for pts in op[1]:
                    self.pathFrom(pts, True, p)
                rgba(op[2]).set()
                p.fill()
            elif k == "ellipse":
                _, x, y, rx, ry, a, c = op
                if rx <= 0.01 or ry <= 0.01:
                    continue
                p = NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(-rx, -ry, 2 * rx, 2 * ry))
                tr = NSAffineTransform.transform()
                tr.translateXBy_yBy_(x, y)
                tr.rotateByRadians_(a)
                p.transformUsingAffineTransform_(tr)
                rgba(c).set()
                p.fill()
            elif k == "circle":
                _, x, y, r, c = op
                if r <= 0:
                    continue
                rgba(c).set()
                NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(x - r, y - r, 2 * r, 2 * r)).fill()
            elif k == "line":
                _, pts, w, c = op
                p = self.pathFrom(pts, False)
                p.setLineWidth_(w)
                p.setLineCapStyle_(ROUND_CAP)
                p.setLineJoinStyle_(ROUND_JOIN)
                rgba(c).set()
                p.stroke()
            elif k == "text":
                _, x, y, size, txt, c = op
                attrs = {NSFontAttributeName: NSFont.systemFontOfSize_weight_(size, 0.3),
                         NSForegroundColorAttributeName: rgba(c)}
                st = NSString.stringWithString_(txt)
                sz = st.sizeWithAttributes_(attrs)
                st.drawAtPoint_withAttributes_((x - sz.width / 2, y - sz.height / 2), attrs)
            elif k == "ring":
                _, x, y, r, w, c = op
                if r <= 0:
                    continue
                p = NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(x - r, y - r, 2 * r, 2 * r))
                p.setLineWidth_(w)
                rgba(c).set()
                p.stroke()
            elif k == "radial":
                _, pts, (x0, y0, r0), (x1, y1, r1), stops = op
                grad = gradient(stops)
                ctx = NSGraphicsContext.currentContext()
                ctx.saveGraphicsState()
                try:
                    self.pathFrom(pts, True).addClip()
                    grad.drawFromCenter_radius_toCenter_radius_options_((x0, y0), r0, (x1, y1), r1, GRAD_EXTEND)
                finally:
                    ctx.restoreGraphicsState()
            elif k == "radial_ellipse":
                _, x, y, rx, ry, a, stops = op
                if rx <= 0.01 or ry <= 0.01:
                    continue
                grad = gradient(stops)
                ctx = NSGraphicsContext.currentContext()
                ctx.saveGraphicsState()
                try:
                    tr = NSAffineTransform.transform()
                    tr.translateXBy_yBy_(x, y)
                    tr.rotateByRadians_(a)
                    tr.scaleXBy_yBy_(rx, ry)
                    tr.concat()
                    grad.drawFromCenter_radius_toCenter_radius_options_((0.0, 0.0), 0.0, (0.0, 0.0), 1.0, 0)
                finally:
                    ctx.restoreGraphicsState()
            elif k == "clip":
                NSGraphicsContext.currentContext().saveGraphicsState()
                self._clip_depth += 1
                self.pathFrom(op[1], True).addClip()
            elif k == "unclip":
                if self._clip_depth > 0:
                    self._clip_depth -= 1
                    NSGraphicsContext.currentContext().restoreGraphicsState()

    @objc.python_method
    def drawBubble(self, bub):
        a = bub["alpha"]
        if a <= 0.01:
            return
        para = NSMutableParagraphStyle.alloc().init()
        para.setLineBreakMode_(WORD_WRAP)
        attrs = {
            NSFontAttributeName: NSFont.boldSystemFontOfSize_(bub["font"]),
            NSForegroundColorAttributeName: rgba(sc.PALETTE["bubble_text"], a),
            NSParagraphStyleAttributeName: para,
        }
        text = NSString.stringWithString_(bub["text"])
        inner = bub["max_w"] - 2 * bub["pad"]
        try:
            br = text.boundingRectWithSize_options_attributes_context_((inner, 4000.0), STR_DRAW_LINE_FRAG,
                                                                       attrs, None)
        except Exception:
            br = text.boundingRectWithSize_options_attributes_((inner, 4000.0), STR_DRAW_LINE_FRAG, attrs)
        tw, th = math.ceil(br.size.width) + 2, math.ceil(br.size.height) + 2
        x, y, w, h = sc.bubble_box(bub, tw, th, self._bounds_scr)
        r = 12.0 * bub["font"] / sc.BUBBLE_FONT
        box = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(x, y, w, h), r, r)
        rgba(sc.PALETTE["bubble_bg"], a).set()
        box.fill()
        # tail toward the creature
        tx = min(max(bub["x"], x + 16), x + w - 16)
        ty, d = (y + h, 9.0) if not bub["below"] else (y, -9.0)
        tail = NSBezierPath.bezierPath()
        tail.moveToPoint_((tx - 8, ty))
        tail.lineToPoint_((tx, ty + d))
        tail.lineToPoint_((tx + 8, ty))
        tail.closePath()
        tail.fill()
        rgba(sc.PALETTE["bubble_border"], a).set()
        box.setLineWidth_(1.5)
        box.stroke()
        text.drawInRect_withAttributes_(NSMakeRect(x + bub["pad"], y + bub["pad"] * 0.8, tw, th + 4), attrs)


# ================================================================ glue ====
class Ticker(NSObject):
    def initWithOwner_(self, owner):
        self = objc.super(Ticker, self).init()
        if self is None:
            return None
        self.owner = owner
        return self

    def tick_(self, timer):
        try:
            self.owner.tick()
        except Exception:          # an exception must never escape into the AppKit run loop
            report("tick")


class PanelController(NSObject):
    def initWithOwner_(self, owner):
        self = objc.super(PanelController, self).init()
        if self is None:
            return None
        self.owner = owner
        return self

    def submit_(self, sender):
        try:
            self.owner.panel_submit()
        except Exception:
            report("submit")

    def quitApp_(self, sender):         # menu "Ukončit" / Cmd+Q: quit through the protocol, not terminate:
        try:
            self.owner.panel_closed()
        except Exception:
            report("quit")

    def windowShouldClose_(self, sender):         # velké okno Tvora: zavřít = schovat (Tvor běží dál v liště)
        try:
            app = getattr(self.owner, "owner", None)
            if app is not None and getattr(app, "_velke", False):
                app.okno_zavri()
                return False
        except Exception:
            report("windowShouldClose")
        return True

    def windowWillClose_(self, notification):     # delegate of the MAIN panel only (closing it = quit)
        try:
            self.owner.panel_closed()
        except Exception:
            report("windowWillClose")

    # --- Stop / Nastavení / dialogs (target-action; every method here is a real selector) ---------
    def stopTask_(self, sender):
        try:
            self.owner.panel_stop()
        except Exception:
            report("stop")

    def openSettings_(self, sender):
        try:
            self.owner.open_settings()
        except Exception:
            report("openSettings")

    def openLocker_(self, sender):
        try:
            self.owner.open_locker()
        except Exception:
            report("openLocker")

    def saveSettings_(self, sender):
        try:
            self.owner.save_settings()
        except Exception:
            report("saveSettings")

    def cancelSettings_(self, sender):
        try:
            self.owner.close_settings()
        except Exception:
            report("cancelSettings")

    def settingsChanged_(self, sender):
        try:
            self.owner.settings_changed()
        except Exception:
            report("settingsChanged")

    def confirmYes_(self, sender):
        try:
            self.owner.answer_confirm(True)
        except Exception:
            report("confirmYes")

    def confirmNo_(self, sender):
        try:
            self.owner.answer_confirm(False)
        except Exception:
            report("confirmNo")

    def bubbleSend_(self, sender):          # the bubble next to the creature: Odeslat / Enter
        try:
            self.owner.bubble_send()
        except Exception:
            report("bubbleSend")

    def bubbleOpt_(self, sender):           # a quick answer in the bubble
        try:
            self.owner.bubble_option(int(sender.tag()))
        except Exception:
            report("bubbleOpt")

    def bubbleSkip_(self, sender):          # "Najdi sám" / Zavřít
        try:
            self.owner.bubble_skip()
        except Exception:
            report("bubbleSkip")

    def permOpen_(self, sender):
        try:
            self.owner.perm_open()
        except Exception:
            report("permOpen")

    def permCheck_(self, sender):
        try:
            self.owner.perm_check()
        except Exception:
            report("permCheck")

    def permLater_(self, sender):
        try:
            self.owner.close_permissions()
        except Exception:
            report("permLater")


_EDIT_KEYS = {"x": "cut:", "c": "copy:", "v": "paste:", "a": "selectAll:", "z": "undo:"}


class HitView(NSView):
    """Invisible clickable spot that rides on the creature's body: one click = "I want to tell you something"
    (opens the talk bubble).  Everything else on the creature's layer stays click-through."""

    def acceptsFirstMouse_(self, event):
        return True

    def mouseDown_(self, event):
        # klik = otevřít bublinu; tažení = přenést pavouka jinam (pustí se, kde chceš)
        self._down = AK.NSEvent.mouseLocation()
        self._drag = False

    def mouseDragged_(self, event):
        try:
            p = AK.NSEvent.mouseLocation()
            d = getattr(self, "_down", None)
            if not self._drag and d is not None and math.hypot(p.x - d.x, p.y - d.y) > 5.0:
                self._drag = True
                cb = getattr(self, "_on_carry", None)
                if cb is not None:
                    cb(True)
        except Exception:
            report("hitDrag")

    def mouseUp_(self, event):
        try:
            if getattr(self, "_drag", False):
                self._drag = False
                p = AK.NSEvent.mouseLocation()
                cb = getattr(self, "_on_drop", None)
                if cb is not None:
                    cb(float(p.x), float(p.y))
                return
            cb = getattr(self, "_on_click", None)
            if cb is not None:
                cb()
        except Exception:
            report("hitClick")

    def drawRect_(self, rect):
        try:    # a fully transparent window lets clicks fall through; an (invisible) 2 % fill catches them
            NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.02).set()
            NSBezierPath.bezierPathWithOvalInRect_(self.bounds()).fill()
        except Exception:
            report("hitDraw")


class SpiderPanel(NSPanel):
    """The launcher panel.  Esc must not close it (closing the panel = quitting the spider) and
    Cmd+X/C/V/A/Z must work in its text fields although an Accessory app has no visible Edit menu.
    Esc while a task runs = Stop (like the Stop button)."""

    def canBecomeKeyWindow(self):
        return True

    def cancelOperation_(self, sender):
        try:
            owner = getattr(self, "_spider_owner", None)
            if owner is not None and owner.busy:
                owner.panel_stop()
        except Exception:
            report("cancelOperation")

    def performKeyEquivalent_(self, event):
        try:
            if event.type() == KEY_DOWN:
                flags = event.modifierFlags() & (CMD_KEY | SHIFT_KEY | OPT_KEY | CTRL_KEY)
                ch = str(event.charactersIgnoringModifiers() or "").lower()
                action = None
                if flags == CMD_KEY:
                    action = _EDIT_KEYS.get(ch)
                elif flags == CMD_KEY | SHIFT_KEY and ch == "z":
                    action = "redo:"
                if action and NSApplication.sharedApplication().sendAction_to_from_(action, None, self):
                    return True
        except Exception:
            report("performKeyEquivalent")
        return objc.super(SpiderPanel, self).performKeyEquivalent_(event)


class SheetPanel(SpiderPanel):
    """Secondary windows (Nastavení, oprávnění, „Smí tvor…?“): the same Edit keys as the launcher, but
    Esc = cancel (close the window / answer „Ne“) instead of Stop."""

    def cancelOperation_(self, sender):
        try:
            cb = getattr(self, "_cancel_cb", None)
            if cb is not None:
                cb()
            else:
                self.orderOut_(None)
        except Exception:
            report("sheetCancel")


def build_main_menu(target):
    """Hidden main menu (an Accessory app shows no menu bar, but key equivalents still go through it):
    Edit shortcuts for the text fields, Cmd+W / Cmd+Q quit the spider cleanly."""
    def item(menu, title, action, key, tgt=None, mods=None):
        it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, key)
        if mods is not None:
            it.setKeyEquivalentModifierMask_(mods)
        if tgt is not None:
            it.setTarget_(tgt)
        menu.addItem_(it)
        return it

    main = NSMenu.alloc().initWithTitle_("")
    app_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Web Spider", None, "")
    app_menu = NSMenu.alloc().initWithTitle_("Web Spider")
    item(app_menu, "Nastavení…", "openSettings:", ",", target)       # the den has no native button for it
    item(app_menu, "Šatna (skiny)…", "openLocker:", "k", target)
    app_menu.addItem_(NSMenuItem.separatorItem())
    item(app_menu, "Ukončit pavouka", "quitApp:", "q", target)
    app_item.setSubmenu_(app_menu)
    main.addItem_(app_item)

    edit_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Úpravy", None, "")
    edit = NSMenu.alloc().initWithTitle_("Úpravy")
    item(edit, "Zpět", "undo:", "z")
    item(edit, "Znovu", "redo:", "z", mods=CMD_KEY | SHIFT_KEY)
    edit.addItem_(NSMenuItem.separatorItem())
    item(edit, "Vyjmout", "cut:", "x")
    item(edit, "Kopírovat", "copy:", "c")
    item(edit, "Vložit", "paste:", "v")
    item(edit, "Vybrat vše", "selectAll:", "a")
    edit.addItem_(NSMenuItem.separatorItem())
    item(edit, "Zavřít", "performClose:", "w")
    edit_item.setSubmenu_(edit)
    main.addItem_(edit_item)
    return main


_MD_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)")


def plain_answer(text):
    """Markdown answer -> readable plain text for the panel (links stay clickable via link detection)."""
    out = []
    for ln in str(text or "").replace("\r\n", "\n").split("\n"):
        s = ln.rstrip()
        m = re.match(r"^\s{0,3}#{1,6}\s+(.*)$", s)
        if m:
            s = m.group(1)
        s = re.sub(r"^(\s*)[*+-]\s+", lambda mm: mm.group(1) + "• ", s)
        if re.match(r"^\s*([-*_]\s*){3,}$", s):
            s = "—" * 12
        s = _MD_LINK.sub(lambda mm: "%s (%s)" % (mm.group(1), mm.group(2)), s)
        s = s.replace("**", "").replace("__", "").replace("`", "")
        out.append(s)
    return "\n".join(out).strip()


_URL_OK = re.compile(r"^https?://[^\s<>\"\x00-\x1f]+$", re.I)


def safe_url(url):
    """An http(s) URL as plain ASCII that NSURL accepts (IDN host -> punycode, the rest percent-encoded,
    no user:password@ part) - or None.  Nothing else is ever opened for the page."""
    url = str(url or "").strip()
    if len(url) > 2000 or not _URL_OK.match(url):
        return None
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname or ""
        if not host:
            return None
        try:
            host.encode("ascii")
        except UnicodeError:
            host = host.encode("idna").decode("ascii")
        if ":" in host:
            host = "[%s]" % host
        if parts.port:
            host += ":%d" % parts.port
        keep = "%/:@!$&'()*+,;=~-._"
        return urllib.parse.urlunsplit((parts.scheme.lower(), host, urllib.parse.quote(parts.path, safe=keep),
                                        urllib.parse.quote(parts.query, safe=keep + "?"),
                                        urllib.parse.quote(parts.fragment, safe=keep + "?")))
    except Exception:
        return None


def url_host(url):
    """'https://www.example.cz/x' -> 'example.cz' ('' when it is not an http(s) URL)."""
    try:
        parts = urllib.parse.urlsplit(str(url or "").strip())
        host = (parts.hostname or "") if parts.scheme.lower() in ("http", "https") else ""
    except Exception:
        return ""
    return host[4:] if host.startswith("www.") else host


def plain(o, depth=0):
    """A script-message body (PyObjC proxies of NSDictionary / NSArray / NSString / NSNumber / NSNull) as
    plain Python data.  JavaScript numbers arrive as doubles, so 7.0 becomes 7 again."""
    if o is None or depth > 6:
        return None
    if isinstance(o, bool):
        return bool(o)
    if isinstance(o, int):
        return int(o)
    if isinstance(o, float):
        f = float(o)
        return int(f) if f == f and abs(f) < 2.0 ** 53 and f == int(f) else f
    if isinstance(o, str):
        return str(o)
    if isinstance(o, (bytes, bytearray)):
        return None
    if hasattr(o, "keys"):
        return {str(k): plain(o[k], depth + 1) for k in list(o.keys())[:64]}
    try:
        items = list(o)[:256]
    except TypeError:
        return None
    return [plain(v, depth + 1) for v in items]


def _label(frame, size=12.0, bold=False):
    f = NSTextField.alloc().initWithFrame_(frame)
    f.setEditable_(False)
    f.setSelectable_(False)
    f.setBezeled_(False)
    f.setBordered_(False)
    f.setDrawsBackground_(False)
    f.setFont_(NSFont.boldSystemFontOfSize_(size) if bold else NSFont.systemFontOfSize_(size))
    try:
        f.cell().setLineBreakMode_(TRUNC_TAIL)
    except Exception:
        pass
    return f


def _wrap_label(frame, text, size=12.0, bold=False):
    """Multi-line, word-wrapped read-only label."""
    f = _label(frame, size, bold)
    try:
        f.cell().setWraps_(True)
        f.cell().setLineBreakMode_(WORD_WRAP)
    except Exception:
        pass
    f.setStringValue_(str(text or ""))
    return f


class SpiderButton(NSButton):
    """Push button that reacts to the FIRST click even when the overlay process is not the active app
    (the owner works in another app while the creature runs): Stop, Ano/Ne, dialog buttons.  A plain
    NSButton in an inactive window would only activate the window on the first click."""

    def acceptsFirstMouse_(self, event):
        return True


def _button(frame, title, action, target, key=None):
    b = SpiderButton.alloc().initWithFrame_(frame)
    b.setTitle_(title)
    b.setBezelStyle_(BEZEL_ROUNDED)
    if key is not None:
        b.setKeyEquivalent_(key)
    b.setTarget_(target)
    b.setAction_(action)
    return b


def _dialog(title, w, h, nonactivating=False):
    """Secondary window (always below the creature's window level).  nonactivating=True: shown without
    activating the overlay process, so the app the creature controls keeps keyboard focus."""
    scr = NSScreen.screens()[0].visibleFrame()
    x = scr.origin.x + (scr.size.width - w) / 2.0
    y = max(scr.origin.y, scr.origin.y + scr.size.height - h - 60.0)    # tlačítka dole vždy na obrazovce
    style = NSWindowStyleMaskTitled | (STYLE_UTILITY | STYLE_NONACTIVATING if nonactivating
                                       else NSWindowStyleMaskClosable)
    p = SheetPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(x, y, w, h), style, NSBackingStoreBuffered, False)
    p.setTitle_(title)
    p.setFloatingPanel_(True)
    p.setHidesOnDeactivate_(False)
    p.setBecomesKeyOnlyIfNeeded_(bool(nonactivating))
    p.setReleasedWhenClosed_(False)
    p.setLevel_(DIALOG_LEVEL)
    p.setCollectionBehavior_(NSWindowCollectionBehaviorCanJoinAllSpaces
                             | NSWindowCollectionBehaviorFullScreenAuxiliary)
    try:
        p.setAppearance_(AK.NSAppearance.appearanceNamed_(AK.NSAppearanceNameDarkAqua))
    except Exception:
        pass
    return p


def _rules_height(lines, width, size=11.0):
    per_line = max(20, int(width / (size * 0.56)))
    return sum(max(1, math.ceil(len(s) / per_line)) for s in lines) * (size + 4.0) + 4.0


class Panel:
    """Native launcher panel ("terárium")."""

    def __init__(self, owner):
        self.owner = owner
        self.mode = "task"
        self.busy = False
        self.computer = False
        self._key_check = False              # busy only because the API key is being verified
        self._last_submit = 0.0
        self.asking = None                   # id of the question the creature is waiting to have answered
        self._last_stop = 0.0
        self.confirm_win = self.confirm_id = None
        self.bubble_win = self.bubble_field = None      # talk bubble next to the creature (question / owner's note)
        self.bubble_ask = None                          # id of the question shown in the bubble (None = owner's note)
        self.bubble_opts = []                           # quick answers shown in the bubble (ask options)
        self.settings_win = self.settings = None
        self.perm_win = None
        self._retired = []                   # closed dialogs stay referenced for a while (see _retire)
        self._esc_monitor = None
        self.ctrl = PanelController.alloc().initWithOwner_(self)
        scr = NSScreen.screens()[0].visibleFrame()
        # bottom-left: the browser takes ~70 % of the screen on the right, the panel must not cover pages
        x = scr.origin.x + 20
        y = scr.origin.y + 40
        style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
        p = SpiderPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(x, y, PANEL_W, PANEL_H), style, NSBackingStoreBuffered, False)
        p.setTitle_("Web Spider")
        p.setFloatingPanel_(True)
        p.setHidesOnDeactivate_(False)
        p.setBecomesKeyOnlyIfNeeded_(False)
        p.setReleasedWhenClosed_(False)
        p.setLevel_(NSFloatingWindowLevel)
        p.setCollectionBehavior_(NSWindowCollectionBehaviorCanJoinAllSpaces
                                 | NSWindowCollectionBehaviorFullScreenAuxiliary)
        p.setDelegate_(self.ctrl)
        try:
            p.setAppearance_(AK.NSAppearance.appearanceNamed_(AK.NSAppearanceNameDarkAqua))
        except Exception:
            pass
        p._spider_owner = self               # Esc in the panel while busy = Stop
        cv = p.contentView()
        m = 14.0
        self.status = _label(NSMakeRect(m, PANEL_H - 30, PANEL_W - 2 * m - 100, 18), 12.0, bold=True)
        self.status.setStringValue_("Dej mi úkol a já ho vylezu po webu.")
        cv.addSubview_(self.status)
        self.settings_button = _button(NSMakeRect(PANEL_W - m - 96, PANEL_H - 36, 98, 28), "Nastavení",
                                       "openSettings:", self.ctrl, key=",")
        try:
            self.settings_button.setKeyEquivalentModifierMask_(CMD_KEY)      # Cmd+, like any Mac app
            self.settings_button.setFont_(NSFont.systemFontOfSize_(12.0))
        except Exception:
            pass
        cv.addSubview_(self.settings_button)

        sv = NSScrollView.alloc().initWithFrame_(NSMakeRect(m, 52, PANEL_W - 2 * m, PANEL_H - 52 - 38))
        sv.setHasVerticalScroller_(True)
        sv.setHasHorizontalScroller_(False)
        sv.setBorderType_(BEZEL_BORDER)
        sv.setAutoresizingMask_(VIEW_W_SIZABLE | VIEW_H_SIZABLE)
        cs = sv.contentSize()
        tv = NSTextView.alloc().initWithFrame_(NSMakeRect(0, 0, cs.width, cs.height))
        tv.setMinSize_((0.0, cs.height))
        tv.setMaxSize_((1.0e7, 1.0e7))
        tv.setVerticallyResizable_(True)
        tv.setHorizontallyResizable_(False)
        tv.setAutoresizingMask_(VIEW_W_SIZABLE)
        tv.textContainer().setContainerSize_((cs.width, 1.0e7))
        tv.textContainer().setWidthTracksTextView_(True)
        tv.setEditable_(False)
        tv.setSelectable_(True)
        tv.setRichText_(False)
        tv.setFont_(NSFont.systemFontOfSize_(13.0))
        try:     # dynamic system colours -> readable in the dark appearance
            tv.setDrawsBackground_(True)
            tv.setBackgroundColor_(NSColor.textBackgroundColor())
            tv.setTextColor_(NSColor.textColor())
            tv.setTextContainerInset_((6.0, 6.0))
        except Exception:
            pass
        sv.setDocumentView_(tv)
        cv.addSubview_(sv)
        self.result = tv

        fw = PANEL_W - 2 * m - 104
        self.task_field = NSTextField.alloc().initWithFrame_(NSMakeRect(m, 14, fw, 26))
        self.task_field.setPlaceholderString_("Co mám najít? (např. nejlevnější 4K monitor)")
        self.key_field = NSSecureTextField.alloc().initWithFrame_(NSMakeRect(m, 14, fw, 26))
        self.key_field.setPlaceholderString_("tvor_… nebo sk-ant-…  (Cmd+V vloží)")
        self.key_field.setHidden_(True)
        for f in (self.task_field, self.key_field):
            f.setTarget_(self.ctrl)          # Enter in the field submits (the button's key equivalent
            f.setAction_("submit:")          # covers it too; panel_submit() is debounced)
            try:
                f.cell().setSendsActionOnEndEditing_(False)   # focus loss must not submit
                f.cell().setScrollable_(True)
                f.cell().setWraps_(False)
            except Exception:
                pass
            cv.addSubview_(f)

        self.button = NSButton.alloc().initWithFrame_(NSMakeRect(PANEL_W - m - 98, 10, 100, 34))
        self.button.setTitle_("Vypustit")
        self.button.setBezelStyle_(BEZEL_ROUNDED)
        self.button.setKeyEquivalent_("\r")         # Enter submits (default button)
        self.button.setTarget_(self.ctrl)
        self.button.setAction_("submit:")
        cv.addSubview_(self.button)
        # Stop: in place of "Vypustit" while a task runs (ends the TASK, not the spider)
        self.stop_button = _button(NSMakeRect(PANEL_W - m - 98, 10, 100, 34), "Stop", "stopTask:", self.ctrl)
        self.stop_button.setHidden_(True)
        cv.addSubview_(self.stop_button)
        self.win = p
        self.install_esc_monitor()
        self.setup()                         # DenPanel puts the den (web view) in place of the controls
        p.setInitialFirstResponder_(self.focus_view())
        p.makeKeyAndOrderFront_(None)
        p.makeFirstResponder_(self.focus_view())
        self.activate()

    def setup(self):
        """Hook: the window and the native controls exist, the window is not on screen yet."""

    def poll(self, now):
        """Called every frame by the overlay (the native panel needs nothing)."""

    def focus_view(self):
        """The view that should have the keyboard."""
        return self.key_field if self.mode == "key" else self.task_field

    def set_status(self, text):
        self.status.setStringValue_(" ".join(str(text or "").split())[:300])

    # --- geometry for the creature -------------------------------------
    def perch(self, screen_h, s):
        si = getattr(self.owner, "status_item", None)
        up = getattr(self.owner, "_user_perch", None)
        if up is not None and (si is not None or not self.win.isVisible() or self.win.isMiniaturized()):
            return up                              # majitel ho sám položil: zůstane tam
        if si is not None:                         # v liště: za menu neběhá, leží ve svém rohu
            # bublina schovaná: pavouk si po práci lehne do pravého dolního rohu (nad Dock, ne přes okna)
            try:
                v = NSScreen.mainScreen().visibleFrame()
                x, y = v.origin.x + v.size.width - 64.0 * s, screen_h - v.origin.y - 58.0 * s
                if self.win.isVisible() and not self.win.isMiniaturized():
                    # otevřené Doupě v rohu: pavouk (i nit, štítek a štos) vedle něj, nikdy přes něj
                    f = self.win.frame()
                    top = screen_h - (f.origin.y + f.size.height)
                    if f.origin.x - 90.0 * s <= x <= f.origin.x + f.size.width + 90.0 * s:
                        x = f.origin.x - 170.0 * s          # místo i na štítek úlovků vpravo od něj
                        y = min(y, top + f.size.height - 40.0 * s)
                return (x, y)
            except Exception:
                return None
        if not self.win.isVisible() or self.win.isMiniaturized():
            return None
        f = self.win.frame()
        top = screen_h - (f.origin.y + f.size.height)
        if getattr(self.owner, "status_item", None) is not None:
            # bublina visí pod lištou: pavouk sedí vedle ní, ne přes lištu a hodiny
            return (f.origin.x - 170.0 * s, top + 120.0 * s)
        return (f.origin.x + f.size.width * 0.70, top - 6.0 * s)

    def drop_point(self, screen_h):
        """Where a tossed finding lands (screen coords, top-left origin); None while the panel is hidden."""
        if not self.win.isVisible() or self.win.isMiniaturized():
            return None
        f = self.win.frame()
        top = screen_h - (f.origin.y + f.size.height)
        return (f.origin.x + f.size.width * 0.5, top + f.size.height * 0.5)

    # --- commands from the agent ----------------------------------------
    def handle(self, m):
        c = m.get("cmd")
        if c == "uhni":                       # majitel se přihlašuje v oknech klonů: Doupě za ně, nic nezakrývá
            try:
                self.win.orderBack_(None)
            except Exception:
                pass
            return
        if c == "prace":                      # „Teď dělám“ – kreslí jen doupě, tady se jen pamatuje
            self.prace_msg = m
            return
        if c == "setup":                      # průvodce prvním spuštěním: kreslí ho jen doupě (bez WebKitu nativní okno)
            self.setup_msg = None if m.get("close") else m
            if getattr(self, "web", None) is None:          # bez doupěte: starý nativní návod jen k oprávněním
                if not m.get("close") and m.get("chybi"):
                    self.show_permissions(m.get("chybi"), str(m.get("text") or ""))
                else:
                    self.close_permissions()
            return
        if c == "social":                     # karta SÍTĚ: stav smyčky a historie (Doupě ji kreslí, lišta má fajfku)
            self.social = m
            return
        if c == "status":
            self.set_status(m.get("text", ""))
        elif c == "answer":
            text = plain_answer(m.get("text", ""))
            src = m.get("sources") or []
            if src:
                lines = []
                for i, sx in enumerate(src, 1):
                    if isinstance(sx, dict):
                        t = sx.get("title") or ""
                        u = sx.get("url") or ""
                        lines.append("%d. %s%s%s" % (i, t, " – " if t and u else "", u))
                    else:
                        lines.append("%d. %s" % (i, sx))
                text += "\n\nZdroje:\n" + "\n".join(lines)
            self.set_result(text)
        elif c == "busy":
            self.set_busy(bool(m.get("on", True)))
        elif c == "need_key":
            self.mode = "key"
            self._key_check = False
            self.update_buttons()
            self.task_field.setHidden_(True)
            self.key_field.setHidden_(False)
            self.key_field.setEnabled_(True)
            self.button.setEnabled_(True)
            self.button.setTitle_("Uložit")
            err = m.get("error")
            self.set_status(("Klíč nefunguje: %s" % err) if err else
                            "Vlož klíč Tvora (tvor_…) nebo Anthropic API klíč")
            self.set_result(("⚠️ Klíč nefunguje: %s\n\n" % err if err else "")
                            + "Klíč najdeš na console.anthropic.com → API Keys. Zkopíruj ho, klikni do pole dole, "
                              "vlož ho (Cmd+V) a zmáčkni Enter. Uloží se jen u tebe v počítači (.env).")
            self.show(focus=self.key_field)
        elif c == "panel":
            own = getattr(self, "owner", None)
            if m.get("show", True) and own is not None and getattr(own, "status_item", None) is not None:
                if m.get("okno"):
                    own.okno_otevri()                  # Tvor jako aplikace: velké okno
                else:
                    own.menubar_show(True)             # Tvor v liště: Doupě vyskočí pod ikonou
            elif m.get("show", True):
                self.show()
            else:
                self.win.orderOut_(None)
        elif c == "confirm":
            self.show_confirm(m.get("id"), m.get("question") or m.get("text") or "")
        elif c == "confirm_close":
            if m.get("id") is None or m.get("id") == self.confirm_id:
                self.close_confirm()
        elif c == "computer":
            self.computer = bool(m.get("on", True))
            if self.computer:
                self._key_check = False          # a task runs: there is something to stop
                self.set_status("Tvor ovládá počítač – mezerník = pauza (ukážeš mu to), Esc nebo Stop = konec")
            self.update_buttons()
        elif c == "permissions":
            missing = [str(x) for x in (m.get("missing") or [])]
            if missing:
                self.show_permissions(missing, m.get("text") or "")
            else:
                self.close_permissions()
        elif c == "settings":
            self.open_settings()
        elif c == "ask":
            # the creature asks the owner something: the question shows here and the owner answers in
            # the same field (no new task, no "Vypustit" again)
            self.asking = m.get("id")
            q = " ".join(str(m.get("question") or m.get("text") or "").split())
            cur = str(self.result.string() or "").rstrip()
            self.set_result((cur + "\n\n" if cur else "") + "🕷️ " + q)
            self.set_status("Tvor se ptá – odpověz dole a zmáčkni Enter")
            self.task_field.setStringValue_("")
            self.task_field.setEnabled_(True)
            self.button.setEnabled_(True)
            self.button.setTitle_("Odpovědět")
            self.update_buttons()
            try:                                 # the same question pops out of the creature itself
                if getattr(self.owner, "status_item", None) is None:     # v liště je otázka jen v panelu
                    self.show_bubble(ask_id=m.get("id"), question=q, options=m.get("options"), wait=m.get("wait"))
            except Exception:
                report("bubbleAsk")
            self.show(focus=self.task_field)
        elif c == "ask_close":
            if self.asking is not None and (m.get("id") is None or m.get("id") == self.asking):
                self.end_ask()
        elif c == "note":
            # a finding the creature brought home: one compact line under the task (the den shows a card)
            title = " ".join(str(m.get("title") or "").split())[:90]
            host = url_host(m.get("url"))
            line = " — ".join(x for x in (title, host) if x)
            if line:
                cur = str(self.result.string() or "").rstrip()
                self.set_result((cur + "\n" if cur else "") + "  • " + line)
        elif c == "user":
            # a task that did not come from this window (command line): show it like a typed one
            text = str(m.get("text") or "").strip()
            self._key_check = False
            if text:
                self.set_result("› " + text)
            self.update_buttons()

    def end_ask(self):
        self.asking = None
        if self.bubble_ask is not None:          # answered (or closed) elsewhere: the bubble goes too
            self.close_bubble()
        self.button.setTitle_("Vypustit")
        self.task_field.setEnabled_(not self.busy)
        self.button.setEnabled_(not self.busy)
        self.update_buttons()

    def set_result(self, text):
        tv = self.result
        tv.setString_(text)
        try:
            tv.setTextColor_(NSColor.textColor())
            tv.setFont_(NSFont.systemFontOfSize_(13.0))
        except Exception:
            pass
        if text:
            self.linkify()
        try:
            tv.scrollRangeToVisible_((0, 0))
        except Exception:
            pass

    def linkify(self):
        """Make URLs in the answer clickable (they open in the default browser)."""
        try:
            ts = self.result.textStorage()
            n = ts.length()                      # UTF-16 length (emoji!) - not len() of the Python str
            det, _err = AK.NSDataDetector.dataDetectorWithTypes_error_(AK.NSTextCheckingTypeLink, None)
            if det is None:
                return
            for hit in det.matchesInString_options_range_(ts.string(), 0, (0, n)):
                url = hit.URL()
                if url is not None:
                    ts.addAttribute_value_range_(AK.NSLinkAttributeName, url, hit.range())
        except Exception:
            report("linkify")

    def set_busy(self, on):
        self.busy = on
        if not on:
            self._key_check = False
            self.computer = False
        self.task_field.setEnabled_(not on)
        self.button.setEnabled_(True if self.mode == "key" else not on)
        self.update_buttons()

    def update_buttons(self):
        """Stop replaces "Vypustit" while a task runs (not while the API key is being checked)."""
        stop = ((self.busy and self.mode == "task" and not self._key_check) or self.computer) \
            and getattr(self, "asking", None) is None       # answering the creature's question: the field + button
        self.stop_button.setHidden_(not stop)
        self.button.setHidden_(stop)

    def activate(self):
        try:
            NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        except Exception:
            report("activate")

    def show(self, focus=None):
        self.activate()
        self.win.makeKeyAndOrderFront_(None)
        self.win.makeFirstResponder_(focus or self.focus_view())

    # --- UI callbacks ----------------------------------------------------
    def panel_submit(self):
        now = time.time()
        if now - self._last_submit < 0.4:
            return
        if self.mode == "key":
            key = "".join(str(self.key_field.stringValue() or "").split())   # pasted keys often carry spaces/newlines
            if not key:
                return
            self._last_submit = now
            self.submit_key(key)
            return
        if getattr(self, "asking", None) is not None:        # the owner answers the creature's question
            text = str(self.task_field.stringValue() or "").strip()
            if not text:
                return
            self._last_submit = now
            self.submit_reply(text)
            return
        if self.busy:
            return
        task = str(self.task_field.stringValue() or "").strip()
        if not task:
            return
        self._last_submit = now
        self.submit_task(task)

    # the three things the owner can send (shared by the native fields and the den)
    def submit_key(self, key):
        self.key_field.setStringValue_("")
        self.mode = "task"
        self.key_field.setHidden_(True)
        self.task_field.setHidden_(False)
        self.button.setTitle_("Vypustit")
        self.set_status("Ověřuji klíč…")
        self._key_check = True
        self.set_busy(True)
        self.owner.emit({"key": key})
        self.win.makeFirstResponder_(self.focus_view())

    def submit_reply(self, text):
        aid, self.asking = self.asking, None
        cur = str(self.result.string() or "").rstrip()
        self.set_result((cur + "\n" if cur else "") + "› " + text)
        self.task_field.setStringValue_("")
        self.set_status("Díky, pokračuju…")
        self.end_ask()
        self.owner.emit({"reply": aid, "text": text})

    def submit_task(self, task):
        self.task_field.setStringValue_("")         # ready for the next message (the talk continues)
        self.set_result("› " + task)
        self.set_status("Vypouštím pavouka…")
        self.set_busy(True)                  # until the agent answers busy=false (no double submits)
        self.owner.emit({"task": task})

    def panel_closed(self):
        self.owner.request_quit(announce=True)

    # --- Stop (button / Esc) ---------------------------------------------------------------------
    def panel_stop(self):
        """Ends the current TASK (the agent sets its stop flag); the spider and the panel keep running."""
        now = time.time()
        if now - self._last_stop < 0.3:
            return
        self._last_stop = now
        self.set_status("Zastavuji… ⏹")
        self.owner.emit({"stop": True})

    def install_esc_monitor(self):
        """Esc while a task runs and the launcher is the key window = Stop.  A local monitor sees the key
        before a text field's field editor can swallow it (cancelOperation: is the fallback)."""
        def on_key(event):
            try:
                if event.keyCode() == ESC_KEYCODE and self.busy and self.win.isKeyWindow():
                    self.panel_stop()
                    return None                  # consumed
            except Exception:
                report("escMonitor")
            return event
        self._esc_handler = on_key               # keep the block's Python callable alive
        try:
            self._esc_monitor = AK.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(KEY_DOWN_MASK, on_key)
        except Exception:
            self._esc_monitor = None
            report("addLocalMonitor")

    # --- bublina u tvora ---------------------------------------------------------------------------
    def near_creature(self, win, w, h):
        """Put a small window right next to the creature (beside it, fully on the screen)."""
        try:
            o = self.owner
            s = float(getattr(o, "s", 1.0) or 1.0)
            cx, cy = float(o.sim.x), float(o.sh) - float(o.sim.y)        # AppKit: origin bottom-left
            gap = 70.0 * s
            x = cx + gap if cx + gap + w <= o.sw - 8.0 else cx - gap - w
            y = cy + 30.0 * s
            x = max(8.0, min(float(o.sw) - w - 8.0, x))
            y = max(8.0, min(float(o.sh) - h - 30.0, y))
            win.setFrameOrigin_((x, y))
        except Exception:
            report("nearCreature")

    def show_bubble(self, ask_id=None, question=None, options=None, wait=None):
        """Talk bubble at the creature.  ask_id set = the creature's question (answer goes back as its reply);
        otherwise the owner clicked the creature and writes to it: a new task when idle, a note for the
        running task when busy.  options = quick answers (one button each, above the field)."""
        self.close_bubble()
        asking = ask_id is not None
        opts = [" ".join(str(o).split())[:40] for o in (options or []) if str(o).strip()][:4] if asking else []
        rows = (len(opts) + 1) // 2
        w, m = BUBBLE_W, 14.0
        h = BUBBLE_H + rows * 36.0 + (18.0 if asking and wait else 0.0)
        p = _dialog("Tvor se ptá" if asking else "Napiš tvorovi", w, h, nonactivating=True)
        p._cancel_cb = self.bubble_skip
        cv = p.contentView()
        text = str(question or "").strip() if asking else (
            "Píšu si to k tomu, co právě dělám." if self.busy else "Co pro tebe mám udělat?")
        base = 82.0 + rows * 36.0
        hint_h = 18.0 if asking and wait else 0.0
        cv.addSubview_(_wrap_label(NSMakeRect(m, base + hint_h, w - 2 * m, h - base - hint_h - 10), text[:400], 13.0))
        if hint_h:
            cv.addSubview_(_wrap_label(NSMakeRect(m, base, w - 2 * m, hint_h),
                                       "Když neodpovíš do %d s, rozhodnu sám." % int(wait), 11.0))
        self.bubble_opts = opts
        bw = (w - 2 * m - 8) / 2.0
        for k, o in enumerate(opts):             # quick answers: two per row, the first one top left
            r, col = divmod(k, 2)
            b = _button(NSMakeRect(m + col * (bw + 8), 82 + (rows - 1 - r) * 36.0, bw, 30), o, "bubbleOpt:",
                        self.ctrl)
            try:
                b.setTag_(k)
            except Exception:
                pass
            cv.addSubview_(b)
        field = NSTextField.alloc().initWithFrame_(NSMakeRect(m, 50, w - 2 * m, 24))
        field.setPlaceholderString_("Odpověz tvorovi…" if asking else "Napiš mu…")
        field.setTarget_(self.ctrl)
        field.setAction_("bubbleSend:")          # Enter in the field
        try:
            field.cell().setSendsActionOnEndEditing_(False)      # focus loss must not send
            field.cell().setScrollable_(True)
        except Exception:
            pass
        cv.addSubview_(field)
        cv.addSubview_(_button(NSMakeRect(w - m - 100, 10, 100, 30), "Odeslat", "bubbleSend:", self.ctrl, key=""))
        cv.addSubview_(_button(NSMakeRect(m, 10, 130, 30), "Najdi sám" if asking else "Zavřít", "bubbleSkip:",
                               self.ctrl, key="\x1b"))
        self.bubble_win, self.bubble_field, self.bubble_ask = p, field, ask_id
        self.near_creature(p, w, h)
        p.orderFrontRegardless()
        if not asking:                           # the owner clicked the creature: he wants to type right away
            try:
                p.makeKeyAndOrderFront_(None)
                p.makeFirstResponder_(field)
            except Exception:
                report("bubbleFocus")

    def close_bubble(self):
        w, self.bubble_win, self.bubble_field, self.bubble_ask = self.bubble_win, None, None, None
        if w is not None:
            w.orderOut_(None)
            self._retire(w)

    def bubble_send(self):
        if self.bubble_win is None:
            return
        text = " ".join(str(self.bubble_field.stringValue() or "").split())[:2000]
        ask_id = self.bubble_ask
        if not text:
            return                               # empty Enter does nothing ("Rozhodni sám" is the way to skip)
        self.close_bubble()
        if ask_id is not None:
            self.handle({"cmd": "ask_close", "id": ask_id})      # the question is answered: close it in the den too
            self.owner.emit({"reply": ask_id, "text": text})
        elif self.busy:
            self.handle({"cmd": "user", "text": text})           # shown in the conversation like a typed message
            self.owner.emit({"hint": text})                      # reaches the running task at its next step
        else:
            self.handle({"cmd": "user", "text": text})
            self.set_busy(True)
            self.owner.emit({"task": text})

    def bubble_option(self, k):
        """A quick answer button in the bubble = that text as the reply."""
        opts = getattr(self, "bubble_opts", None) or []
        ask_id = self.bubble_ask
        if self.bubble_win is None or ask_id is None or not 0 <= int(k) < len(opts):
            return
        text = opts[int(k)]
        self.close_bubble()
        self.handle({"cmd": "ask_close", "id": ask_id})
        self.owner.emit({"reply": ask_id, "text": text})

    def bubble_skip(self):
        ask_id = self.bubble_ask
        had = self.bubble_win is not None
        self.close_bubble()
        if had and ask_id is not None:           # "decide yourself": an empty reply = go on the best way you can
            self.handle({"cmd": "ask_close", "id": ask_id})
            self.owner.emit({"reply": ask_id, "text": ""})

    def creature_clicked(self):
        o = self.owner
        if ((self.busy or getattr(self, "computer", False)) and hasattr(o, "mys_svol")
                and not getattr(o, "_bez_mysi", False)):   # učení bez myši: Shift+klik otevře menu, myš nebere
            o.mys_svol()                         # při práci: klik = „vezmi si myš“ (za 3 s), Doupě se neotvírá
            return
        if getattr(o, "status_item", None) is not None:
            # klik na pavouka = malé menu s tlačítky hned vedle něj (žádné okno „Napiš tvorovi“)
            o._user_perch = (float(o.sim.x), float(o.sim.y))   # klik = chce si s ním hrát: zůstane, kde je
            o.inq.put({"cmd": "mood", "mood": "happy"})
            if self.win.isVisible():
                self.win.orderOut_(None)
            else:
                o.menubar_show(focus=True, at=(float(o.sim.x), float(o.sh) - float(o.sim.y)))
            return
        if self.confirm_id is not None or self.bubble_win is not None or self.mode != "task":
            return                               # a question is already open (or the key is missing): nothing new
        self.show_bubble()

    # --- „Smí tvor …?“ -----------------------------------------------------------------------------
    def show_confirm(self, cid, question):
        """Non-activating Ano/Ne panel: the app the creature controls keeps keyboard focus.  "Ne" is the
        default (Esc); "Ano" has NO key equivalent, so a stray Enter can never approve anything."""
        if self.confirm_id is not None:          # one dialog at a time: the previous question = "Ne"
            self.answer_confirm(False)
        question = str(question or "").strip() or "Smí tvor pokračovat?"
        w, h, m = CONFIRM_W, CONFIRM_H, 16.0
        p = _dialog("Smí tvor…?", w, h, nonactivating=True)
        p._cancel_cb = self.confirm_cancel
        cv = p.contentView()
        cv.addSubview_(_wrap_label(NSMakeRect(m, 58, w - 2 * m, h - 58 - 12), question[:600], 13.0))
        no = _button(NSMakeRect(w - m - 110, 14, 110, 32), "Ne", "confirmNo:", self.ctrl, key="\x1b")
        yes = _button(NSMakeRect(w - m - 230, 14, 110, 32), "Ano", "confirmYes:", self.ctrl, key="")
        cv.addSubview_(yes)
        cv.addSubview_(no)
        self.confirm_win, self.confirm_id = p, cid
        self.confirm_yes, self.confirm_no = yes, no
        self.near_creature(p, w, h)              # the question pops out of the creature, not somewhere on the screen
        p.orderFrontRegardless()                 # no makeKey / activate: do not steal focus

    def _retire(self, w):
        """Dialogs are closed from their own button actions (Ano/Ne, Uložit…). Dropping the last Python
        reference there would deallocate the NSPanel while AppKit is still dispatching that click
        -> keep the last few closed windows alive a little longer."""
        self._retired.append(w)
        del self._retired[:-6]

    def confirm_cancel(self):
        self.answer_confirm(False)

    def answer_confirm(self, ok):
        cid = self.confirm_id
        self.close_confirm()
        if cid == "uk-kos":                      # otázka z úklidu plochy – odpověď si nechá overlay
            q = getattr(self.owner, "_uk_ans", None)
            if q is not None:
                q.put(bool(ok))
            return
        if cid is not None:
            self.owner.emit({"confirm_reply": cid, "ok": bool(ok)})

    def close_confirm(self):
        w, self.confirm_win, self.confirm_id = self.confirm_win, None, None
        if w is not None:
            w.orderOut_(None)
            self._retire(w)

    # --- Nastavení (generated from permissions.Policy.schema_cs()) ---------------------------------
    def open_locker(self):
        self.owner.open_locker()

    def open_settings(self):
        if self.settings_win is not None and self.settings_win.isVisible():
            self.activate()
            self.settings_win.makeKeyAndOrderFront_(None)
            return
        self.close_settings()                    # closed with the title-bar button -> rebuild with fresh values
        import permissions
        try:
            schema = permissions.Policy.load(SETTINGS_PATH).schema_cs()
        except Exception as e:
            report("loadSettings")
            schema = permissions.Policy().schema_cs()
            schema["error"] = "Nastavení nejde načíst (%s) – Uložit ho přepíše." % e
        w, h, m = SETTINGS_W, SETTINGS_H, 18.0
        iw = w - 2 * m
        p = _dialog("Nastavení tvora", w, h)
        p._cancel_cb = self.close_settings
        cv = p.contentView()
        y = [h - 12.0]

        def row(height, gap=6.0, indent=0.0):
            y[0] -= height
            r = NSMakeRect(m + indent, y[0], iw - indent, height)
            y[0] -= gap
            return r

        title = _label(row(20), 14.0, bold=True)
        title.setStringValue_("Co tvor smí (vypni, co nechceš)")
        cv.addSubview_(title)
        if schema.get("error"):
            cv.addSubview_(_wrap_label(row(34), schema["error"], 11.0, bold=True))
        st = {"controls": {}, "warn": None}
        for f in schema.get("fields", []):
            key, kind = f.get("key"), f.get("type")
            if kind == "bool":
                b = NSButton.alloc().initWithFrame_(row(26, 4.0))
                b.setButtonType_(BTN_SWITCH)
                b.setTitle_(str(f.get("label") or key))
                b.setState_(STATE_ON if f.get("value") else STATE_OFF)
                b.setFont_(NSFont.systemFontOfSize_(13.5))
                b.setTarget_(self.ctrl)
                b.setAction_("settingsChanged:")
                cv.addSubview_(b)
                st["controls"][key] = ("bool", b, f)
                if key in ("control", "computer_control"):
                    warn = _wrap_label(row(30, 4.0, indent=20.0), "Tvor hýbe myší a píše ve tvých aplikacích. "
                                       "Zastavíš ho klávesou Esc nebo tlačítkem Stop.", 11.0, bold=True)
                    try:
                        warn.setTextColor_(NSColor.systemOrangeColor())
                    except Exception:
                        pass
                    warn.setHidden_(not f.get("value"))
                    cv.addSubview_(warn)
                    st["warn"] = warn
            elif kind == "choice":
                lab = _label(row(18, 2.0), 12.0, bold=True)
                lab.setStringValue_(str(f.get("label") or key))
                cv.addSubview_(lab)
                opts = list(f.get("options") or [])
                pu = AK.NSPopUpButton.alloc().initWithFrame_pullsDown_(row(26, 8.0), False)
                pu.addItemsWithTitles_([str(o.get("label") or o.get("value")) for o in opts])
                vals = [o.get("value") for o in opts]
                pu.selectItemAtIndex_(vals.index(f.get("value")) if f.get("value") in vals else 0)
                cv.addSubview_(pu)
                st["controls"][key] = ("choice", pu, f)
            elif kind == "list":
                lab = _label(row(18, 2.0), 12.0, bold=True)
                lab.setStringValue_(str(f.get("label") or key))
                cv.addSubview_(lab)
                tf = NSTextField.alloc().initWithFrame_(row(24, 2.0))
                tf.setStringValue_(", ".join(str(v) for v in (f.get("value") or [])))
                tf.setPlaceholderString_("prázdné = všude" if key == "allowed_apps" else "např. Terminál, Klíčenka")
                cv.addSubview_(tf)
                y[0] -= 6.0
                st["controls"][key] = ("list", tf, f)
        rules = ["• " + str(r) for r in schema.get("hard_rules", [])]
        if rules:
            cv.addSubview_(_wrap_label(row(_rules_height(rules, iw)), "\n".join(r[2:] for r in rules), 11.0))
        st["msg"] = _label(NSMakeRect(m, 52, iw, 18), 11.0, bold=True)
        cv.addSubview_(st["msg"])
        cv.addSubview_(_button(NSMakeRect(w - m - 110, 12, 110, 32), "Uložit", "saveSettings:", self.ctrl, key="\r"))
        cv.addSubview_(_button(NSMakeRect(w - m - 230, 12, 110, 32), "Zrušit", "cancelSettings:", self.ctrl,
                               key="\x1b"))
        self.settings_win, self.settings = p, st
        self.activate()                          # the owner clicked "Nastavení": focus is wanted here
        p.makeKeyAndOrderFront_(None)

    def settings_changed(self):
        st = self.settings or {}
        cc = st.get("controls", {}).get("control") or st.get("controls", {}).get("computer_control")
        if cc and st.get("warn") is not None:
            st["warn"].setHidden_(cc[1].state() != STATE_ON)

    def settings_values(self):
        values = {}
        for key, (kind, ctl, f) in (self.settings or {}).get("controls", {}).items():
            if kind == "bool":
                values[key] = ctl.state() == STATE_ON
            elif kind == "choice":
                opts = list(f.get("options") or [])
                i = ctl.indexOfSelectedItem()
                values[key] = opts[i].get("value") if 0 <= i < len(opts) else f.get("value")
            elif kind == "list":
                values[key] = [x.strip() for x in re.split(r"[,;\n]", str(ctl.stringValue() or "")) if x.strip()]
        return values

    def save_settings(self):
        if not self.settings:
            return
        import permissions
        try:
            pol = permissions.Policy.load(SETTINGS_PATH)
            pol.update(self.settings_values())
            pol.save()                           # atomic (tempfile + os.replace)
        except Exception as e:
            report("saveSettings")
            self.settings["msg"].setStringValue_("Uložení selhalo: %s" % str(e)[:120])
            return
        self.close_settings()
        self.set_status("Nastavení uloženo ✅")
        self.owner.emit({"settings_saved": True})

    def close_settings(self):
        w, self.settings_win, self.settings = self.settings_win, None, None
        if w is not None:
            w.orderOut_(None)
            self._retire(w)

    # --- macOS permissions onboarding -------------------------------------------------------------
    def show_permissions(self, missing, text):
        self.close_permissions()
        names = {"screen": "Záznam obrazovky", "accessibility": "Zpřístupnění"}
        w, h, m = PERM_W, PERM_H, 18.0
        p = _dialog("Oprávnění macOS", w, h)
        p._cancel_cb = self.close_permissions
        cv = p.contentView()
        head = _label(NSMakeRect(m, h - 36, w - 2 * m, 20), 13.0, bold=True)
        head.setStringValue_("Tvor potřebuje: " + ", ".join(names.get(k, k) for k in missing))
        cv.addSubview_(head)
        cv.addSubview_(_wrap_label(NSMakeRect(m, 60, w - 2 * m, h - 36 - 68), text, 12.0))
        cv.addSubview_(_button(NSMakeRect(w - m - 170, 14, 170, 32), "Otevřít Nastavení", "permOpen:", self.ctrl,
                               key="\r"))
        cv.addSubview_(_button(NSMakeRect(w - m - 340, 14, 165, 32), "Zkontrolovat znovu", "permCheck:", self.ctrl))
        cv.addSubview_(_button(NSMakeRect(m, 14, 100, 32), "Později", "permLater:", self.ctrl, key="\x1b"))
        self.perm_win = p
        p.orderFrontRegardless()

    def perm_open(self):
        self.set_status("Otevírám Nastavení systému…")
        self.owner.emit({"request_permissions": True})

    def perm_check(self):
        self.owner.emit({"permissions_check": True})

    def close_permissions(self):
        w, self.perm_win = self.perm_win, None
        if w is not None:
            w.orderOut_(None)
            self._retire(w)


# ================================================================ the den ===
_DEN_CLASSES = {}


def den_classes(WebKit):
    """The Objective-C classes that need WebKit.  Created on first use, after `import WebKit` worked:
    class statements at module level would make overlay.py unusable without pyobjc-framework-WebKit."""
    if _DEN_CLASSES:
        return _DEN_CLASSES["bridge"], _DEN_CLASSES["view"]

    class DenBridge(NSObject):
        """Script-message handler and navigation delegate of the den (every method is a real selector)."""

        def initWithOwner_(self, owner):
            self = objc.super(DenBridge, self).init()
            if self is None:
                return None
            self.owner = owner
            return self

        def userContentController_didReceiveScriptMessage_(self, controller, message):
            try:
                self.owner.den_message(message.body())
            except Exception:              # an exception must never escape into the AppKit run loop
                report("denMessage")

        def webView_didFailNavigation_withError_(self, webview, navigation, error):
            try:
                self.owner.den_fail("stránka doupěte se nenačetla")
            except Exception:
                report("denNavigation")

        def webView_didFailProvisionalNavigation_withError_(self, webview, navigation, error):
            try:
                self.owner.den_fail("stránka doupěte se nenačetla")
            except Exception:
                report("denNavigation")

        def webViewWebContentProcessDidTerminate_(self, webview):
            try:
                self.owner.den_fail("proces WebKitu skončil")
            except Exception:
                report("denTerminated")

    class DenWebView(WebKit.WKWebView):
        """The first click works even while another app is active (Stop must not need two clicks)."""

        def acceptsFirstMouse_(self, event):
            return True

    _DEN_CLASSES.update(bridge=DenBridge, view=DenWebView)
    return DenBridge, DenWebView


class DenPanel(Panel):
    """The den ("Doupě"): the launcher panel with the HTML conversation from den_ui.py in a WKWebView.

    It IS a Panel: the native controls are built as always and keep mirroring every command, they are just
    not in the window - its content view is the web view.  So the settings / „Smí tvor…?“ / permissions
    dialogs, Stop, Esc and the protocol are the native ones, and when WebKit is missing, the view cannot
    be created, the handshake does not finish in DEN_READY_TIMEOUT s or the page's process dies, the
    native content view simply goes back into the window (den_fail) with the current state already in it.

    Handshake (both directions must work before the den is trusted): the page posts {"ready":true}, we
    evaluate {"cmd":"ping"} in it, it posts {"pong":true}.  Commands that arrive earlier are queued."""

    web = None                               # the WKWebView while the den is in use
    den_failed = None                        # why the den was given up (None = it was not)

    def setup(self):
        self._den_loaded = False             # the page said "ready" (it can talk to us)
        self._den_ready = False              # ... and answered our ping (it can hear us): the den is in use
        self._den_queue = []                 # commands that arrived before that
        self._den_deadline = None
        self._den_bridge = self._den_ucc = self._native_cv = self._native_frame = None
        self._den_logs = 0
        self._den_errors = 0
        self._den_custom = False             # the page is the night version (den.html), not the factory one
        try:
            self.den_start()
        except Exception as e:               # ImportError (no pyobjc-framework-WebKit), creating the view failed…
            self.den_fail("%s: %s" % (type(e).__name__, e))

    def den_start(self):
        import WebKit                                    # pyobjc-framework-WebKit
        import den_ui
        Bridge, WebView = den_classes(WebKit)
        cfg = WebKit.WKWebViewConfiguration.alloc().init()
        ucc = cfg.userContentController()
        bridge = Bridge.alloc().initWithOwner_(self)
        ucc.addScriptMessageHandler_name_(bridge, "den")
        self._den_bridge, self._den_ucc = bridge, ucc    # the navigation delegate is a weak reference
        web = WebView.alloc().initWithFrame_configuration_(NSMakeRect(0, 0, DEN_W, DEN_H), cfg)
        web.setAutoresizingMask_(VIEW_W_SIZABLE | VIEW_H_SIZABLE)
        web.setNavigationDelegate_(bridge)
        try:                                 # transparent until the page has painted: the window colour shows
            web.setValue_forKey_(False, "drawsBackground")
        except Exception:
            pass
        self._native_cv = self.win.contentView()
        self.web = web
        self.den_chrome(True)
        self.win.setContentView_(web)
        html, self._den_custom = den_ui.current_html()   # the owner's accepted night version, else factory
        web.loadHTMLString_baseURL_(html, None)

    def den_chrome(self, on):
        """Window dressing.  Den: taller, resizable, the title bar melts into the page.  Every step is
        optional - a refused cosmetic call must break neither the den nor the way back."""
        w = self.win

        def step(fn, *args):
            try:
                fn(*args)
            except Exception:
                report("denChrome")
        if on:
            f = w.frame()
            self._native_frame = (f.size.width, f.size.height)
            scr = NSScreen.screens()[0].visibleFrame()
            cw = max(DEN_MIN_W, min(DEN_W, scr.size.width - 40.0))
            ch = max(DEN_MIN_H, min(DEN_H, scr.size.height - 90.0))
            step(w.setStyleMask_, NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | STYLE_RESIZABLE)
            try:
                fr = w.frameRectForContentRect_(NSMakeRect(f.origin.x, f.origin.y, cw, ch))
                w.setFrame_display_(NSMakeRect(f.origin.x, f.origin.y, fr.size.width, fr.size.height), True)
            except Exception:
                report("denChrome")
            step(w.setContentMinSize_, (DEN_MIN_W, DEN_MIN_H))
            step(w.setTitle_, "Doupě")
            step(w.setTitlebarAppearsTransparent_, True)
            step(w.setTitleVisibility_, TITLE_HIDDEN)
            step(w.setBackgroundColor_, rgba(DEN_BG))
            step(self.den_buttons, True)
        else:
            step(self.den_buttons, False)
            step(w.setTitlebarAppearsTransparent_, False)
            step(w.setTitleVisibility_, TITLE_VISIBLE)
            step(w.setBackgroundColor_, NSColor.windowBackgroundColor())
            step(w.setTitle_, "Web Spider")
            step(w.setContentMinSize_, (PANEL_W, PANEL_H))
            step(w.setStyleMask_, NSWindowStyleMaskTitled | NSWindowStyleMaskClosable)
            if self._native_frame:
                try:
                    f = w.frame()
                    w.setFrame_display_(NSMakeRect(f.origin.x, f.origin.y, *self._native_frame), True)
                except Exception:
                    report("denChrome")

    def den_buttons(self, hide):
        """Only the close button in the den's title bar (minimise is dead in a panel, zoom makes no sense)."""
        for kind in (WINDOW_BUTTON_MINIATURIZE, WINDOW_BUTTON_ZOOM):
            b = self.win.standardWindowButton_(kind)
            if b is not None:
                b.setHidden_(bool(hide))

    def den_fail(self, why):
        """Give the den up for good and carry on with the native panel in the same window."""
        if self.den_failed is not None:
            return
        self.den_failed = str(why)
        try:
            sys.stderr.write("[overlay] doupě (WebKit) nejede: %s – používám nativní panel\n" % why)
            sys.stderr.flush()
        except Exception:
            pass
        if self._den_custom:                  # the night version did not come up: next start = factory den
            self._den_custom = False
            try:
                import den_ui
                den_ui.mark_bad(why)
            except Exception:
                report("denMarkBad")
        web, self.web = self.web, None
        self._den_loaded = self._den_ready = False
        self._den_queue = []
        self._den_deadline = None
        if self._den_ucc is not None:
            try:
                self._den_ucc.removeScriptMessageHandlerForName_("den")
            except Exception:
                report("denTeardown")
        if web is None:
            return                            # the window was never changed
        for fn, args in ((web.setNavigationDelegate_, (None,)), (web.stopLoading, ())):
            try:
                fn(*args)
            except Exception:
                report("denTeardown")
        self.den_chrome(False)
        try:
            self.win.setContentView_(self._native_cv)
        except Exception:
            report("denTeardown")
        self._retire(web)                     # we may be inside one of its own callbacks right now
        try:
            if self.win.isVisible():
                self.win.makeFirstResponder_(self.focus_view())
        except Exception:
            report("denTeardown")

    def poll(self, now):
        if self.web is None or self._den_ready:
            return
        if self._den_deadline is None:        # counted from the first turn of the run loop
            self._den_deadline = now + DEN_READY_TIMEOUT
        elif now >= self._den_deadline:
            self.den_fail(("stránka do %g s neodpověděla na povel" if self._den_loaded
                           else "okno se do %g s neohlásilo") % DEN_READY_TIMEOUT)

    # --- geometry / focus -------------------------------------------------------------------------
    def focus_view(self):
        return self.web if self.web is not None else Panel.focus_view(self)

    def show(self, focus=None):
        if self.web is None:
            return Panel.show(self, focus)
        self.activate()
        self.win.makeKeyAndOrderFront_(None)
        self.win.makeFirstResponder_(self.web)
        self.den_send({"cmd": "focus"})

    def drop_point(self, screen_h):
        pt = Panel.drop_point(self, screen_h)
        if pt is None or self.web is None:
            return pt
        f = self.win.frame()                  # the newest finding: on the thread, just above the input bar
        top = screen_h - (f.origin.y + f.size.height)
        return (f.origin.x + 24.0, top + max(60.0, f.size.height - 100.0))

    # --- agent -> page ------------------------------------------------------------------------------
    def handle(self, m):
        if m.get("cmd") == "ucty":            # karta Účty: přehled si overlay čte z Klíčenky sám (hesla agentovi nejdou)
            self.den_ucty_karta(otevri=bool(m.get("otevri")))
            return
        try:
            Panel.handle(self, m)             # the native controls mirror everything (fallback loses nothing)
        finally:                              # ... and a hiccup in the mirror must not starve the page
            if self.web is not None and m.get("cmd") in DEN_CMDS:
                self.den_send(m)

    # --- Účty: přihlášení k sítím v Klíčence (trezor.py) --------------------------------------------------
    def den_ucty(self, q):
        """Účty a propojení v Doupěti: uložit / smazat přihlášení, přidat vlastní web, otevřít přihlášení v okně.
        Heslo jde rovnou do Klíčenky – agentovi, do logu ani zpátky na stránku se nedostane (agent dostane jen,
        který účet se změnil)."""
        import trezor
        if not isinstance(q, dict):
            return
        a, sit = q.get("action"), " ".join(str(q.get("sit") or "").split())[:40]
        jmeno = trezor.nazev(sit)
        note = ""
        if a == "ulozit":
            err = trezor.uloz(sit, q.get("login"), q.get("heslo"))
            q.pop("heslo", None)
            note = err or "Uloženo do Klíčenky: %s. Příště se přihlásím sám." % jmeno
            if not err:
                self.owner.emit({"ucty": {"action": "ulozeno", "sit": sit}})
        elif a == "smazat":
            trezor.smaz(sit)
            note = "Smazáno: %s." % jmeno
            self.owner.emit({"ucty": {"action": "smazano", "sit": sit}})
        elif a == "pridat":                   # vlastní web nebo aplikace (jen název a adresa, žádné tajemství)
            wid, err = trezor.pridej_web(q.get("nazev"), q.get("url"))
            note = err or "Přidáno: %s. Ulož přihlášení, nebo se přihlas v okně." % trezor.nazev(wid)
        elif a == "odebrat" and sit.startswith("web-"):
            trezor.smaz(sit)
            trezor.odeber_web(sit)
            note = "Odebráno: %s." % jmeno
        elif a == "typ":                      # Co ještě chybí: majitel vybral typ podnikání (nebo auto)
            import doporuceni
            doporuceni.zvol(" ".join(str(q.get("typ") or "").split())[:20])
        elif a == "oblast":                   # Co ještě chybí: co zrovna řešíš (Web, Sítě, Poptávky…)
            import doporuceni
            doporuceni.zvol_oblast(" ".join(str(q.get("oblast") or "").split())[:20])
        elif a == "info":                     # krátký údaj o firmě (žádná hesla) – Tvor ho zná při práci
            import doporuceni
            err = doporuceni.uloz_info(str(q.get("klic") or "")[:30], q.get("text"))
            note = err or "Uloženo."
        elif a == "okno" and trezor.zname(sit):   # přihlásit se ručně v Tvorově Chromu (Google, banky, 2FA)
            self.owner.emit({"ucty": {"action": "okno", "sit": sit}})
            note = "Otevírám přihlášení %s v Tvorově Chromu – přihlas se tam, Tvor si to zapamatuje." % jmeno
        self.den_ucty_karta(note=note)

    def den_ucty_karta(self, note="", otevri=False):
        try:
            import trezor
            prehled = {s_: trezor.zakryj(lg) for s_, lg in trezor.prehled().items()}
            katalog = [{k: x[k] for k in ("id", "nazev", "skupina", "napoveda")} for x in trezor.katalog()]
            skupiny = [list(g) for g in trezor.SKUPINY]
        except Exception:
            report("ucty")
            prehled, katalog, skupiny = {}, [], []
        try:
            import doporuceni                 # co ještě chybí pro majitelův typ podnikání (bez hesel, jen ano/ne)
            dop = doporuceni.karta(ulozene={k: True for k in prehled})
        except Exception:
            report("doporuceni")
            dop = None
        self.den_send({"cmd": "ucty", "prehled": prehled, "katalog": katalog, "skupiny": skupiny, "doporuceni": dop,
                       "note": str(note or "")[:200], "otevri": bool(otevri)})

    def set_status(self, text):
        Panel.set_status(self, text)
        self.den_send({"cmd": "status", "text": str(self.status.stringValue() or "")})

    def den_send(self, m):
        if self.web is None:
            return
        if not self._den_ready:
            self._den_queue.append(m)
            del self._den_queue[:-400]
            return
        self.den_eval(m)

    def den_eval(self, m):
        try:                                  # ASCII JSON is valid JavaScript (non-ASCII is \u-escaped)
            self.web.evaluateJavaScript_completionHandler_("window.den&&window.den.handle(%s)" % json.dumps(m), None)
        except Exception:
            report("denSend")
            self._den_errors += 1
            if self._den_errors >= 3:
                self.den_fail("stránce nejde nic poslat")

    def den_sync(self):
        """The page announced itself again (it was reloaded): replay what the native mirror knows."""
        self.den_send({"cmd": "status", "text": str(self.status.stringValue() or "")})
        if self.mode == "key":
            self.den_send({"cmd": "need_key"})
        self.den_send({"cmd": "busy", "on": bool(self.busy)})
        if self.computer:
            self.den_send({"cmd": "computer", "on": True})
        if getattr(self, "social", None):
            self.den_send(self.social)
        if getattr(self, "setup_msg", None):     # (ne self.setup – to je metoda Panel.setup)
            self.den_send(self.setup_msg)
        if getattr(self, "prace_msg", None):     # „Teď dělám“ po znovunačtení stránky
            self.den_send(self.prace_msg)

    # --- page -> agent ------------------------------------------------------------------------------
    def den_trusted(self):
        """Only our own page (about:blank) may talk to us - never a document the view navigated to."""
        try:
            u = self.web.URL()
            scheme = str(u.scheme() or "").lower() if u is not None else ""
        except Exception:
            return True
        return scheme not in ("http", "https", "file", "ftp", "data", "blob", "javascript")

    def den_message(self, body):
        if self.web is None:
            return
        if isinstance(body, str):
            try:
                body = json.loads(body)
            except ValueError:
                return
        m = plain(body)
        if not isinstance(m, dict):
            return
        if not self.den_trusted():
            self.den_fail("okno odešlo na cizí stránku")
            return
        if m.get("ready"):
            self._den_loaded = True
            if self._den_ready:
                self.den_sync()               # the page was loaded again
            else:
                self.den_eval({"cmd": "ping"})    # it can talk to us - can it hear us?
            return
        if m.get("pong"):
            if self._den_loaded and not self._den_ready:
                self._den_ready = True
                queue_, self._den_queue = self._den_queue, []
                for q in queue_:
                    self.den_send(q)
            return
        if not self._den_ready:
            return
        if m.get("klavesnice"):               # klik do pole: Doupě si vezme klávesnici (jinak píšeš do appky vepředu)
            try:
                self.activate()
                self.win.makeKeyAndOrderFront_(None)
                self.win.makeFirstResponder_(self.web)
            except Exception:
                report("klavesnice")
            return
        if m.get("log") is not None:
            self._den_logs += 1
            if self._den_logs <= 5:
                sys.stderr.write("[overlay] doupě: %s\n" % " ".join(str(m["log"]).split())[:300])
                sys.stderr.flush()
        elif m.get("stop"):
            self.panel_stop()
        elif m.get("settings"):
            self.open_settings()
        elif m.get("locker"):
            self.open_locker()
        elif "open" in m:
            self.den_open(m.get("open"))
        elif "key" in m:
            key = "".join(str(m.get("key") or "").split())
            if key:
                self.submit_key(key)
        elif "height" in m:
            try:
                self.owner.den_height(max(80.0, min(900.0, float(m.get("height") or 0))))
            except (TypeError, ValueError):
                pass
        elif "reply" in m:
            text = str(m.get("text") or "").strip()[:4000]
            rid = m.get("reply")
            if str(rid or "").startswith("uk-"):      # otázka overlaye (úklid, pomoc po položení): odpověď si nechá sám
                q = getattr(self.owner, "_uk_replies", {}).get(str(rid))
                self.asking = None
                self.den_send({"cmd": "ask_close", "id": rid})
                if q is not None:
                    q.put(text)
                return
            if self.asking is None or not text or (rid is not None and str(rid) != str(plain(self.asking))):
                return                        # the question is gone (timeout, Stop) - nobody waits for this
            self.submit_reply(text)           # emits the id the agent sent, not the page's copy of it
        elif "queue" in m:                    # the "Ke schválení" card: approve / edit / drop a draft
            q = m.get("queue")
            if isinstance(q, dict) and q.get("action") in ("approve", "reject", "open", "approve_all"):
                out = {"action": q["action"], "id": " ".join(str(q.get("id") or "").split())[:20]}
                if q.get("text") is not None:
                    out["text"] = str(q.get("text"))[:3000]
                self.owner.emit({"queue": out})
        elif "ucty" in m:                     # the "Účty" form: logins to the networks (Keychain, never the agent)
            self.den_ucty(m.get("ucty"))
        elif "setup" in m:                    # průvodce prvním spuštěním
            q = m.get("setup")
            if isinstance(q, dict) and q.get("action") in ("krok", "preskocit", "hotovo", "pozdeji"):
                out = {"action": q["action"]}
                if q.get("krok") is not None:
                    out["krok"] = " ".join(str(q.get("krok") or "").split())[:20]
                self.owner.emit({"setup": out})
        elif "social" in m:                   # the "SÍTĚ" card: start / stop, switches, open a screenshot, refresh
            q = m.get("social")
            if isinstance(q, dict) and q.get("action") in ("start", "stop", "refresh", "snimek", "cinnost", "klony",
                                                            "odeslat", "zahodit", "hotovo", "kopirovat", "klon_skin"):
                out = {"action": q["action"]}
                if q.get("id") is not None:
                    out["id"] = " ".join(str(q.get("id") or "").split())[:24]
                if q["action"] == "cinnost":      # a switch: what the loop does (comment, follow, reply…) and where
                    out["co"] = " ".join(str(q.get("co") or "").split())[:20]
                if q["action"] in ("cinnost", "klony"):
                    out["on"] = bool(q.get("on"))
                if q["action"] in ("cinnost", "klon_skin") and q.get("sit"):   # KLONY: nastavení jednoho klona
                    out["sit"] = " ".join(str(q.get("sit") or "").split())[:20]
                if q["action"] == "klon_skin":
                    out["skin"] = " ".join(str(q.get("skin") or "").split())[:32]
                if q["action"] == "odeslat" and q.get("text") is not None:   # the owner may edit the text first
                    out["text"] = str(q.get("text"))[:600]
                self.owner.emit({"social": out})
                if q["action"] == "stop" and self.busy and (getattr(self, "social", None) or {}).get("running"):
                    self.panel_stop()         # the loop is in the middle of a round: stop it right now
        elif "biz" in m:                      # the "Obchod" card: what the creature may work with
            b = m.get("biz")
            if isinstance(b, dict):
                out = {}
                for k in ("web", "about", "connect", "ai", "rezim"):
                    if k in b:
                        out[k] = " ".join(str(b.get(k) or "").split())[:600]
                if "pokyny" in b:
                    out["pokyny"] = str(b.get("pokyny") or "")[:2000]
                for k in ("open", "start", "create_web"):
                    if b.get(k):
                        out[k] = True
                if out:
                    self.owner.emit({"biz": out})
        elif "task" in m:
            task = str(m.get("task") or "").strip()[:4000]
            if task:
                self.submit_task(task)
        elif isinstance(m.get("setting"), dict):
            k = str(m["setting"].get("key") or "")
            if k in NASTAVENI_KLICE:
                on = bool(m["setting"].get("value"))
                nastaveni_uloz(k, on)
                popis = {"uklid_po_startu": "Úklid po spuštění", "drzi_kurzor": "Držení kurzoru při práci",
                         "mys_po_kliku": "Myš jen po kliknutí na Tvora",
                         "chyta_vyber": "Chytání výběru myší", "pruhledny": "Průhlednost u kurzoru",
                         "aktualizace": "Aktualizace z GitHubu"}[k]
                self.set_status("%s: %s ✓" % (popis, "zapnuto" if on else "vypnuto"))
                try:                                  # pavouk dá najevo, že to slyšel
                    self.owner.inq.put({"cmd": "mood", "mood": "happy"})
                    self.owner.inq.put({"cmd": "wave", "on": True, "dur": 0.9})
                except Exception:
                    pass
                try:
                    self.owner._torcka_chk = self.owner._vyber_chk = 0.0
                    self.owner.menubar_refresh()
                except Exception:
                    pass
            self.den_send({"cmd": "settings", "values": nastaveni_vse()})
        elif m.get("action") == "settings":
            self.den_send({"cmd": "settings", "values": nastaveni_vse(), "policy": self.den_policy()})
        elif isinstance(m.get("policy"), dict):          # „Co smí“ v záložce Nastavení (místo velkého okna)
            k = str(m["policy"].get("key") or "")
            v = m["policy"].get("value")
            if k in ("web", "apps_files", "control", "ask", "publish_own", "omezit_pohyb") or k in ("blocked_apps", "default_targets"):
                import permissions
                try:
                    if k in ("blocked_apps", "default_targets"):
                        v = [x.strip() for x in re.split(r"[,;\n]", str(v or "")) if x.strip()][:40]
                    else:
                        v = bool(v)
                    pol = permissions.Policy.load(SETTINGS_PATH)
                    pol.update({k: v})
                    pol.save()
                    self.owner.emit({"settings_saved": True})
                    self.set_status("Uloženo ✓")
                except Exception:
                    report("denPolicy")
                    self.set_status("Uložení selhalo")
            self.den_send({"cmd": "settings", "values": nastaveni_vse(), "policy": self.den_policy()})
        elif m.get("action") == "uklid":
            self.owner.uklid_plochy()
        elif m.get("action") in ("ztlumit", "probudit"):   # ✕ → Ztlumit: zapnutý, ale nic nedělá a není vidět
            ztlum = m.get("action") == "ztlumit"
            try:
                w = self.owner.win
                if ztlum:
                    w.orderOut_(None)
                    if self.owner.hit is not None:
                        self.owner.hit.orderOut_(None)
                else:
                    w.orderFrontRegardless()
                    if self.owner.hit is not None:
                        self.owner.hit.orderFrontRegardless()
            except Exception:
                report("ztlumit")
            if ztlum:
                self.owner.emit({"stop": True})          # rozdělaný úkol skončí
            self.owner.emit({"ztlumit": ztlum})          # agent nepouští kola Sítí ani nic sám od sebe
            self.den_send({"cmd": "ztlumeno", "on": ztlum})
            self.den_send({"cmd": "spider", "visible": not ztlum})
        elif m.get("action") == "vypnout":               # ✕ → Vypnout: Tvor úplně skončí
            self.owner.request_quit(announce=True)
        elif m.get("action") == "spider":
            mb = getattr(self.owner, "_mb", None)
            if mb is not None:
                mb.toggleSpider_(None)
            self.den_send({"cmd": "spider", "visible": bool(self.owner.win.isVisible())})

    def den_policy(self):
        try:
            import permissions
            sch = permissions.Policy.load(SETTINGS_PATH).schema_cs()
            out = {f["key"]: f["value"] for f in sch.get("fields", [])}
            out["hard"] = " ".join(sch.get("hard_rules") or [])
            return out
        except Exception:
            report("denPolicyRead")
            return {}

    def den_open(self, url):
        """A link / source chip / finding clicked in the den: open it in the owner's default browser."""
        url = safe_url(url)
        if not url:
            return
        try:
            u = NSURL.URLWithString_(url)
            if u is not None:
                AK.NSWorkspace.sharedWorkspace().openURL_(u)
        except Exception:
            report("denOpen")


def _zahrej_satnu():
    try:
        time.sleep(4.0)                                # až po startu, ať nebrzdí první snímky
        for k in locker.skin_list():
            locker.thumb_ops(k["id"])
    except Exception:
        pass


class LockerPanel:
    """The skin locker ("Šatna", locker.py + locker.html) in its own WKWebView window.

    The page draws; this side runs a private preview creature (locker.Stage) and sends it one frame per
    ~1/30 s while the window is on screen.  Equipping a skin swaps the painter of the real creature at once
    and remembers the choice (locker.save_skin).  Without WebKit there is no locker (the menu item stays)."""

    FPS = 30.0
    W, H, MIN_W, MIN_H = 600.0, 520.0, 460.0, 420.0

    def __init__(self, overlay):
        import WebKit
        import locker
        if not locker.LOCKER_HTML:
            raise RuntimeError("locker.html chybí")
        self.ov = overlay
        self.lk = locker
        self.stage = locker.Stage(overlay.skin)
        self.ready = False
        self._last = 0.0
        self._inflight = 0.0
        self._errors = 0
        self._track = True
        Bridge, WebView = den_classes(WebKit)
        cfg = WebKit.WKWebViewConfiguration.alloc().init()
        ucc = cfg.userContentController()
        self.bridge = Bridge.alloc().initWithOwner_(self)
        ucc.addScriptMessageHandler_name_(self.bridge, "locker")
        self.ucc = ucc
        scr = NSScreen.screens()[0].visibleFrame()
        w, h = min(self.W, scr.size.width - 40.0), min(self.H, scr.size.height - 60.0)
        win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(scr.origin.x + (scr.size.width - w) / 2, scr.origin.y + (scr.size.height - h) / 2, w, h),
            NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | STYLE_RESIZABLE | STYLE_FULL_CONTENT,
            NSBackingStoreBuffered, False)
        win.setReleasedWhenClosed_(False)
        win.setTitle_("Šatna")
        for fn, arg in ((win.setTitlebarAppearsTransparent_, True), (win.setTitleVisibility_, TITLE_HIDDEN),
                        (win.setBackgroundColor_, rgba(DEN_BG)), (win.setContentMinSize_, (self.MIN_W, self.MIN_H))):
            try:
                fn(arg)
            except Exception:
                report("lockerChrome")
        web = WebView.alloc().initWithFrame_configuration_(NSMakeRect(0, 0, w, h), cfg)
        web.setAutoresizingMask_(VIEW_W_SIZABLE | VIEW_H_SIZABLE)
        web.setNavigationDelegate_(self.bridge)
        try:
            web.setValue_forKey_(False, "drawsBackground")
        except Exception:
            pass
        win.setContentView_(web)
        self.win, self.web = win, web
        web.loadHTMLString_baseURL_(locker.LOCKER_HTML, None)

    def show(self):
        try:
            self.ov.app.activateIgnoringOtherApps_(True)
        except Exception:
            pass
        self.win.makeKeyAndOrderFront_(None)

    def close(self):
        self.win.orderOut_(None)
        self.stage.mouse = None

    def visible(self):
        try:
            if not self.win.isVisible():
                return False
            return bool(self.win.occlusionState() & OCCLUSION_VISIBLE)
        except Exception:
            return bool(self.win.isVisible())

    def send(self, m, track=False):
        js = "window.locker&&window.locker.handle(%s)" % json.dumps(m, separators=(",", ":"))
        if track and self._track:
            def done(_result, _error):
                self._inflight = 0.0
            try:
                self._inflight = time.perf_counter()
                self.web.evaluateJavaScript_completionHandler_(js, done)
                return
            except Exception:                   # no block bridging: send without backpressure from now on
                self._inflight = 0.0
                self._track = False
                report("lockerTrack")
        try:
            self.web.evaluateJavaScript_completionHandler_(js, None)
        except Exception:
            self._errors += 1
            if self._errors <= 3:
                report("lockerSend")

    def tick(self, now):
        """From the overlay's 60 fps loop: one stage frame per 1/FPS s, only while the window shows."""
        if not self.ready or now - self._last < 1.0 / self.FPS - 0.004:
            return
        if self._inflight and now - self._inflight < 0.5:
            return                              # the page has not drawn the last frame yet: skip, never pile up
        if not self.visible():
            self._last = now
            return
        dt = min(0.1, now - self._last) if self._last else 1.0 / self.FPS
        self._last = now
        ops, cam = self.stage.frame(dt)
        self.send({"cmd": "frame", "id": self.stage.skin, "ops": ops, "cam": cam}, track=True)

    # --- page -> host (the DenBridge calls these two) --------------------------------------------
    def den_message(self, body):
        if isinstance(body, str):
            try:
                body = json.loads(body)
            except ValueError:
                return
        m = plain(body)
        if not isinstance(m, dict):
            return
        try:
            u = self.web.URL()
            if u is not None and str(u.scheme() or "").lower() in ("http", "https", "file", "ftp", "data", "blob"):
                return                          # only our own page may talk to us
        except Exception:
            pass
        if m.get("ready"):
            self.ready = True
            self.send(self.lk.init_msg(self.ov.skin))
            self.stage.set_skin(self.ov.skin)
        elif "preview" in m:
            if self.lk.valid(m.get("preview")):
                self.stage.set_skin(str(m["preview"]).strip().lower())
        elif "equip" in m:
            name = m.get("equip")
            if self.lk.valid(name):
                self.ov.set_skin(str(name).strip().lower(), save=True)
                self.send({"cmd": "equipped", "id": self.ov.skin})
        elif "mouse" in m:
            p = m.get("mouse")
            if isinstance(p, (list, tuple)) and len(p) == 2:
                try:
                    self.stage.mouse = (float(p[0]), float(p[1]))
                except (TypeError, ValueError):
                    self.stage.mouse = None
            else:
                self.stage.mouse = None
        elif m.get("close"):
            self.close()

    def den_fail(self, why):
        sys.stderr.write("[overlay] šatna: %s\n" % why)
        sys.stderr.flush()
        self.ready = False
        try:
            self.web.loadHTMLString_baseURL_(self.lk.LOCKER_HTML, None)     # start over with a clean page
        except Exception:
            report("lockerReload")


def make_panel(owner):
    """The den, unless SPIDER_DEN=0 asks for the plain native panel (DenPanel falls back to it by itself)."""
    if str(os.getenv("SPIDER_DEN", "1")).strip().lower() in ("0", "false", "no", "off"):
        return Panel(owner)
    return DenPanel(owner)


# ================================================================ app =====
# ============================================================ ikona v horní liště (menu bar)
TORCKA_FILE = os.getenv("TVOR_TORCKA") or "/tmp/tvor-torcka.json"
_CG = None


_KURZOR = {"skryty": False, "fn": None}
MYS_SAM_PO = float(os.getenv("TVOR_MYS_SAM_PO", "10") or 0)   # s bez pohybu majitelovy myši → Tvor si ji vezme sám


def _kurzor_skryj(skryt):
    """Systémový kurzor schovat (Tvor ťuká packou, ne majitelovou myší) / zase ukázat.
    SetsCursorInBackground = jde to i když Tvor není aktivní aplikace.  Skrytí platí jen pro tenhle proces:
    když Tvor spadne, macOS kurzor sám vrátí."""
    skryt = bool(skryt)
    if _KURZOR["skryty"] == skryt:
        return True
    try:
        if _KURZOR["fn"] is None:
            import ctypes
            import ctypes.util
            cg = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreGraphics") or ctypes.util.find_library("ApplicationServices"))
            cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))
            cg._CGSDefaultConnection.restype = ctypes.c_int
            cg.CGSSetConnectionProperty.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
            cg.CGMainDisplayID.restype = ctypes.c_uint32
            cg.CGDisplayHideCursor.argtypes = [ctypes.c_uint32]
            cg.CGDisplayShowCursor.argtypes = [ctypes.c_uint32]
            cg.CGDisplayHideCursor.restype = cg.CGDisplayShowCursor.restype = ctypes.c_int32
            cg.CGSSetConnectionProperty.restype = ctypes.c_int32
            cf.CFStringCreateWithCString.restype = ctypes.c_void_p
            cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
            key = cf.CFStringCreateWithCString(None, b"SetsCursorInBackground", 0x08000100)
            ano = ctypes.c_void_p.in_dll(cf, "kCFBooleanTrue").value
            cid = cg._CGSDefaultConnection()
            _kurzor_log("SetsCursorInBackground err=%s cid=%s" % (cg.CGSSetConnectionProperty(cid, cid, key, ano), cid))
            _KURZOR["fn"] = (cg.CGDisplayHideCursor, cg.CGDisplayShowCursor, cg.CGMainDisplayID)
        hide, show, disp = _KURZOR["fn"]
        err = (hide if skryt else show)(disp())
        _KURZOR["skryty"] = skryt
        _kurzor_log("%s err=%s" % ("schovat" if skryt else "ukázat", err))
        return True
    except Exception as e:
        _kurzor_log("CHYBA %s: %r" % ("schovat" if skryt else "ukázat", e))
        return False


def _kurzor_log(t):
    try:
        with open("/tmp/tvor-kurzor.log", "a") as f:
            f.write("%s %s\n" % (time.strftime("%H:%M:%S"), t))
    except OSError:
        pass


def _post_mouse_move(x, y):
    """Posune skutečný kurzor událostí „pohyb myši“ (ne warp: ten na 0,25 s zablokuje majitelovu myš)."""
    global _CG
    try:
        if _CG is None:
            import ctypes
            import ctypes.util
            cg = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreGraphics") or ctypes.util.find_library("ApplicationServices"))

            class P(ctypes.Structure):
                _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]
            cg.CGEventCreateMouseEvent.restype = ctypes.c_void_p
            cg.CGEventCreateMouseEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, P, ctypes.c_uint32]
            cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
            cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))
            cf.CFRelease.argtypes = [ctypes.c_void_p]
            _CG = (cg, cf, P)
        cg, cf, P = _CG
        ev = cg.CGEventCreateMouseEvent(None, 5, P(x, y), 0)      # kCGEventMouseMoved
        if not ev:
            return False
        cg.CGEventPost(0, ev)                                       # kCGHIDEventTap
        cf.CFRelease(ev)
        return True
    except Exception:
        return False


def nastaveni_bool(klic, vychozi=True):
    try:
        import uklid
        return bool(uklid.nacti().get(klic, vychozi))
    except Exception:
        return vychozi


def nastaveni_uloz(klic, hodnota):
    try:
        import uklid
        d = uklid.nacti()
        d[klic] = hodnota
        with open(uklid.NASTAVENI, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except Exception:
        report("nastaveni")


NASTAVENI_KLICE = {"uklid_po_startu": False, "drzi_kurzor": True, "packa": True, "chyta_vyber": False, "pruhledny": True,
                   "mys_po_kliku": True, "aktualizace": True}


def je_admin():
    """Vývojářský režim (Uč se apod.): TVOR_ADMIN=1 nebo "admin": true v nastaveni.json. Zákazník ho nemá."""
    return str(os.getenv("TVOR_ADMIN", "")).strip() in ("1", "true", "yes") or nastaveni_bool("admin", False)


def nastaveni_vse():
    d = {k: nastaveni_bool(k, v) for k, v in NASTAVENI_KLICE.items()}
    d["admin"] = je_admin()
    return d


def drzi_kurzor():
    try:
        import uklid
        return bool(uklid.nacti().get("drzi_kurzor", True))
    except Exception:
        return True


MENUBAR = os.getenv("TVOR_MENUBAR", "1" if os.getenv("TVOR_APP") else "0") == "1"


class MenuBarController(NSObject):
    """Tvor v horní liště: klik na pavouka → malé menu (úkol, Uč se, Zastavit, Doupě, Ukončit).
    Doupě (velké okno) je pak schované a ukáže se jen na požádání nebo s výsledkem."""

    def initWithOwner_(self, owner):
        self = objc.super(MenuBarController, self).init()
        if self is None:
            return None
        self.owner = owner
        return self

    # --- akce menu ---
    def submitField_(self, sender):
        try:
            task = str(sender.stringValue() or "").strip()
            p = self.owner.panel
            if task and p is not None and not p.busy:
                sender.setStringValue_("")
                self.owner.menubar_menu().cancelTracking()
                p.submit_task(task)
        except Exception:
            report("menubar.submit")

    def learn_(self, sender):
        try:
            p = self.owner.panel
            if p is not None and not p.busy:
                p.submit_task("uč se")
        except Exception:
            report("menubar.learn")

    def stop_(self, sender):
        try:
            if self.owner.panel is not None:
                self.owner.panel.panel_stop()
        except Exception:
            report("menubar.stop")

    def toggleDen_(self, sender):
        try:
            w = self.owner.panel.win
            if w.isVisible():
                w.orderOut_(None)
            else:
                self.owner.panel.show()
        except Exception:
            report("menubar.den")

    def toggleSpider_(self, sender):
        try:
            w = self.owner.win
            if w.isVisible():
                w.orderOut_(None)
                if self.owner.hit is not None:
                    self.owner.hit.orderOut_(None)
            else:
                w.orderFrontRegardless()
                if self.owner.hit is not None:
                    self.owner.hit.orderFrontRegardless()
        except Exception:
            report("menubar.spider")

    def quit_(self, sender):
        self.owner.request_quit(announce=True)

    def uklid_(self, sender):
        self.owner.uklid_plochy()

    def toggleSocial_(self, sender):
        """Sociální sítě zapnout (hned jedno kolo) / vypnout – stejně jako na kartě SÍTĚ v Doupěti."""
        try:
            p = self.owner.panel
            on = bool((getattr(p, "social", None) or {}).get("on")) if p is not None else False
            self.owner.emit({"social": {"action": "stop" if on else "start"}})
            if on and p is not None and p.busy and (getattr(p, "social", None) or {}).get("running"):
                p.panel_stop()
        except Exception:
            report("menubar.social")

    def toggleTorcka_(self, sender):
        try:
            import uklid
            d = uklid.nacti()
            d["drzi_kurzor"] = not d.get("drzi_kurzor", True)
            with open(uklid.NASTAVENI, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            self.owner.menubar_refresh()
        except Exception:
            report("menubar.torcka")

    def toggleUklid_(self, sender):
        try:
            import uklid
            uklid.nastav(not uklid.zapnuto())
            self.owner.menubar_refresh()
        except Exception:
            report("menubar.uklid")

    def openWindow_(self, sender):
        try:
            self.owner.okno_otevri()
        except Exception:
            report("menubar.okno")

    def quickTask_(self, sender):
        try:
            self.owner.menubar_show(True)
        except Exception:
            report("menubar.ukol")

    def clicked_(self, sender):
        """Klik na pavouka v liště = malé menu s hlavními volbami (všechno ostatní je ve velkém okně Tvora)."""
        try:
            self.owner.menubar_popup_menu()
        except Exception:
            report("menubar.click")

    def resignedKey_(self, note):
        try:
            self.owner.menubar_resigned()
        except Exception:
            report("menubar.resign")

    # --- NSMenuDelegate: stav těsně před otevřením ---
    def menuNeedsUpdate_(self, menu):
        try:
            self.owner.menubar_refresh()
        except Exception:
            report("menubar.update")


def _menubar_image():
    """Ikona do lišty: šablona (černobílá, macOS ji sám přebarví pro světlou i tmavou lištu)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "menubar.png")
    img = AK.NSImage.alloc().initWithContentsOfFile_(path) if os.path.exists(path) else None
    if img is None:
        return None
    img.setSize_((18.0, 18.0))
    img.setTemplate_(True)
    return img


# ------------------------------------------------------------------------------------- klon (černobíle)
KLON_STAVY = {"start": "vylézá", "premysli": "přemýšlí", "ceka": "čeká na myš", "ruce": "klikám", "hotovo": "hotovo",
              "chyba": "chyba", "konec": "zastaveno", "prihlasit": "přihlas se", "prihlasuje": "přihlašuje se"}
_SIPKA = ((0.0, 0.0), (0.0, 18.0), (4.6, 14.0), (7.8, 21.0), (10.6, 19.8), (7.5, 13.2), (13.0, 13.2))
_BILA, _CERNA = (1.0, 1.0, 1.0, 1.0), (0.0, 0.0, 0.0, 1.0)
ULOVEK_S = 7.0          # jak dlouho visí štítek s hotovou věcí („◎ vytáhl jsem: …“) u okna klona
ULOVKU = 4              # nejvýš tolik štítků nad sebou


def klon_bidlo(klon, s=1.0):
    """Kde klon sedí: na horní hraně svého okna, vpravo (nepřekáží v obsahu)."""
    r = (klon or {}).get("rect")
    if not r or len(r) < 4:
        return None
    return (r[0] + r[2] * 0.82, r[1] + r[3] + 26.0 * s)      # pod oknem: nahoře jsou karty a tlačítka Chromu


def _ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def klon_kurzor_poloha(k, now):
    if not k:
        return None
    t = (now - k["t0"]) * 1000.0 / k["ms"]
    e = _ease(t)
    return (k["x0"] + (k["x1"] - k["x0"]) * e, k["y0"] + (k["y1"] - k["y0"]) * e)


def klon_kurzor_bezi(k, now):
    return bool(k) and (now - k["t0"]) * 1000.0 < k["ms"] + 450.0


def klon_kurzor_box(k, now, s=1.0):
    p = klon_kurzor_poloha(k, now)
    if not p:
        return None
    return (p[0] - 22.0 * s, p[1] - 22.0 * s, p[0] + 30.0 * s, p[1] + 34.0 * s)


def klon_ulovky_ops(klon, now, s=1.0):
    """Živý přísun úlovků: každá hotová věc klona přijede zprava jako štítek do pravého dolního rohu jeho okna,
    nejnovější dole (bílý), starší nad ním (černé), po ULOVEK_S zmizí.  Černobíle."""
    r = klon.get("rect")
    if not r or len(r) != 4:
        return []
    x, y, w, h = r
    zive = [u for u in (klon.get("ulovky") or ()) if 0.0 <= now - u["t"] < ULOVEK_S][-ULOVKU:]
    ops = []
    ch, sirka_znaku = 22.0 * s, 6.6 * s
    max_w = max(80.0 * s, w - 24.0 * s)
    for i, u in enumerate(reversed(zive)):
        age = now - u["t"]
        text = str(u.get("text") or "")
        maxc = int((max_w - 22.0 * s) / sirka_znaku)
        if len(text) > maxc:
            text = text[:max(1, maxc - 1)] + "…"
        cw = min(max_w, len(text) * sirka_znaku + 22.0 * s)
        jed = 1.0 - (1.0 - min(1.0, age / 0.3)) ** 3                 # přijede zprava (0,3 s)
        a = 1.0 if age < ULOVEK_S - 1.0 else max(0.0, ULOVEK_S - age)
        cx = x + w - 12.0 * s - cw + (1.0 - jed) * 70.0 * s
        cy = y + h - 14.0 * s - (i + 1) * (ch + 5.0 * s)
        if cy < y + 4.0 * s:
            break
        novy = i == 0
        bg = (1.0, 1.0, 1.0, 0.97 * a) if novy else (0.0, 0.0, 0.0, 0.88 * a)
        fg = (0.0, 0.0, 0.0, a) if novy else (1.0, 1.0, 1.0, a)
        box = [(cx, cy), (cx + cw, cy), (cx + cw, cy + ch), (cx, cy + ch)]
        ops.append(("poly", box, bg))
        ops.append(("line", box + [box[0]], 1.0 * s, (1.0, 1.0, 1.0, 0.9 * a) if not novy else (0.0, 0.0, 0.0, 0.5 * a)))
        ops.append(("text", cx + cw / 2.0, cy + ch / 2.0, 11.0 * s, text, fg))
    return ops


def klon_ops(klon, kurzor, now, s=1.0):
    """Rámeček okna klona, jmenovka nad ním a jeho kurzor – černobíle, nic barevného."""
    ops = []
    r = klon.get("rect")
    stav = klon.get("stav") or "premysli"
    aktivni = stav == "ruce" or (now - float(klon.get("aktivni") or -9.0)) < 1.5
    text = klon.get("text") or KLON_STAVY.get(stav, stav)
    if aktivni and stav in ("premysli", "ruce"):
        text = KLON_STAVY["ruce"]
    if r and len(r) == 4:
        x, y, w, h = r
        # jen rohy (okna klonů se na úzké ploše překrývají – celý rámeček by dělal čáry přes cizí okna)
        c = min(22.0 * s, w / 4.0, h / 4.0)
        rohy = ([(x, y + c), (x, y), (x + c, y)], [(x + w - c, y), (x + w, y), (x + w, y + c)],
                [(x + w, y + h - c), (x + w, y + h), (x + w - c, y + h)], [(x + c, y + h), (x, y + h), (x, y + h - c)])
        for roh in rohy:
            ops.append(("line", roh, 3.0 * s, (0.0, 0.0, 0.0, 0.35)))
            ops.append(("line", roh, (2.0 if aktivni else 1.4) * s, (1.0, 1.0, 1.0, 0.95 if aktivni else 0.7)))
        label = "%s · %s" % (klon.get("name") or "KLON", text)
        tw = (len(label) * 6.4 + 18.0) * s
        th = 19.0 * s
        ty = y - th - 3.0 * s if y - th - 3.0 * s > 26.0 * s else y + 4.0 * s
        bg, fg = (_BILA, _CERNA) if aktivni else ((0.0, 0.0, 0.0, 0.9), _BILA)
        ops.append(("poly", [(x, ty), (x + tw, ty), (x + tw, ty + th), (x, ty + th)], bg))
        ops.append(("line", [(x, ty), (x + tw, ty), (x + tw, ty + th), (x, ty + th), (x, ty)], 1.0 * s,
                    (1.0, 1.0, 1.0, 0.9)))
        ops.append(("text", x + tw / 2.0, ty + th / 2.0, 11.0 * s, label, fg))
    p = klon_kurzor_poloha(kurzor, now)
    if p:
        kx, ky = p
        pts = [(kx + a * s * 1.1, ky + b * s * 1.1) for a, b in _SIPKA]
        ops.append(("poly", pts, _BILA))
        ops.append(("line", pts + [pts[0]], 1.3 * s, _CERNA))
        dt = now - kurzor["t0"] - kurzor["ms"] / 1000.0
        if kurzor.get("akce") == "click" and 0.0 <= dt < 0.4:     # klik: kroužek kolem špičky
            ops.append(("ring", kx, ky, (6.0 + 26.0 * dt) * s, 1.5 * s, (1.0, 1.0, 1.0, 1.0 - dt / 0.4)))
            ops.append(("ring", kx, ky, (7.5 + 26.0 * dt) * s, 1.0 * s, (0.0, 0.0, 0.0, 0.6 * (1.0 - dt / 0.4))))
    ops.extend(klon_ulovky_ops(klon, now, s))
    return ops


class Overlay:
    def __init__(self, demo=False, panel=True, klon=None):
        self.app = NSApplication.sharedApplication()
        self.klon = klon                     # klon Tvora: {"name", "rect"} – jmenovka, rámeček okna, vlastní kurzor
        self._kurzor = None
        self._klon_dirty = True
        # Accessory = no Dock icon / menu bar.  SPIDER_DOCK=1 -> a normal app (escape hatch, if a Mac
        # ever refuses keyboard focus to the panel of an Accessory process)
        self.app.setActivationPolicy_(getattr(AK, "NSApplicationActivationPolicyRegular", 0)
                                      if os.getenv("SPIDER_DOCK") == "1" else NSApplicationActivationPolicyAccessory)
        primary = NSScreen.screens()[0].frame()          # global coords are based on the primary screen
        self.sw, self.sh = float(primary.size.width), float(primary.size.height)
        try:
            size = float(os.getenv("SPIDER_SIZE", "1.15") or 1.15)
        except ValueError:
            size = 1.15
        self.s = sc.clamp(size, 0.3, 3.0)
        self.demo = demo
        self.inq = queue.Queue()
        self.quitting = False
        self.want_quit = False
        self._announce_quit = False

        # creature layer: ONE static, click-through window covering the whole primary screen.
        # It never moves or resizes (a window that follows the creature jumps for a frame on every
        # move and can end up offset from where we think it is) - only the dirty rect is redrawn.
        self.ww, self.wh = self.sw, self.sh
        self._dirty = None                    # last invalidated rect (x0, y0, x1, y1), screen coords
        self._scr_check = 0.0
        win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, self.sw, self.sh), NSWindowStyleMaskBorderless, NSBackingStoreBuffered, False)
        win.setOpaque_(False)
        win.setBackgroundColor_(NSColor.clearColor())
        win.setHasShadow_(False)
        win.setIgnoresMouseEvents_(True)
        win.setLevel_(NSStatusWindowLevel + 2)
        win.setCollectionBehavior_(NSWindowCollectionBehaviorCanJoinAllSpaces | NSWindowCollectionBehaviorStationary
                                   | NSWindowCollectionBehaviorFullScreenAuxiliary)
        view = CreatureView.alloc().initWithFrame_(NSMakeRect(0, 0, self.sw, self.sh))
        view.setWantsLayer_(True)
        view.setAutoresizingMask_(VIEW_W_SIZABLE | VIEW_H_SIZABLE)
        view._org = (0.0, 0.0)
        view._bounds_scr = (0.0, 0.0, self.sw, self.sh)
        win.setContentView_(view)
        self.win, self.view = win, view
        try:
            win.setFrame_display_(NSMakeRect(0, 0, self.sw, self.sh), False)   # exactly the primary screen
        except Exception:
            report("frame")

        self.panel = make_panel(self) if panel else None
        if self.panel:
            try:
                self.app.setMainMenu_(build_main_menu(self.panel.ctrl))
            except Exception:
                report("menu")
        self._focus_at = [0.05, 0.6] if self.panel else []   # s after start: (re)activate + focus the panel
        self.status_item = self._mb_menu = None
        if self.panel and MENUBAR:
            try:
                self.make_menubar()
                self._focus_at = []                    # Doupě se neotevírá samo – Tvor čeká v liště
                self.panel.win.orderOut_(None)
                import uklid
                tichy = "/tmp/tvor-bez-uklidu"         # restart kvůli aktualizaci: majitelova okna nechat být
                if os.path.exists(tichy):
                    try:
                        os.remove(tichy)
                    except OSError:
                        pass
                elif uklid.zapnuto():
                    self.uklid_plochy(delay=2.5, zeptat=True)   # po startu jen NABÍDNE úklid, vybereš si sám
            except Exception:
                report("menubar")
                self.status_item = None
        self._t0 = time.perf_counter()
        try:     # dokud Tvor běží, Mac neusne a monitor nezhasne (caffeinate skončí sám s overlayem)
            if nastaveni_bool("nezhasinat", True) and not self.klon:     # klony: drží to hlavní Tvor
                # ... a ještě 2 min po konci: restart Tvora tak nenechá mezeru, ve které by displej zhasl a Mac se zamkl
                subprocess.Popen(["/bin/sh", "-c", "/usr/bin/caffeinate -d -i -w %d; /usr/bin/caffeinate -d -i -t 120"
                                  % os.getpid()], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
        except Exception:
            report("caffeinate")
        self.sim = sc.SpiderSim(self.sw, self.sh, size=self.s, mode="rest" if (self.panel or self.klon) else "follow")
        if self.klon:                                  # klon sleze shora ke svému oknu a sedne si na jeho hranu
            p = klon_bidlo(self.klon, self.s)
            if p:
                self.sim.x, self.sim.y = p[0], -60.0 * self.s
                self.sim.set_perch(*p)
        self.skin = locker.load_skin()                 # the locker's choice, else SPIDER_SKIN, else the spider
        if klon is None:                               # Šatna: náhledy všech skinů spočítat předem na pozadí
            threading.Thread(target=_zahrej_satnu, daemon=True).start()   # (první otevření pak nezamrzne)
        self.paint = skins.painter(self.skin)          # look only: the sim is the same for every skin
        self.locker = None                             # the skin locker window (created on first use)
        if self.panel:
            pr = self.panel.perch(self.sh, self.s)
            if pr:
                self.sim.x, self.sim.y = pr
                self.sim.set_perch(*pr)
                self.sim.curl = 1.0
                self.sim.reset_legs()
        self.runner = sc.ScriptRunner(sc.demo_script(self.sw, self.sh, self.s), loop=True) if demo else None
        self.hit = self._hit_at = None           # clickable spot on the creature (SPIDER_CLICK=0 turns it off)
        if self.panel and os.getenv("SPIDER_CLICK", "1") != "0":
            try:
                self.make_hit()
            except Exception:
                report("makeHit")
                self.hit = None

        self.invalidate(self.sim.geometry())
        win.orderFrontRegardless()
        try:
            creature_window = int(win.windowNumber())
        except Exception:
            creature_window = None
        # pid + creature window number: desktop.py cuts the creature out of screenshots / hit-tests and
        # treats every other own window (panel, dialogs) as untouchable "own UI"
        self.emit({"ready": True, "screen": [self.sw, self.sh], "panel": bool(self.panel), "size": self.s,
                   "protocol": 2, "pid": os.getpid(), "creature_window": creature_window})
        if not demo:
            threading.Thread(target=self.reader, daemon=True).start()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, lambda *a: setattr(self, "want_quit", True))
            except Exception:
                pass
        try:     # no App Nap / timer throttling while the overlay is in the background (acks would lag)
            import Foundation
            opts = (getattr(Foundation, "NSActivityUserInitiatedAllowingIdleSystemSleep", 0x00EFFFFF)
                    | getattr(Foundation, "NSActivityLatencyCritical", 0xFF00000000))
            self._activity = Foundation.NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
                opts, "Web Spider animation")
        except Exception:
            self._activity = None
            report("beginActivity")
        self.last = time.perf_counter()
        self.ticker = Ticker.alloc().initWithOwner_(self)
        self.timer = NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            1.0 / FPS, self.ticker, "tick:", None, True)
        try:
            self.timer.setTolerance_(0.0)
        except Exception:
            pass
        NSRunLoop.currentRunLoop().addTimer_forMode_(self.timer, NSRunLoopCommonModes)

    # --- ikona v liště ---------------------------------------------------------------------------------
    def make_menubar(self):
        """Pavouk v horní liště nahrazuje okno Doupěte: klik → Doupě vyskočí přímo pod ikonou jako bublina
        (chat, úkoly, výsledky); klik jinam → zase zmizí.  Na ploše se samo nic neotevírá."""
        bar = AK.NSStatusBar.systemStatusBar()
        item = bar.statusItemWithLength_(getattr(AK, "NSVariableStatusItemLength", -1.0))
        btn = item.button()
        img = _menubar_image()
        if img is not None:
            btn.setImage_(img)
        else:
            btn.setTitle_("🕷")
        btn.setToolTip_("Tvor – klikni a napiš, co má udělat")
        self._mb = MenuBarController.alloc().initWithOwner_(self)
        btn.setTarget_(self._mb)
        btn.setAction_("clicked:")
        btn.sendActionOn_((1 << 2) | (1 << 4))          # levé i pravé tlačítko (mouse up)
        self.status_item = item

        # malé menu na pravý klik
        menu = NSMenu.alloc().initWithTitle_("Tvor")
        menu.setAutoenablesItems_(False)
        menu.setDelegate_(self._mb)

        def add(title, sel, key=""):
            it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, sel, key)
            it.setTarget_(self._mb)
            menu.addItem_(it)
            return it

        self._mb_status = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Tvor čeká na úkol", None, "")
        self._mb_status.setEnabled_(False)
        menu.addItem_(self._mb_status)
        menu.addItem_(NSMenuItem.separatorItem())
        add("Otevřít Tvora", "openWindow:", "o")
        add("Napsat úkol…", "quickTask:", "n")
        self._mb_learn = add("Uč se", "learn:") if je_admin() else None
        self._mb_stop = add("Zastavit", "stop:")
        self._mb_spider = add("Schovat pavouka", "toggleSpider:")
        menu.addItem_(NSMenuItem.separatorItem())
        add("Ukončit Tvora", "quit:", "q")
        # ostatní volby (sítě, úklid, kurzor…) jsou v Nastavení ve velkém okně
        self._mb_social = self._mb_uklid = self._mb_torcka = None
        self._mb_menu = menu
        self._mb_field = self._mb_den = None

        # okno Doupěte → bublina pod ikonou: bez titulku, kulaté rohy, stín, schová se klikem jinam
        w = self.panel.win
        w.setStyleMask_(NSWindowStyleMaskBorderless | STYLE_RESIZABLE)
        w.setHasShadow_(True)
        w.setOpaque_(False)
        w.setBackgroundColor_(NSColor.clearColor())
        w.setMovable_(False)
        w.setLevel_(NSFloatingWindowLevel)
        cv = w.contentView()
        cv.setWantsLayer_(True)
        cv.layer().setCornerRadius_(14.0)
        cv.layer().setMasksToBounds_(True)
        self._mb_pinned_until = 0.0
        AK.NSNotificationCenter.defaultCenter().addObserver_selector_name_object_(
            self._mb, "resignedKey:", getattr(AK, "NSWindowDidResignKeyNotification", "NSWindowDidResignKeyNotification"), w)

        # klik kamkoli jinam (do Claude, Safari…) bublinu schová – i když zrovna nebyla aktivní
        def outside(ev):
            try:
                self.menubar_resigned()
            except Exception:
                report("menubar.outside")
        try:
            self._mb_monitor = AK.NSEvent.addGlobalMonitorForEventsMatchingMask_handler_((1 << 1) | (1 << 3), outside)
        except Exception:
            report("menubar.monitor")

    def _okno_styl(self, velke):
        """Doupě je buď velké okno aplikace (titulek, Dock, zůstane otevřené), nebo malá bublina pod ikonou."""
        w = self.panel.win
        if bool(getattr(self, "_velke", False)) == bool(velke) and getattr(self, "_styl_hotov", False):
            return w
        self._styl_hotov = True
        self._velke = bool(velke)
        cv = w.contentView()
        if velke:
            w.setStyleMask_(NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | STYLE_RESIZABLE
                            | getattr(AK, "NSWindowStyleMaskMiniaturizable", 1 << 2))
            w.setTitle_("Tvor")
            w.setLevel_(getattr(AK, "NSNormalWindowLevel", 0))
            w.setMovable_(True)
            w.setOpaque_(True)
            w.setBackgroundColor_(NSColor.blackColor())
            w.setMinSize_((560.0, 520.0))
            cv.setWantsLayer_(True)
            cv.layer().setCornerRadius_(0.0)
        else:
            w.setStyleMask_(NSWindowStyleMaskBorderless | STYLE_RESIZABLE)
            w.setLevel_(NSFloatingWindowLevel)
            w.setMovable_(False)
            w.setOpaque_(False)
            w.setBackgroundColor_(NSColor.clearColor())
            cv.setWantsLayer_(True)
            cv.layer().setCornerRadius_(14.0)
            cv.layer().setMasksToBounds_(True)
        w.setHasShadow_(True)
        return w

    def okno_otevri(self):
        """Velké okno Tvora (klik v Docku, „Otevřít Tvora“): všechno – úkoly, sítě, účty, nastavení."""
        w = self._okno_styl(True)
        scr = NSScreen.mainScreen().visibleFrame()
        f = getattr(self, "_okno_frame", None)
        if f is None:
            W = min(980.0, scr.size.width - 80.0)
            H = min(760.0, scr.size.height - 60.0)
            f = NSMakeRect(scr.origin.x + (scr.size.width - W) / 2.0, scr.origin.y + (scr.size.height - H) / 2.0, W, H)
        w.setFrame_display_(f, True)
        self.panel.show()

    def okno_zavri(self):
        try:
            self._okno_frame = self.panel.win.frame()
        except Exception:
            pass
        self.panel.win.orderOut_(None)

    def menubar_place(self, at=None):
        """Malé menu pod ikonou v liště (nebo u pavouka, když se na něj kliklo).  Výška podle obsahu."""
        if getattr(self, "_velke", False) and self.panel.win.isVisible():
            return                                 # velké okno: nechat, kde ho majitel má
        w = self._okno_styl(False)
        W = 330.0
        H = max(120.0, min(float(getattr(self, "_den_h", 230.0)), self.sh - 80.0))
        scr = NSScreen.mainScreen().visibleFrame()
        if at is not None:
            self._menu_at = at                     # (x, y) AppKit souřadnice: menu vedle pavouka
        at = getattr(self, "_menu_at", None)
        if at is not None:
            x = at[0] + 40.0 * self.s
            if x + W > scr.origin.x + scr.size.width - 8.0:
                x = at[0] - 40.0 * self.s - W
            top = at[1] + 60.0 * self.s
        else:
            f = self.status_item.button().window().frame()
            x = f.origin.x + f.size.width / 2.0 - W / 2.0
            top = f.origin.y - 6.0
        x = max(scr.origin.x + 8.0, min(x, scr.origin.x + scr.size.width - W - 8.0))
        top = max(scr.origin.y + H + 8.0, min(top, scr.origin.y + scr.size.height - 6.0))
        w.setFrame_display_(NSMakeRect(x, top - H, W, H), True)

    def den_height(self, h):
        try:
            self._den_h = float(h)
            if self.status_item is not None and self.panel.win.isVisible():
                self.menubar_place()
        except Exception:
            report("denHeight")

    def menubar_show(self, focus=True, at=None):
        if getattr(self, "_velke", False) and self.panel.win.isVisible():
            if focus:
                self.panel.show()                  # velké okno je otevřené: jen ho dát dopředu
            return
        if at is None:
            self._menu_at = None                   # z lišty: pod ikonou
        self.menubar_place(at)
        if focus:
            self.panel.show()
        else:
            self.panel.win.orderFrontRegardless()
            self._mb_pinned_until = time.time() + 1.0     # výsledek: nezmizet hned, i když není aktivní

    def menubar_toggle(self):
        """Klik na ikonu v liště: otevřít / druhým klikem zavřít."""
        w = self.panel.win
        if w.isVisible() or time.time() - getattr(self, "_mb_hidden_at", 0.0) < 0.4:
            w.orderOut_(None)                  # (právě ho schoval klik mimo – tenhle klik ho nemá znovu otevřít)
            self._mb_hidden_at = 0.0
        else:
            self.menubar_show(True)

    def menubar_resigned(self):
        """Klik mimo bublinu = schovat (jako u systémových ikon v liště); otázka tvora ani potvrzení ne."""
        p = self.panel
        if getattr(self, "_velke", False):
            return                                 # velké okno se klikem jinam neschovává
        if time.time() < self._mb_pinned_until or getattr(p, "asking", None) is not None:
            return
        if p.win.isVisible():
            self._mb_hidden_at = time.time()
        p.win.orderOut_(None)

    def menubar_popup_menu(self):
        self.menubar_refresh()
        self.status_item.popUpStatusItemMenu_(self._mb_menu)

    def menubar_refresh(self):
        p = self.panel
        busy = bool(p is not None and p.busy)
        status = ""
        try:
            status = str(p.status.stringValue() or "") if p is not None and hasattr(p, "status") else ""
        except Exception:
            status = ""
        self._mb_status.setTitle_(("Pracuju… " if busy else "Čekám na úkol. ") + (status[:60] if busy else ""))
        self._mb_stop.setEnabled_(busy)
        if self._mb_learn is not None:
            self._mb_learn.setEnabled_(not busy)
        self._mb_spider.setTitle_("Schovat pavouka" if self.win.isVisible() else "Ukázat pavouka")
        try:
            soc = (getattr(p, "social", None) or {}) if p is not None else {}
            self._mb_social.setState_(1 if soc.get("on") else 0)
            self._mb_social.setTitle_("Sociální sítě" + (" · dnes %s/%s" % (soc.get("dnes", 0), soc.get("limit", 10))
                                                         if soc.get("on") or soc.get("dnes") else ""))
        except Exception:
            pass
        try:
            import uklid
            self._mb_uklid.setState_(1 if uklid.zapnuto() else 0)
            self._mb_torcka.setState_(1 if drzi_kurzor() else 0)
        except Exception:
            pass

    def ack_out(self, a):
        """Potvrzení od pavouka: úklidové kroky (id uk-…) si nechá overlay, ostatní jdou agentovi."""
        aid = str(a.get("ack", "")) if isinstance(a, dict) else ""
        if aid.startswith("uk-"):
            q = getattr(self, "_uk_q", {}).get(aid)
            if q is not None:
                q.put(a)
            return
        self.emit(a)

    def _uk_cmd(self, m, until, timeout):
        """Pošle pavoukovi pohyb a počká na jeho potvrzení (until = 'tap' / 'start' / 'done')."""
        self._uk_n = getattr(self, "_uk_n", 0) + 1
        aid = "uk-%d" % self._uk_n
        if not hasattr(self, "_uk_q"):
            self._uk_q = {}
        q = self._uk_q[aid] = queue.Queue()
        self.inq.put(dict(m, id=aid))
        end = time.time() + timeout
        got = None
        while time.time() < end:
            try:
                a = q.get(timeout=max(0.01, end - time.time()))
            except queue.Empty:
                break
            if a.get("event") in (until, "done", "error", "cancel"):
                got = a
                break
        return aid, got

    def _uk_wait(self, aid, timeout):
        q = getattr(self, "_uk_q", {}).get(aid)
        end = time.time() + timeout
        while q is not None and time.time() < end:
            try:
                if q.get(timeout=max(0.01, end - time.time())).get("event") in ("done", "error", "cancel"):
                    break
            except queue.Empty:
                break
        self._uk_q.pop(aid, None)

    # --- přenášení pavouka myší ------------------------------------------------------------
    def carry_start(self, on=True):
        self._carry = bool(on)
        self._user_perch = None
        try:
            if self.sim.asleep:
                self.sim._wake(stretch=False)
        except Exception:
            pass

    def carry_drop(self, x, y):
        """Pavouk puštěný myší: zůstane, kde je.  Když přistál v okně, nabídne pomoc – nejdřív se zeptá."""
        self._carry = False
        sim = self.sim
        sim.set_hang(None, None)
        ty = self.sh - y
        self._user_perch = (float(x), float(ty) + 40.0 * self.s)
        busy = bool(self.panel is not None and (self.panel.busy or getattr(self.panel, "computer", False)))
        if busy:
            return
        self.inq.put({"cmd": "mode", "mode": "rest"})

        def look():
            try:
                import desktop as D
                info = D.MacDesktop(own_pids=(os.getpid(), os.getppid())).app_at(float(x), float(ty))
            except Exception:
                report("carry.app_at")
                return
            if not info or info.get("own"):
                return
            name = str(info.get("name") or "").strip()
            title = " ".join(str(info.get("window_title") or "").split())[:80]
            if not name or name in ("Dock", "Window Server") or (name == "Finder" and not title):
                return                              # plocha / Dock: jen si tam lehne
            self.inq.put({"cmd": "mood", "mood": "focused"})
            ans = self.uk_ask("uk-pomoc", "Mám se podívat, na čem v %s pracuješ, a poradit?" % name,
                              ["Jo, poraď", "Ne, jen tu seď"], timeout=120.0)
            if ans and ans.lower().startswith("jo"):
                okno = name + (" – " + title if title else "")
                self.inq.put({"cmd": "__task__", "task":
                              "Majitel mě položil do okna „%s“. Podívej se na obrazovku (use_computer: jen se dívej, "
                              "nic neklikej ani nepiš), co v tom okně právě dělá, a krátce navrhni 2–3 konkrétní "
                              "věci, se kterými mu můžu pomoct. Nic nedělej sám – jen navrhni a zeptej se, "
                              "co z toho chce." % okno})
        threading.Thread(target=look, daemon=True).start()

    def uk_ask(self, aid, question, options, timeout=120.0):
        """Otázka overlaye v bublině pod ikonou (možnosti = tlačítka).  Vrací text odpovědi | None."""
        if self.panel is None:
            return None
        if not hasattr(self, "_uk_replies"):
            self._uk_replies = {}
        q = queue.Queue()
        self._uk_replies[aid] = q
        self.inq.put({"cmd": "ask", "id": aid, "question": question, "options": list(options)[:4]})
        try:
            return q.get(timeout=timeout)
        except queue.Empty:
            self.inq.put({"cmd": "ask_close", "id": aid})
            return None
        finally:
            self._uk_replies.pop(aid, None)

    def uklid_plochy(self, delay=0.0, zeptat=False):
        """Viditelný úklid: pavouk ťukne na žluté tlačítko oken, které nepotřebuješ (minimalizuje je), zavře složky
        Finderu, chytí hlavní okno za titulek a odnese ho na místo, pak ho za roh roztáhne.  Plný koš:
        zeptá se.  Napřed pohyb pavouka, teprve pak změna – nic se neteleportuje."""
        if self.panel is not None and self.panel.busy:
            self.inq.put({"cmd": "status", "text": "Teď pracuju – plochu uklidím, až skončím."})
            return
        if getattr(self, "_uk_run", False):
            return

        def ease(e):
            return e * e * (3 - 2 * e)

        def tween(ms, fn):
            n = int(max(8, min(40, ms / 25.0)))       # okno se nestihne překreslit častěji – méně, ale pravidelných kroků
            t0 = time.time()
            for k in range(1, n + 1):
                fn(ease(k / float(n)))
                rest = t0 + ms / 1000.0 * k / n - time.time()
                if rest > 0:
                    time.sleep(rest)

        def run():
            self._uk_run = True
            done = {"min": 0, "close": 0, "move": 0}
            msg = None
            try:
                if delay:
                    time.sleep(delay)
                import uklid
                res, err = uklid.kroky()
                if res is None:
                    msg = err
                    return
                ax, steps, lay = res
                if zeptat:
                    # po startu nic sám nedělá: ukáže plán a zeptá se, jak (nebo jestli) uklidit
                    if not steps:
                        return
                    moves = [st for st in steps if st["op"] == "move"]
                    skryt = [st for st in steps if st["op"] != "move"]
                    if moves:
                        self.inq.put({"cmd": "plan", "dur": 20.0,
                                      "rects": [list(st["to"]) + [st.get("app", "")] for st in moves],
                                      "old": [list(st["from"]) for st in moves], "hide": len(skryt)})
                    moznosti = []
                    if moves and skryt:
                        moznosti.append("Srovnat a schovat zbytek")
                    if moves:
                        moznosti.append("Jen srovnat okna")
                    elif skryt:
                        moznosti.append("Schovat nepotřebná okna")
                    moznosti.append("Nech to být")
                    ans = self.uk_ask("uk-uklid", "Uspořádat plochu? Hologram ukazuje, kam co půjde.", moznosti,
                                      timeout=90.0) or ""
                    self.inq.put({"cmd": "plan", "dur": 0.1, "rects": [], "old": [], "hide": 0})
                    if not ans or ans.startswith("Nech"):
                        done["nechano"] = True               # bez odpovědi se nic neuklízí (a nehlásí „uklizeno“)
                        return
                    if ans.startswith("Jen srovnat"):
                        steps = moves
                if not steps:                              # už je uklizeno: pavouk to dá najevo radostí, ne textem
                    self.inq.put({"cmd": "mood", "mood": "happy"})
                    self.inq.put({"cmd": "wave", "on": True, "dur": 1.6})
                moves = [st for st in steps if st["op"] == "move"]
                if moves and not zeptat:                   # nejdřív hologram s plánem: kam co půjde
                    self.inq.put({"cmd": "plan", "dur": 2.6,
                                  "rects": [list(st["to"]) + [st.get("app", "")] for st in moves],
                                  "old": [list(st["from"]) for st in moves],
                                  "hide": len([st for st in steps if st["op"] != "move"])})
                    time.sleep(2.4)
                sys.stderr.write("[overlay] úklid: %s\n" % ", ".join("%s %s" % (st["op"], st.get("app", "")) for st in steps))
                sys.stderr.flush()
                for st in steps:
                    if self.want_quit:
                        return
                    op, w = st["op"], st["win"]
                    if op in ("min", "close"):
                        x, y = st["btn"]
                        aid, _ = self._uk_cmd({"cmd": "tap", "x": x, "y": y}, "tap", 8.0)     # pavouk doběhne a ťukne
                        if ax.stiskni(w, "AXMinimizeButton" if op == "min" else "AXCloseButton"):
                            done[op] += 1
                        self._uk_wait(aid, 3.0)
                        time.sleep(0.25)
                        continue
                    fx, fy, fw, fh = st["from"]
                    tx, ty, tw, th = st["to"]
                    dx, dy = tx - fx, ty - fy
                    if math.hypot(dx, dy) > 3:                     # chytí za titulek a odnese
                        ms = max(650.0, min(1500.0, 500.0 + math.hypot(dx, dy) * 0.8))
                        aid, a = self._uk_cmd({"cmd": "drag", "x": fx + min(fw * 0.5, 220.0), "y": fy + 12.0,
                                               "dx": dx, "dy": dy, "ms": ms}, "start", 10.0)
                        try:
                            ms = float((a or {}).get("ms", ms))
                        except (TypeError, ValueError):
                            pass
                        tween(ms, lambda e: ax.pozice(w, fx + dx * e, fy + dy * e))
                        self._uk_wait(aid, 3.0)
                    dw, dh = tw - fw, th - fh
                    if abs(dw) > 3 or abs(dh) > 3:                 # a za pravý dolní roh roztáhne
                        ms = max(550.0, min(1300.0, 450.0 + math.hypot(dw, dh) * 0.7))
                        aid, a = self._uk_cmd({"cmd": "drag", "x": tx + fw - 6.0, "y": ty + fh - 6.0,
                                               "dx": dw, "dy": dh, "ms": ms}, "start", 10.0)
                        try:
                            ms = float((a or {}).get("ms", ms))
                        except (TypeError, ValueError):
                            pass
                        tween(ms, lambda e: ax.velikost(w, fw + dw * e, fh + dh * e))
                        self._uk_wait(aid, 3.0)
                        ax.pozice(w, tx, ty)
                    r = ax.ramec(w)                                 # AX neposlechlo (Electron…)? → System Events
                    if r is None or max(abs(a - b) for a, b in zip(r, st["to"])) > 12:
                        uklid.presun_se(st.get("app", ""), st.get("idx", 1), tx, ty, tw, th)
                    done["move"] += 1
                    time.sleep(0.2)
                try:
                    self._uk_dorovnat(ax, lay, tween)
                except Exception:
                    report("uklid.dorovnat")
                k = uklid.kos()
                if k:
                    msg = self._uk_kos(ax, k, uklid)
            except Exception:
                report("uklid")
                msg = "Úklid plochy se nepovedl."
            finally:
                self._uk_run = False
                # po úklidu si pavouk lehne do svého rohu (vpravo dole), ať nesedí přes srovnaná okna
                self.inq.put({"cmd": "mode", "mode": "rest"})
                parts = []
                if done["move"]:
                    parts.append("srovnal okna")
                if done["min"]:
                    parts.append("schoval %d nepoužívaných" % done["min"])
                if done["close"]:
                    n = done["close"]
                    parts.append("zavřel %d %s" % (n, "složku" if n == 1 else "složky" if n < 5 else "složek"))
                text = ("Uklizeno: " + ", ".join(parts) + "." if parts else "Plocha je uklizená.")
                if done.get("nechano"):
                    text, msg = "Plochu jsem nechal, jak je.", ""
                self.inq.put({"cmd": "status", "text": (text + " " + msg) if msg else text})
        threading.Thread(target=run, daemon=True).start()

    def _uk_dorovnat(self, ax, lay, tween):
        """Aplikace mají minimální šířku (Claude se pod ni nezmenší) → okno vpravo by přetékalo přes okraj.
        Pavouk ho tedy přisune doleva, aby bylo celé vidět, a hlavní okno o tolik zúží."""
        if len(lay) < 2:
            return
        right = max(t[0] + t[2] for _, _, _, t in lay)
        need = 0.0
        for _, w, _, t in lay[1:]:
            r = ax.ramec(w)
            if r and r[0] + r[2] > right + 4:
                need = max(need, r[0] + r[2] - right)
        if need <= 0:
            return
        for _, w, _, t in lay[1:]:                 # pravá okna doleva (chapadlo za titulek)
            r = ax.ramec(w)
            if not r:
                continue
            nx = right - r[2]
            dx = nx - r[0]
            if abs(dx) < 3:
                continue
            ms = max(500.0, min(1100.0, 400.0 + abs(dx) * 0.9))
            aid, a = self._uk_cmd({"cmd": "drag", "x": r[0] + min(r[2] * 0.5, 220.0), "y": r[1] + 12.0,
                                   "dx": dx, "dy": 0.0, "ms": ms}, "start", 10.0)
            tween(ms, lambda e, r=r, w=w, dx=dx: ax.pozice(w, r[0] + dx * e, r[1]))
            self._uk_wait(aid, 3.0)
        _, mw, _, mt = lay[0]                      # hlavní okno za pravý roh zúžit
        r = ax.ramec(mw)
        if r:
            dw = -need
            ms = max(500.0, min(1100.0, 400.0 + need * 0.9))
            aid, a = self._uk_cmd({"cmd": "drag", "x": r[0] + r[2] - 6.0, "y": r[1] + r[3] - 6.0,
                                   "dx": dw, "dy": 0.0, "ms": ms}, "start", 10.0)
            tween(ms, lambda e: ax.velikost(mw, r[2] + dw * e, r[3]))
            self._uk_wait(aid, 3.0)

    def _uk_kos(self, ax, k, uklid):
        """Plný koš: pavouk doběhne ke Koši v Docku a zeptá se (vysypání nejde vrátit)."""
        pt = ax.kos_ikona()
        if pt:
            aid, _ = self._uk_cmd({"cmd": "walk", "x": pt[0], "y": pt[1] - 90.0}, "done", 8.0)
            self._uk_q.pop(aid, None)
        self._uk_ans = queue.Queue()
        self.inq.put({"cmd": "confirm", "id": "uk-kos", "question": "Koš je plný (%d). Vysypat?" % k})
        try:
            ok = self._uk_ans.get(timeout=90.0)
        except queue.Empty:
            self.inq.put({"cmd": "confirm_close", "id": "uk-kos"})
            return "Koš jsem nechal."
        if not ok:
            return "Koš jsem nechal."
        if pt:
            aid, _ = self._uk_cmd({"cmd": "tap", "x": pt[0], "y": pt[1]}, "tap", 8.0)
            self._uk_wait(aid, 2.0)
        return "Koš je prázdný." if uklid.vysypat_kos() else "Koš se nepodařilo vysypat."

    # --- io ---------------------------------------------------------------
    def reader(self):
        try:
            for line in sys.stdin:
                line = line.strip()
                if not line:
                    continue
                try:
                    self.inq.put(json.loads(line))
                except ValueError:
                    continue
        except Exception:
            pass
        self.inq.put({"cmd": "__eof__"})

    def emit(self, obj):
        try:     # ASCII JSON: independent of the pipe's encoding
            sys.stdout.write(json.dumps(obj) + "\n")
            sys.stdout.flush()
        except (BrokenPipeError, OSError, ValueError):
            self.want_quit = True

    def request_quit(self, announce=False):
        self._announce_quit = self._announce_quit or announce
        self.want_quit = True

    def open_locker(self):
        if self.locker is None:
            try:
                self.locker = LockerPanel(self)
            except Exception as e:                   # no pyobjc-framework-WebKit, no page…
                sys.stderr.write("[overlay] šatna nejde otevřít: %s: %s\n" % (type(e).__name__, e))
                sys.stderr.flush()
                return
        self.locker.show()

    def set_skin(self, name, save=False):
        """Put another skin on the creature at once (the sim and everything it does stay the same)."""
        if not locker.valid(name):
            return
        name = name.strip().lower()
        if name != self.skin:
            self.skin = name
            self.paint = skins.painter(name)
            self._dirty = None                       # the new look may be bigger: repaint everything once
            self.view.setNeedsDisplay_(True)
            for a in self.sim.handle({"cmd": "mood", "mood": "happy"}):
                self.emit(a)
        if save:
            try:
                locker.save_skin(name)
            except Exception:
                report("saveSkin")

    def shutdown(self):
        if self.quitting:
            return
        self.quitting = True
        if self._announce_quit:
            self.emit({"quit": True})
        try:
            self.timer.invalidate()
        except Exception:
            pass
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:
            pass
        # no NSApp.terminate_: it calls exit() from inside the timer callback; the windows disappear
        # with the process anyway
        os._exit(0)

    # --- frame ---------------------------------------------------------------
    def tick(self):
        if self.quitting:
            return
        now = time.perf_counter()
        if now - getattr(self, "_okno_chk", 0.0) > 0.4 and self.panel is not None and self.klon is None:
            self._okno_chk = now
            znacka = os.path.join(os.path.expanduser("~"), ".tvor-ukaz-doupe")
            if os.path.exists(znacka):
                try:
                    os.remove(znacka)
                    if self.status_item is not None:
                        self.okno_otevri()
                    else:
                        self.panel.show()
                except Exception:
                    report("okno.znacka")
        sim = self.sim
        # v klidu (nic nedělá, myš stojí) stačí 20 snímků/s – šetří baterii; pohyb myši ho hned probudí
        try:
            mp = AK.NSEvent.mouseLocation()
            mpt = (round(float(mp.x)), round(float(mp.y)))
        except Exception:
            mpt = None
        if mpt != getattr(self, "_idle_mp", None):
            self._idle_mp, self._idle_since = mpt, now
        calm = (sim.task is None and not sim.queue and sim.goal is None and sim.gest is None and self.inq.empty()
                and not klon_kurzor_bezi(self._kurzor, now)
                and not (self.panel is not None and self.panel.busy) and now - getattr(self, "_idle_since", now) > 2.0
                and not sim.ripples and not sim.tosses and not sim.souls and sim.gulp <= 0.0
                and sim.sel is None and not sim.thinking)
        if calm:
            self._calm_n = getattr(self, "_calm_n", 0) + 1
            if self._calm_n % 3:
                return
        else:
            self._calm_n = 0
        dt = min(sc.MAX_FRAME_DT, max(0.0, now - self.last))
        self.last = now
        sim = self.sim
        while True:
            try:
                m = self.inq.get_nowait()
            except queue.Empty:
                break
            if isinstance(m, dict) and m.get("cmd") == "__eof__":
                self.want_quit = True
                continue
            if isinstance(m, dict) and m.get("cmd") in ("klon", "kurzor"):
                try:
                    self.klon_cmd(m, now)
                except Exception:
                    report("klon")
                continue
            if isinstance(m, dict) and m.get("cmd") == "__task__":
                if self.panel and not self.panel.busy:
                    try:
                        if self.status_item is not None and not self.panel.win.isVisible():
                            self.menubar_show(focus=False)
                        self.panel.submit_task(str(m.get("task") or "")[:4000])
                    except Exception:
                        report("panel.task")
                continue
            if isinstance(m, dict) and m.get("cmd") in PANEL_CMDS:
                if self.panel:
                    try:
                        if (self.status_item is not None and m.get("cmd") in ("answer", "ask", "need_key")
                                and not self.panel.win.isVisible()):
                            self.menubar_show(focus=False)            # výsledek / otázka: bublina pod ikonou
                        self.panel.handle(m)
                    except Exception:
                        report("panel.%s" % m.get("cmd"))
                continue
            if isinstance(m, dict) and m.get("cmd") == "absorb" and (m.get("x") is None or m.get("y") is None):
                m = dict(m, x=self.sw * 0.5, y=self.sh * 0.42)      # no source given: from the middle of the screen
            if isinstance(m, dict) and m.get("cmd") == "toss" and (m.get("x") is None or m.get("y") is None):
                # a finding flies home: without a target it lands in the panel (no panel = nowhere to fly)
                try:
                    pt = self.panel.drop_point(self.sh) if self.panel else None
                except Exception:
                    report("drop_point")
                    pt = None
                if not pt:
                    continue
                m = dict(m, x=pt[0], y=pt[1])
            for a in sim.handle(m):
                self.ack_out(a)
        if self.runner:
            for c in self.runner.poll(dt):
                for a in sim.handle(c):
                    self.emit(a)
        if self._focus_at and now - self._t0 >= self._focus_at[0]:
            # activation before NSApp.run() (finishLaunching) is not reliable -> once more from the loop
            self._focus_at.pop(0)
            if not self.app.isActive() or not self.panel.win.isKeyWindow():
                try:
                    self.panel.show()
                except Exception:
                    report("focus")
        if self.panel:
            try:
                self.panel.poll(now)             # the den: no "ready" in time -> native panel
            except Exception:
                report("panel.poll")
            sim.set_perch(*(self.panel.perch(self.sh, self.s) or (None, None)))
        try:     # mouse pointer -> eyes follow it, idle creature flinches / gets curious (no acks)
            mp = AK.NSEvent.mouseLocation()          # global, bottom-left origin of the primary screen
            sim.set_cursor(float(mp.x), self.sh - float(mp.y))
            if not self.klon:                    # klon na skutečný kurzor nikdy nesahá (má svůj)
                self.torcka(float(mp.x), self.sh - float(mp.y))
        except Exception:
            report("cursor")
        acks = sim.update(dt)
        for a in acks:
            self.ack_out(a)
        if self.runner:
            self.runner.feed(acks)
        if sim.quit or self.want_quit:
            self.shutdown()
            return
        if now - self._scr_check > 2.0:
            self._scr_check = now
            self.check_screen()
            self._full_n = getattr(self, "_full_n", 0) + 1
            if self._full_n % 3 == 0:            # safety net: a full repaint every ~6 s wipes any stray pixel
                self._dirty = None
                self.view.setNeedsDisplay_(True)
        geo = sim.geometry()
        self.view._ops = self.paint(geo)
        if self.klon:
            if now - getattr(self, "_okno_t", -9.0) > 0.4:
                self._okno_t = now
                try:
                    self.klon_okno()
                except Exception:
                    report("klon_okno")
            p = klon_bidlo(self.klon, self.s)
            if p:
                sim.set_perch(*p)
            if self.klon.get("vidi", True):
                try:
                    self.view._ops = list(self.view._ops) + klon_ops(self.klon, self._kurzor, now, self.s)
                except Exception:
                    report("klon_ops")
            else:                                # okno klona zakryté / pryč: nic nekreslit (ani tvora, ani kurzor)
                self.view._ops = []
        if self.locker is not None:
            try:
                self.locker.tick(now)
            except Exception:
                report("locker.tick")
        self.view._bubble = geo["bubble"]
        self.invalidate(geo)
        if self.klon:
            self.klon_invalidate(now)
        if self.hit is not None:
            try:
                self.move_hit()
            except Exception:
                report("moveHit")
                self.hit = None

    # --- „torčka“: tvor drží kurzor v chapadle ---------------------------------------------
    def torcka(self, mx, my):
        """Při práci tvor nosí skutečný kurzor ve svém chapadle (kurzor jede s ním, kliká jím).
        Majitel sáhne na myš → tvor ji hned pustí a visí na vlákně pod kurzorem; když majitel myš
        nechá 1,5 s být, tvor ji zase převezme.  Při psaní ji pustí (píše na holografické klávesnici).
        Stav zapisuje do TORCKA_FILE, ať agent nebere tvorovo nošení kurzoru jako majitelův zásah."""
        now = time.time()
        sim = self.sim
        if not getattr(self, "_torcka_init", False):
            self._torcka_init = True
            self._warp = None
            self._warps = []
            self._user_t = 0.0
            self._last_mp = (mx, my)
            self._torcka_on = drzi_kurzor()
            self._torcka_chk = now
            self._torcka_wr = 0.0
            self._held_t = 0.0
        if now - self._torcka_chk > 2.0:
            self._torcka_chk = now
            self._torcka_on = drzi_kurzor()
        if getattr(sim, "zone", None) and now - getattr(self, "_zona_chk", 0.0) > 1.0:
            self._zona_chk = now                   # Tvorovo okno je pod majitelovým → pavouk mu na něm nesedí
            try:
                from AppKit import NSWorkspace
                fa = NSWorkspace.sharedWorkspace().frontmostApplication()
                sim.zone_pauza = str(fa.bundleIdentifier() or "") != getattr(sim, "zone_app", "com.google.Chrome")
            except Exception:
                sim.zone_pauza = False
        # majitel hýbe myší?
        if self._warp is not None:
            # posunutí se projeví o snímek později: porovnat s několika posledními body, kam ho tvor dal
            if min(math.hypot(mx - wx, my - wy) for wx, wy in self._warps) > 5.0:
                self._user_t, self._warp = now, None
        elif math.hypot(mx - self._last_mp[0], my - self._last_mp[1]) > 0.5:
            self._user_t = now
        self._last_mp = (mx, my)
        user = now - self._user_t < 1.5
        busy = bool(self.panel is not None and (self.panel.busy or getattr(self.panel, "computer", False)))
        self._mys_tick(now, user, busy)
        # majitel táhne myší (výběr textu, roztahování okna, označování): pavouk to chytí oběma chapadly
        try:
            pressed = bool(AK.NSEvent.pressedMouseButtons() & 1)
        except Exception:
            pressed = False
        if pressed and not getattr(self, "_press_at", None):
            self._press_at = (mx, my)
        elif not pressed:
            self._press_at = None
        pa = getattr(self, "_press_at", None)
        if now - getattr(self, "_vyber_chk", 0.0) > 2.0:
            self._vyber_chk = now
            self._vyber_on = nastaveni_bool("chyta_vyber", False)
            self._pruh_on = nastaveni_bool("pruhledny", True)
            self._packa_on = nastaveni_bool("packa", True)
        if (self._torcka_on and getattr(self, "_vyber_on", False) and pa and user and not busy and sim.task is None
                and math.hypot(mx - pa[0], my - pa[1]) > 14.0):
            sim.set_selection(pa[0], pa[1], mx, my)
        else:
            sim.set_selection(None)
        sim.cursor_held = self._warp is not None
        # majitel pracuje myší kolem pavouka → pavouk zprůhlední, ať nezakrývá, na co se kliká
        d = math.hypot(mx - sim.x, my - sim.y)
        near = getattr(self, "_near", False)
        near = user and (d < 300.0 * self.s if near else d < 220.0 * self.s)     # hystereze: žádné přeblikávání
        self._near = near
        goal = 0.5 if (near and getattr(self, "_pruh_on", True)) else 1.0
        cur = getattr(self, "_alpha", 1.0)
        nxt = cur + (goal - cur) * 0.12                                          # plynulé zprůhlednění
        if abs(nxt - goal) < 0.02:
            nxt = goal
        if abs(nxt - cur) > 0.004:
            self._alpha = nxt
            try:
                self.win.setAlphaValue_(nxt)
            except Exception:
                pass
        if getattr(self, "_carry", False):
            _kurzor_skryj(False)
            sim.set_selection(None)
            sim.set_hang(mx, my)               # neseš ho: visí na vlákně pod kurzorem
            return
        if not self._torcka_on:
            sim.set_hang(None, None)
            self._warp = None
            _kurzor_skryj(False)
            return
        # na kurzoru visí jen při práci (majitel mu myš vzal); v klidu za myší nechodí, leží v rohu
        sim.set_hang(None, None)               # za myší majitele nikdy nechodí (ani při práci nevisí pod kurzorem)
        drzi = busy and not user and self._mys_ok and not self._skryty()
        leg = sim.holding_leg() if drzi else None
        if drzi and getattr(self, "_majitel_kde", None) is None:
            self._majitel_kde = (mx, my)               # kde měl majitel kurzor, než si ho Tvor vzal
        if drzi and getattr(self, "_packa_on", True):
            _kurzor_skryj(True)                        # vidět je jen packa, která ťuká
        if leg is not None:
            tx, ty = float(leg.fx), float(leg.fy)
            if self._warp is None or math.hypot(tx - mx, ty - my) > 0.7:
                if _post_mouse_move(tx, ty):
                    self._warp = (tx, ty)
                    self._warps = (self._warps + [(tx, ty)])[-5:]
                    self._held_t = now
            else:
                self._held_t = now
        else:
            self._warp = None
            self._warps = []
        if not drzi:
            kde = getattr(self, "_majitel_kde", None)
            self._majitel_kde = None
            if kde is not None and not user and not busy and _KURZOR["skryty"]:
                _post_mouse_move(*kde)                 # hotovo → kurzor zpátky, kde ho majitel nechal
                self._last_mp = kde
            _kurzor_skryj(False)
        if now - self._torcka_wr > 0.2:
            self._torcka_wr = now
            try:
                with open(TORCKA_FILE, "w") as f:
                    sim = getattr(self, "sim", None)
                    json.dump({"held": self._held_t, "user": self._user_t, "mys": bool(self._mys_ok),
                               "t": now, "px": round(getattr(sim, "x", -1.0), 1),     # kde je pavouk (kontrola.py)
                               "py": round(getattr(sim, "y", -1.0), 1), "zone": getattr(sim, "zone", None)}, f)
            except OSError:
                pass

    # --- myš jen se svolením: klik na Tvora při práci → za 3 s si ji vezme; pohneš myší → pustí ji ----------
    MYS_ODPOCET = 3.0

    def mys_svol(self):
        if getattr(self, "_mys_ok", False):
            return
        self._mys_za = time.time() + self.MYS_ODPOCET
        self._mys_cislo = None
        self.inq.put({"cmd": "mood", "mood": "happy"})

    def _skryty(self):
        try:
            return not self.win.isVisible()
        except Exception:
            return False

    def _mys_tick(self, now, user, busy):
        if not hasattr(self, "_mys_ok"):
            self._mys_ok, self._mys_za, self._mys_cislo, self._mys_pref_t, self._mys_pref = False, None, None, 0.0, True
        if now - self._mys_pref_t > 1.0:
            self._mys_pref_t = now
            self._mys_pref = nastaveni_bool("mys_po_kliku", True)
            self._bez_mysi = os.path.exists("/tmp/tvor-bez-mysi")     # pracuje ve vlastním okně Chromu
        if getattr(self, "_bez_mysi", False):     # vlastní okno: majitelova myš zůstává jemu, packa jen ukazuje
            self._mys_ok, self._mys_za = False, None
            return
        try:
            skryty = not self.win.isVisible()
        except Exception:
            skryty = False
        if skryty:                                # schovaný / ztlumený Tvor na myš nikdy nesahá
            self._mys_ok, self._mys_za = False, None
            return
        if not self._mys_pref:                    # staré chování: bere si ji sám
            self._mys_ok, self._mys_za = True, None
            return
        if not busy:                              # po úkolu svolení končí
            self._mys_ok, self._mys_za, self._busy_od = False, None, None
            return
        if getattr(self, "_busy_od", None) is None:
            self._busy_od = now
        za = self._mys_za
        if za is not None and user and now - za > -self.MYS_ODPOCET + 0.6:
            self._mys_za = None                   # během odpočtu majitel sáhl na myš → nebrat
            return
        if za is not None:
            zbyva = int(math.ceil(za - now))
            if zbyva <= 0:
                self._mys_ok, self._mys_za = True, None
                self._user_t = 0.0
                self.inq.put({"cmd": "say", "text": "Beru si myš. Pohneš myší = vrátím ti ji.", "for": 2.0})
            elif zbyva != self._mys_cislo:
                self._mys_cislo = zbyva
                self.inq.put({"cmd": "say", "text": "Myš si beru za %d…" % zbyva, "for": 1.1})
            return
        if self._mys_ok and user:                 # majitel sáhl na myš: hned ji pustí a počká na další klik
            self._mys_ok = False
            self.inq.put({"cmd": "say", "text": "Pouštím myš. Až ji necháš chvíli být, pokračuju sám.", "for": 3.0})
            return
        # majitel u Macu není (myš se nehnula MYS_SAM_PO s) → Tvor si ji vezme sám, aby práce nestála;
        # pohne-li majitel myší, hned ji zase pustí (kurzor mu packa vrátí, kde byl)
        if (not self._mys_ok and MYS_SAM_PO > 0 and now - max(getattr(self, "_user_t", 0.0), getattr(self, "_busy_od", now))
                >= MYS_SAM_PO):
            self.mys_svol()

    def make_hit(self):
        """Tiny invisible, clickable window that rides on the creature's body: a click on the creature opens
        the talk bubble.  (The big creature layer itself stays click-through.)"""
        d = 2.0 * HIT_R * self.s
        win = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, d, d), NSWindowStyleMaskBorderless | STYLE_NONACTIVATING, NSBackingStoreBuffered, False)
        win.setOpaque_(False)
        win.setBackgroundColor_(NSColor.clearColor())
        win.setHasShadow_(False)
        win.setIgnoresMouseEvents_(False)
        win.setHidesOnDeactivate_(False)
        win.setReleasedWhenClosed_(False)
        win.setLevel_(NSStatusWindowLevel + 3)
        win.setCollectionBehavior_(NSWindowCollectionBehaviorCanJoinAllSpaces | NSWindowCollectionBehaviorStationary
                                   | NSWindowCollectionBehaviorFullScreenAuxiliary)
        view = HitView.alloc().initWithFrame_(NSMakeRect(0, 0, d, d))
        view._on_click = self.panel.creature_clicked
        view._on_carry = self.carry_start
        view._on_drop = self.carry_drop
        win.setContentView_(view)
        self.hit, self._hit_at = win, None
        self.move_hit()
        win.orderFrontRegardless()

    def move_hit(self):
        # při práci tvor kliká tam, kde stojí – klikací místo na jeho těle by mu klik „ukradlo“ (cookie tlačítko
        # pod pavoukem by nešlo zmáčknout), takže během úkolu je propustné
        try:                                   # Shift = „chci na pavouka“: jen tehdy ho myš chytí (i při práci/učení)
            shift = bool(AK.NSEvent.modifierFlags() & SHIFT_KEY)
        except Exception:
            shift = False
        self.sim.shift = shift
        busy = bool(getattr(self.panel, "busy", False) or getattr(self.panel, "computer", False))
        if busy and getattr(self, "_mys_pref", True) and not getattr(self, "_mys_ok", True):
            busy = False                       # Tvor čeká na svolení k myši: klik na něj = „vezmi si ji“
        if SHIFT_NA_PAVOUKA:
            busy = not shift                   # bez Shiftu je pavouk vždy propustný, klik jde tomu, co je pod ním
        # majitel táhne myší (přesouvá složku, označuje text): klikací místo na pavoukovi nesmí chytit puštění
        busy = busy or getattr(self, "_press_at", None) is not None or self.sim.sel is not None
        # tvor přišel sám pod kurzor (majitel míří na tlačítko pod ním): klik propustit, dokud myš z tvora neodjede;
        # chytá jen když majitel najede myší na tvora, ne když tvor najede pod myš
        busy = busy or self._prisel_pod_mys()
        if getattr(self, "_carry", False):
            busy = False                       # právě ho neseš: klikací místo musí zůstat pod myší
        if busy != getattr(self, "_hit_busy", None):
            self.hit.setIgnoresMouseEvents_(busy)
            self._hit_busy = busy
        velky = shift and SHIFT_NA_PAVOUKA     # se Shiftem větší terč: trefí se i do běžícího pavouka
        if velky != getattr(self, "_hit_velky", False):
            self._hit_velky, self._hit_at = velky, None
            d = 2.0 * HIT_R * self.s * (HIT_SHIFT_X if velky else 1.0)
            try:
                self.hit.setContentSize_((d, d))
                self.hit.contentView().setFrame_(NSMakeRect(0, 0, d, d))
            except Exception:
                report("hitSize")
        x, y = float(self.sim.x), float(self.sh) - float(self.sim.y)      # AppKit: origin bottom-left
        if self._hit_at is None or abs(x - self._hit_at[0]) + abs(y - self._hit_at[1]) > 3.0:
            r = HIT_R * self.s * (HIT_SHIFT_X if velky else 1.0)
            self.hit.setFrameOrigin_((x - r, y - r))
            self._hit_at = (x, y)

    def _prisel_pod_mys(self):
        """True, když se tvor posunul pod myš (ne myš na něj) – pak klik patří tomu, co je pod ním."""
        try:
            mp = AK.NSEvent.mouseLocation()
            mx, my = float(mp.x), float(self.sh) - float(mp.y)
        except Exception:
            return False
        r = HIT_R * self.s
        x, y = float(self.sim.x), float(self.sim.y)
        uvnitr = (mx - x) ** 2 + (my - y) ** 2 <= r * r
        st = getattr(self, "_pod_mys", None)
        if not uvnitr:
            self._pod_mys = None
            self._pod_last = (mx, my, x, y)
            return False
        if st is None:
            last = getattr(self, "_pod_last", None)
            # kdo se pohnul víc od posledního snímku mimo tvora: myš → majitel míří na tvora, jinak tvor přišel
            if last is None:
                st = "tvor"
            else:
                dm = abs(mx - last[0]) + abs(my - last[1])
                dt_ = abs(x - last[2]) + abs(y - last[3])
                st = "mys" if dm > dt_ else "tvor"
            self._pod_mys = st
        return st == "tvor"

    # --- klon: jmenovka, rámeček okna a vlastní kurzor -------------------------------------------------
    def klon_cmd(self, m, now):
        if not self.klon:
            return
        if m.get("cmd") == "kurzor":
            x0, y0 = klon_kurzor_poloha(self._kurzor, now) or (float(m.get("x", 0)), float(m.get("y", 0)) - 40.0)
            self._kurzor = {"x0": x0, "y0": y0, "x1": float(m.get("x", x0)), "y1": float(m.get("y", y0)),
                            "t0": now, "ms": max(60.0, min(3000.0, float(m.get("ms") or 400.0))),
                            "akce": str(m.get("akce") or "move")}
            self.klon["aktivni"] = now
            return
        if m.get("ulovek"):                       # hotová věc (komentář, lajk, sledování, úlovek) → štítek
            u = self.klon.setdefault("ulovky", [])
            u.append({"t": now, "text": " ".join(str(m["ulovek"]).split())[:90]})
            del u[:-ULOVKU]
        if m.get("skin"):                         # každý klon svého panáčka (karta KLONY), Šatnu nepřepisuje
            self.set_skin(str(m["skin"]), save=False)
        for k in ("name", "stav", "text", "prohlizec"):
            if m.get(k) is not None:
                self.klon[k] = str(m[k])[:40]
        if m.get("rect"):
            try:
                self.klon["rect"] = [float(v) for v in m["rect"]][:4]
            except (TypeError, ValueError):
                pass
        self._klon_dirty = True

    def klon_okno(self):
        """Najde skutečné okno klona (Chrome / Safari), rámeček ho sleduje; zakryté okno = klon se schová."""
        import Quartz
        import klony
        info = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements, 0) or []
        okna = []
        for d in info:
            b = d.get("kCGWindowBounds") or {}
            okna.append({"num": int(d.get("kCGWindowNumber", 0)), "owner": str(d.get("kCGWindowOwnerName", "")),
                         "pid": int(d.get("kCGWindowOwnerPID", 0)), "layer": int(d.get("kCGWindowLayer", 0)),
                         "x": float(b.get("X", 0)), "y": float(b.get("Y", 0)),
                         "w": float(b.get("Width", 0)), "h": float(b.get("Height", 0))})
        num, r, vidi = klony.okno_klona(okna, self.klon.get("prohlizec") or "chrome", self.klon.get("rect"),
                                        self.klon.get("num"), os.getpid())
        if num is not None:
            self.klon["num"] = num
            if r and [round(v) for v in r] != [round(v) for v in (self.klon.get("rect") or [])]:
                self.klon["rect"] = [float(v) for v in r]
                self._klon_dirty = True
        if bool(vidi) != bool(self.klon.get("vidi", True)):
            self.klon["vidi"] = bool(vidi)
            self._klon_dirty = True

    def klon_invalidate(self, now):
        if self._klon_dirty:                      # jmenovka / rámeček se změnily → jednou celé překreslit
            self._klon_dirty = False
            self._dirty = None
            self.view.setNeedsDisplay_(True)
            return
        box = klon_kurzor_box(self._kurzor, now, self.s)
        prev, self._kbox = getattr(self, "_kbox", None), box
        for b in (box, prev):
            if b:
                try:
                    self.view.setNeedsDisplayInRect_(NSMakeRect(b[0], b[1], b[2] - b[0], b[3] - b[1]))
                except Exception:
                    pass
        akt = self.klon.get("aktivni") or 0.0
        if akt and 1.4 < now - akt < 1.6:          # jmenovka „klikám“ → zpátky „přemýšlí“
            self._klon_dirty = True
        for u in self.klon.get("ulovky") or ():    # štítek úlovku přijíždí / mizí → překreslit
            age = now - u["t"]
            if age < 0.4 or ULOVEK_S - 1.05 < age < ULOVEK_S + 0.3:
                self._klon_dirty = True
                break

    def invalidate(self, geo):
        """Redraw only where the creature was and is (the window itself never moves)."""
        x0, y0, x1, y1 = geo["bbox"]
        pad = 28.0 * max(1.0, self.s)
        x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
        bub = geo.get("bubble")
        if bub:                                   # the bubble is laid out at draw time -> generous box
            bw = float(bub.get("max_w", 300.0)) + 40.0
            bh = float(bub.get("est_h", 120.0)) + 80.0
            x0, x1 = min(x0, bub["x"] - bw), max(x1, bub["x"] + bw)
            y0, y1 = min(y0, bub["y"] - bh), max(y1, bub["y"] + bh)
        x0, y0 = max(0.0, math.floor(x0)), max(0.0, math.floor(y0))
        x1, y1 = min(self.sw, math.ceil(x1)), min(self.sh, math.ceil(y1))
        cur = (x0, y0, x1, y1)
        prev = self._dirty
        self._dirty = cur
        if prev:
            x0, y0, x1, y1 = min(x0, prev[0]), min(y0, prev[1]), max(x1, prev[2]), max(y1, prev[3])
        if x1 <= x0 or y1 <= y0:
            return
        try:
            self.view.setNeedsDisplayInRect_(NSMakeRect(x0, y0, x1 - x0, y1 - y0))   # flipped view = screen coords
        except Exception:
            report("invalidate")
            self.view.setNeedsDisplay_(True)

    def check_screen(self):
        """Resolution / display arrangement changed -> re-cover the primary screen."""
        try:
            f = NSScreen.screens()[0].frame()
            sw, sh = float(f.size.width), float(f.size.height)
        except Exception:
            return
        if abs(sw - self.sw) < 0.5 and abs(sh - self.sh) < 0.5:
            return
        self.sw, self.sh = sw, sh
        self.ww, self.wh = sw, sh
        try:
            self.win.setFrame_display_(NSMakeRect(0, 0, sw, sh), True)
            self.view._bounds_scr = (0.0, 0.0, sw, sh)
            for attr, val in (("w", sw), ("h", sh), ("sw", sw), ("sh", sh)):
                if hasattr(self.sim, attr):
                    setattr(self.sim, attr, val)
            self._dirty = None
            self.view.setNeedsDisplay_(True)
        except Exception:
            report("screen")

    def run(self):
        self.app.run()


def main():
    for stream in (sys.stdin, sys.stdout):      # the protocol is UTF-8 JSON lines, whatever the locale
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    demo = "--demo" in sys.argv
    klon = None
    if "--klon" in sys.argv:                    # klon Tvora: bez panelu a lišty, se jmenovkou u svého okna
        i = sys.argv.index("--klon")
        klon = {"name": (sys.argv[i + 1] if i + 1 < len(sys.argv) else "KLON")[:20], "stav": "start", "text": ""}
        if "--rect" in sys.argv:
            try:
                klon["rect"] = [float(v) for v in sys.argv[sys.argv.index("--rect") + 1].split(",")][:4]
            except (ValueError, IndexError):
                pass
    ov = Overlay(demo=demo, panel="--no-panel" not in sys.argv and klon is None, klon=klon)
    ov.run()


if __name__ == "__main__":
    main()
