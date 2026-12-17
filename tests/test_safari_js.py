# JavaScript v Safari se bere za vypnutý jen při chybě, která to říká (ne po timeoutu). python3 tests/test_safari_js.py
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "agent"))
import safari as S
calls=[]
def run(script,*a):
    calls.append(1)
    if len(calls)==1: raise S.SafariError("Safari neodpovědělo včas")
    if len(calls)==2: return "2"
    raise S.SafariError("You must enable the 'Allow JavaScript from Apple Events' option in Safari's Develop menu")
sf=S.Safari(run=run, sleep=lambda t:None); sf.win=1
assert sf.js("1+1") is None and sf.js_ok is None
assert sf.js("1+1")=="2" and sf.js_ok is True
assert sf.js("1") is None and sf.js_ok is False
print("OK – 0 chyb")
