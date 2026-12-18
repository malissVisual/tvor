"""
den_ui.py - the creature's den ("doupě"): the conversation window as ONE self-contained HTML page.

overlay.py loads DEN_HTML into a WKWebView inside the launcher panel (DenPanel).  The page needs no
network at all (a Content-Security-Policy forbids every load) and every string that comes from the
web or from the model is inserted as TEXT (textContent / text nodes) - never as HTML.

host -> page   window.den.handle(msg)
    {cmd:"status",text}                    line under the title
    {cmd:"user",text}                      a task that did not come from this window (owner bubble)
    {cmd:"note",title,url,snippet[,kind]}  a finding ("found" = search hit, "read" = page it has read)
    {cmd:"ask",id,question}                the creature asks; the owner answers in the input below
    {cmd:"ask_close"[,id]}                 the question is no longer needed
    {cmd:"answer",text,sources[,kind][,dovednosti][,kontrola]}
                                           the composed answer (markdown-lite) + source chips;
                                           kind "error" / "stopped" (or a leading warning sign) = error card;
                                           dovednosti = skills list (preview / on-off / restore version),
                                           kontrola = operations interrupted by a crash, to be checked
    {cmd:"busy",on}  {cmd:"computer",on}   working / controlling the Mac (send button becomes Stop)
    {cmd:"need_key"[,error]}               API-key card
    {cmd:"queue",items,summary[,note]}     drafts waiting for the owner (approve / edit / drop)
    {cmd:"social",on,running,dnes,limit,sled,odp,ceka,cinnosti,site,dalsi,ucet,nalezu,komentaru,note,items}
                                           the SÍTĚ card: the social-network loop and what it found and wrote
    {cmd:"setup",kroky,note | close}       průvodce prvním spuštěním (překryje doupě)
    {cmd:"prace",ted,dal,kroky[,nahled]}   „Teď dělám“; nahled = živý náhled pracovního okna:
                                           {img:"data:image/jpeg;base64,…",w,h,t(ms),titul,url,bod:[x,y] v px obrázku,
                                            pozastaveno,duvod} | {konec:true}; starší než 2 s = „Pozastaveno“
    {cmd:"focus"}                          put the caret into the input
    {cmd:"ping"}                           "can you hear me?" - answered with {pong:true}

page -> host   window.webkit.messageHandlers.den.postMessage(obj)   (no host: pushed to window.__denOut)
    {ready:true}  {pong:true}  {task}  {key}  {reply:id,text}  {stop:true}  {settings:true}  {locker:true}  {open:url}
    {social:{action:"start"|"stop"|"refresh"|"snimek"[,id]}}
    {setup:{action:"krok"|"preskocit"|"hotovo"|"pozdeji"[,krok]}}   průvodce prvním spuštěním
    {log:text}

The host only trusts the den after both directions worked once: the page says {ready:true}, the host
evaluates a ping, the page answers {pong:true}.
"""

DEN_W, DEN_H = 440, 620                 # default size of the den (the window is resizable)
DEN_MIN_W, DEN_MIN_H = 340, 420
DEN_BG = (0.027, 0.035, 0.043)          # #07090b - the window behind the page (no white flash)

DEN_HTML = r"""<!DOCTYPE html>
<html lang="cs">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'nonce-doupe'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">
<title>Doupě</title>
<style>
:root{
  --ink:#07090b; --bone:#e8f1ec; --mist:#97a9a2; --dim:#64746e;
  --glow:#5dff9e; --teal:#2ec4aa; --teal-soft:#7fd9c6; --coral:#ff8f7a; --amber:#ffd27a;
  --glass:rgba(255,255,255,.045); --glass-hi:rgba(255,255,255,.08);
  --line:rgba(160,255,220,.12);
  --sans:-apple-system,BlinkMacSystemFont,"SF Pro Text",system-ui,"Inter","Segoe UI",Roboto,sans-serif;
  --round:ui-rounded,"SF Pro Rounded",-apple-system,BlinkMacSystemFont,system-ui,"Inter","Segoe UI",sans-serif;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  --ease:cubic-bezier(.2,.8,.2,1);
}
*{box-sizing:border-box}
:root{color-scheme:dark}
html,body{height:100%;margin:0;overflow:hidden}
::selection{background:rgba(93,255,158,.32);color:#fff}
body{background:var(--ink);color:var(--bone);font:14px/1.5 var(--sans);-webkit-font-smoothing:antialiased;
  overflow:hidden;cursor:default;-webkit-user-select:none;user-select:none;-webkit-text-size-adjust:100%}
[hidden]{display:none !important}
button{font:inherit;color:inherit;background:none;border:0;padding:0;margin:0;cursor:pointer;-webkit-appearance:none;appearance:none}
button:focus,[role=link]:focus{outline:2px solid rgba(93,255,158,.75);outline-offset:2px}
button:focus:not(:focus-visible),[role=link]:focus:not(:focus-visible){outline:none}

/* ---------------------------------------------------------------- the den itself */
.den{position:relative;display:flex;flex-direction:column;height:100%;min-width:0;
  background:
    linear-gradient(180deg,#07090b 0,rgba(7,9,11,0) 36px),
    radial-gradient(130% 70% at 10% -14%, rgba(46,196,170,.17), rgba(46,196,170,0) 62%),
    radial-gradient(95% 55% at 110% 106%, rgba(93,255,158,.07), rgba(93,255,158,0) 60%),
    linear-gradient(180deg,#0a0f12 0%,#07090b 46%,#060809 100%)}
/* a web in the corner, right under the spot where the creature perches on the window */
.den::before{content:"";position:absolute;top:0;right:0;width:280px;height:280px;pointer-events:none;
  background:url("data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' width='280' height='280' viewBox='0 0 280 280' fill='none' stroke='%232ec4aa' stroke-width='1'><path d='M280 0L275 262M280 0L195 248M280 0L119 206M280 0L60 143M280 0L26 63M280 0L18 5' stroke-opacity='.17'/><path d='M279 58Q271 51 261 55M261 55Q255 46 244 46M244 46Q242 35 231 32M231 32Q232 21 224 14M224 14Q228 7 222 1' stroke-opacity='0.30'/><path d='M278 108Q263 96 245 102M245 102Q234 85 214 85M214 85Q208 66 189 59M189 59Q191 39 175 26M175 26Q184 13 172 2' stroke-opacity='0.24'/><path d='M277 162Q255 144 227 153M227 153Q210 128 180 128M180 128Q173 99 144 88M144 88Q146 58 123 39M123 39Q135 19 118 3' stroke-opacity='0.18'/><path d='M276 220Q246 195 208 208M208 208Q186 174 145 173M145 173Q134 134 95 120M95 120Q98 79 67 53M67 53Q84 26 60 4' stroke-opacity='0.12'/></svg>") top right/280px 280px no-repeat;transition:opacity .6s;
  -webkit-mask-image:linear-gradient(180deg,rgba(0,0,0,0) 0,#000 34px);mask-image:linear-gradient(180deg,rgba(0,0,0,0) 0,#000 34px)}
.den.live::before{opacity:.5}
.den::after{content:"";position:absolute;top:0;left:0;right:0;bottom:0;pointer-events:none;z-index:5;
  box-shadow:inset 1px 0 0 rgba(46,196,170,.18), inset -1px 0 0 rgba(46,196,170,.18), inset 0 -1px 0 rgba(46,196,170,.18)}

/* ---------------------------------------------------------------- header */
.top{position:relative;flex:0 0 auto;display:flex;align-items:center;padding:13px 12px 12px 14px}
.top::after{content:"";position:absolute;left:14px;right:14px;bottom:0;height:1px;
  background:linear-gradient(90deg,rgba(46,196,170,0),rgba(46,196,170,.30) 16%,rgba(46,196,170,.30) 84%,rgba(46,196,170,0))}
.blob{flex:0 0 auto;width:50px;height:50px;margin-right:11px;border-radius:50%;
  background:radial-gradient(circle at 50% 54%, rgba(93,255,158,.26), rgba(46,196,170,.10) 50%, rgba(46,196,170,0) 72%)}
.blob svg{display:block;width:100%;height:100%;overflow:visible}
.blob .body{transform-origin:24px 25px;animation:breathe 4.6s ease-in-out infinite}
.blob .arm{transform-origin:24px 25px;animation:sway 5.2s ease-in-out infinite}
.blob .arm:nth-child(2n){animation-duration:6.1s;animation-direction:reverse}
.blob .arm:nth-child(3n){animation-delay:-1.7s}
.blob .eye{transform-origin:24px 24px;animation:blink 5.4s linear infinite}
.den[data-state=busy] .blob .arm,.den[data-state=computer] .blob .arm{animation-duration:1.5s}
.den[data-state=busy] .blob .body,.den[data-state=computer] .blob .body{animation-duration:1.7s}
.den[data-state=ask] .blob svg{transform:rotate(-9deg);transition:transform .35s var(--ease)}
.blob svg{transition:transform .35s var(--ease)}
.who{flex:1 1 auto;min-width:0}
.who h1{margin:0;font:600 17px/1.2 var(--round);letter-spacing:.01em;color:#f3fbf7}
.status{display:flex;align-items:center;margin:3px 0 0;min-width:0;font-size:12.5px;line-height:1.35;color:var(--mist)}
.status .dot{flex:0 0 auto;width:7px;height:7px;margin-right:7px;border-radius:50%;background:var(--teal);opacity:.75}
#statusText{min-width:0;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;word-break:break-word}
.den[data-state=busy] .status .dot{background:var(--glow);opacity:1;box-shadow:0 0 8px rgba(93,255,158,.8);animation:pulse 1.25s ease-in-out infinite}
.den[data-state=ask] .status .dot{background:var(--glow);opacity:1;box-shadow:0 0 10px rgba(93,255,158,.9);animation:pulse .8s ease-in-out infinite}
.den[data-state=key] .status .dot{background:var(--amber);opacity:1}
.den[data-state=computer] .status .dot{background:var(--amber);opacity:1;box-shadow:0 0 8px rgba(255,210,122,.8);animation:pulse 1.25s ease-in-out infinite}
.gear{flex:0 0 auto;width:34px;height:34px;margin-left:6px;border-radius:50%;color:var(--mist);
  display:flex;align-items:center;justify-content:center;transition:background .16s,color .16s,transform .3s var(--ease)}
.gear:hover{background:var(--glass-hi);color:var(--bone);transform:rotate(40deg)}
.gear svg{width:17px;height:17px}

/* ---------------------------------------------------------------- conversation */
.talk{position:relative;flex:1 1 auto;min-height:0;overflow-x:hidden;overflow-y:auto;overflow-anchor:none;overscroll-behavior:contain;padding:16px 15px 10px;
  -webkit-mask-image:linear-gradient(180deg,rgba(0,0,0,0) 0,#000 14px,#000 calc(100% - 9px),rgba(0,0,0,0) 100%);
  mask-image:linear-gradient(180deg,rgba(0,0,0,0) 0,#000 14px,#000 calc(100% - 9px),rgba(0,0,0,0) 100%)}
.feed,.empty,.working,.field,.hint{max-width:620px;margin-left:auto;margin-right:auto}
.talk::-webkit-scrollbar{width:10px}
.talk::-webkit-scrollbar-thumb{background:rgba(160,255,220,.16);border-radius:10px;border:3px solid transparent;background-clip:padding-box}
.talk::-webkit-scrollbar-thumb:hover{background:rgba(160,255,220,.30);border:3px solid transparent;background-clip:padding-box}
.feed > * + *{margin-top:12px}
.sel{-webkit-user-select:text;user-select:text;cursor:auto}

.empty{display:flex;flex-direction:column;justify-content:flex-end;min-height:100%;padding:0 2px 4px}
.empty p{margin:0 0 14px;max-width:25em;font:400 15px/1.5 var(--round);color:#cfe0d9}
.empty p b{font-weight:600;color:#f3fbf7}
.try{display:block;width:100%;text-align:left;padding:9px 13px;border-radius:13px;color:var(--mist);font-size:13.5px;line-height:1.35;
  background:var(--glass);box-shadow:inset 0 0 0 1px var(--line);transition:background .16s,color .16s,transform .16s var(--ease)}
.try + .try{margin-top:7px}
.try:hover{background:var(--glass-hi);color:var(--bone);transform:translateX(3px)}

.row-me{display:flex;justify-content:flex-end}
.me{max-width:84%;padding:9px 13px 10px;border-radius:17px 17px 5px 17px;color:#ecfff4;white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word;
  background:linear-gradient(180deg,rgba(93,255,158,.18),rgba(93,255,158,.10));box-shadow:inset 0 0 0 1px rgba(93,255,158,.28);
  animation:in-right .24s var(--ease) both}

/* findings: notes hanging on one silk thread per task */
.hoard{position:relative;padding-left:27px}
.hoard::before{content:"";position:absolute;left:8px;top:0;bottom:0;width:2px;border-radius:2px;
  background:linear-gradient(180deg,rgba(46,196,170,0),rgba(46,196,170,.55) 15px,rgba(46,196,170,.55) calc(100% - 15px),rgba(46,196,170,0))}
.hoard.tied{padding-bottom:12px}
.hoard.tied::before{background:linear-gradient(180deg,rgba(46,196,170,0),rgba(46,196,170,.55) 15px,rgba(93,255,158,.75))}
.hoard.tied + .answer{margin-top:0}
.note{position:relative;padding:8px 12px 9px;border-radius:12px;background:var(--glass);box-shadow:inset 0 0 0 1px rgba(160,255,220,.09);
  animation:in-left .3s var(--ease) both;transition:background .16s}
.hoard-list{margin-bottom:-7px}
.note{margin-bottom:7px}
.note::before{content:"";position:absolute;left:-23px;top:13px;width:10px;height:10px;border-radius:50%;
  background:#0b1114;box-shadow:inset 0 0 0 1.5px var(--teal);animation:drop .42s var(--ease) both}
.note::after{content:"";position:absolute;left:-13px;top:17px;width:13px;height:2px;border-radius:2px;background:rgba(46,196,170,.42)}
.note.read::before{background:var(--glow);box-shadow:0 0 10px rgba(93,255,158,.75)}
.note.flash::before{animation:drop .42s var(--ease) both, splash .7s ease-out}
.note[role=link]{cursor:pointer}
.note[role=link]:hover{background:var(--glass-hi)}
.note-t{font-weight:600;font-size:13.5px;line-height:1.32;color:var(--bone);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.note-h{margin-top:1px;font-size:11.5px;line-height:1.35;color:var(--teal-soft);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.note-s{margin-top:4px;font-size:12.5px;line-height:1.42;color:var(--mist);overflow:hidden;
  display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2}
.note.found .note-s{-webkit-line-clamp:1}
.hoard-more{position:relative;display:inline-block;margin:0 0 7px;padding:3px 24px 4px 11px;border-radius:999px;font-size:12px;line-height:1.4;color:var(--mist);
  box-shadow:inset 0 0 0 1px var(--line);transition:background .16s,color .16s}
.hoard-more:hover{background:var(--glass-hi);color:var(--bone)}
.hoard-more::before{content:"";position:absolute;left:-21px;top:9px;width:6px;height:6px;border-radius:50%;background:var(--teal);
  box-shadow:0 -7px 0 -1px rgba(46,196,170,.6),0 7px 0 -1px rgba(46,196,170,.6)}
.hoard-more::after{content:"";position:absolute;right:10px;top:8px;width:6px;height:6px;border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;
  transform:rotate(45deg);transition:transform .2s var(--ease)}
.hoard.open .hoard-more::after{transform:translateY(3px) rotate(225deg)}

/* the creature asks */
.ask{position:relative;max-width:90%;width:-webkit-fit-content;width:fit-content;padding:11px 14px 12px;border-radius:17px 17px 17px 5px;
  background:linear-gradient(180deg,rgba(93,255,158,.11),rgba(46,196,170,.06));box-shadow:inset 0 0 0 1px rgba(93,255,158,.22);
  animation:in-left .28s var(--ease) both;transition:opacity .3s,box-shadow .3s}
.ask.open{box-shadow:inset 0 0 0 1.5px rgba(93,255,158,.8),0 0 0 4px rgba(93,255,158,.09),0 0 28px rgba(93,255,158,.20)}
.ask-q{font:500 14.5px/1.45 var(--round);color:#f3fff8;white-space:pre-wrap;overflow-wrap:anywhere}
.ask-f{margin-top:6px;font-size:12px;line-height:1.35;color:var(--glow)}
.ask-o{display:flex;flex-wrap:wrap;gap:6px;margin-top:9px}
.ask-b{font:500 13px/1.2 var(--round);color:#f3fff8;background:rgba(93,255,158,.12);border:1px solid rgba(93,255,158,.45);
  border-radius:999px;padding:6px 12px;cursor:pointer}
.ask-b:hover{background:rgba(93,255,158,.24)}
.ask-self{background:transparent;border-style:dashed}
.ask.closed .ask-o{display:none}
.ask.closed{opacity:.55}
.ask.closed .ask-f{color:var(--mist)}

/* the answer it composed */
.answer{position:relative;padding:14px 16px 14px;border-radius:18px;
  background:linear-gradient(180deg,rgba(255,255,255,.08),rgba(255,255,255,.04));
  box-shadow:inset 0 0 0 1px rgba(160,255,220,.15),inset 0 1px 0 rgba(255,255,255,.08),0 12px 30px rgba(0,0,0,.38);
  animation:reveal .46s var(--ease) both}
.md{font-size:14px;line-height:1.56;color:#dfe9e4;overflow-wrap:anywhere}
.md > :first-child{margin-top:0}
.md > :last-child{margin-bottom:0}
.md p{margin:0 0 .72em}
.md h3{margin:1em 0 .4em;font:600 16px/1.3 var(--round);color:#f6fffa}
.md h4{margin:.9em 0 .35em;font:600 14px/1.35 var(--sans);color:#f6fffa}
.md strong{font-weight:650;color:#f6fffa}
.md em{font-style:italic}
.md ul,.md ol{margin:0 0 .72em;padding-left:1.35em}
.md li{margin:.18em 0}
.md li::marker{color:var(--teal)}
.md li > ul,.md li > ol{margin:.18em 0 0}
.md code{font:12.5px/1.4 var(--mono);padding:1px 5px;border-radius:5px;background:rgba(255,255,255,.08)}
.md pre{margin:0 0 .72em;padding:9px 11px;border-radius:10px;background:rgba(0,0,0,.35);overflow-x:auto;white-space:pre}
.md pre code{padding:0;background:none}
.md blockquote{margin:0 0 .72em;padding:1px 0 1px 11px;border-left:2px solid rgba(46,196,170,.5);color:var(--mist)}
.md hr{height:1px;margin:.9em 0;border:0;background:var(--line)}
.md .tbl{margin:0 0 .72em;overflow-x:auto}
.md table{border-collapse:collapse;font-size:13px;line-height:1.4}
.md th,.md td{padding:5px 9px;text-align:left;vertical-align:top;border-bottom:1px solid var(--line)}
.md th,.md td.nw{white-space:nowrap}
.md th{font-weight:600;color:#f6fffa}
.lnk{color:var(--glow);cursor:pointer;text-decoration:underline;text-decoration-color:rgba(93,255,158,.42);text-underline-offset:2px}
.lnk:hover{text-decoration-color:var(--glow)}
.src{display:flex;flex-wrap:wrap;align-items:center;margin:12px -3px -3px;padding-top:9px;border-top:1px solid var(--line)}
.src-l{margin:3px 5px 3px 3px;font-size:12px;color:var(--dim)}
.chip{max-width:100%;margin:3px;padding:3px 10px 4px;border-radius:999px;font-size:12px;line-height:1.35;color:#cdf8e2;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;
  background:rgba(46,196,170,.13);box-shadow:inset 0 0 0 1px rgba(46,196,170,.32);transition:background .16s,color .16s}
button.chip:hover{background:rgba(93,255,158,.20);color:#fff}
span.chip{color:var(--mist);background:var(--glass);box-shadow:inset 0 0 0 1px var(--line)}

.err{display:flex;padding:11px 13px 12px;border-radius:13px;color:#ffdcd4;background:rgba(255,120,100,.08);box-shadow:inset 0 0 0 1px rgba(255,143,122,.36);
  animation:rise .26s var(--ease) both}
.err-i{flex:0 0 auto;width:18px;height:18px;margin:1px 10px 0 0;border-radius:50%;background:var(--coral);color:#2a0d08;font:700 12px/18px var(--sans);text-align:center}
.err-t{min-width:0;white-space:pre-wrap;overflow-wrap:anywhere}
.sys{padding:1px 12px;text-align:center;font-size:12.5px;line-height:1.4;color:var(--dim);animation:rise .26s var(--ease) both}

.key{padding:14px 16px 15px;border-radius:18px;background:linear-gradient(180deg,rgba(255,210,122,.08),rgba(255,255,255,.03));
  box-shadow:inset 0 0 0 1px rgba(255,210,122,.30);animation:rise .3s var(--ease) both}
.biz{padding:14px 16px 15px;border-radius:18px;background:linear-gradient(180deg,rgba(93,255,158,.07),rgba(255,255,255,.03));
  box-shadow:inset 0 0 0 1px rgba(93,255,158,.26);animation:rise .3s var(--ease) both}
.biz-h{margin:0 0 4px;font:600 15.5px/1.3 var(--round);color:#eafff3}
.biz-p{margin:0 0 4px;font-size:13px;line-height:1.5;color:#b9c4bf}
.biz-l{display:block;margin:11px 0 5px;font-size:12px;font-weight:600;letter-spacing:.02em;color:var(--mist)}
.biz-i{display:block;width:100%;min-width:0;height:36px;padding:0 12px;border:0;outline:0;border-radius:10px;color:var(--bone);font:14px var(--sans);
  background:rgba(255,255,255,.06);box-shadow:inset 0 0 0 1px var(--line)}
.biz-i::placeholder{color:var(--dim)}
.biz-i:focus{box-shadow:inset 0 0 0 1.5px var(--glow),0 0 0 3px rgba(93,255,158,.12)}
.biz-apps{display:flex;flex-wrap:wrap;margin:0 -3px}
.biz-app{margin:3px;padding:6px 12px 7px;border-radius:999px;font-size:13px;line-height:1.3;color:#cdf8e2;background:rgba(46,196,170,.10);
  box-shadow:inset 0 0 0 1px rgba(46,196,170,.30);transition:background .16s,color .16s}
.biz-app:hover{background:rgba(93,255,158,.20);color:#fff}
.biz-app.on{color:#04240f;background:var(--glow);box-shadow:none;font-weight:600}
.biz-row{display:flex;margin-top:8px}
.biz-row .biz-i{flex:1 1 auto;width:auto}
.biz-add{flex:0 0 auto;height:36px;margin-left:8px;padding:0 13px;border-radius:10px;color:var(--bone);background:var(--glass-hi);box-shadow:inset 0 0 0 1px var(--line)}
.biz-n{margin:8px 0 0;font-size:12px;line-height:1.45;color:var(--mist)}
.biz-end{display:flex;margin-top:14px}
.biz-webbox{margin-top:6px}
.biz-webbox .biz-go{display:block;width:100%;margin-top:8px}
.biz-save{flex:0 0 auto;height:38px;margin-right:8px;padding:0 14px;border-radius:10px;color:var(--bone);background:var(--glass-hi);box-shadow:inset 0 0 0 1px var(--line)}
.biz-go{flex:1 1 auto;min-width:0;height:38px;padding:0 12px;border-radius:10px;background:var(--glow);color:#04240f;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.biz-go:active,.biz-save:active,.biz-add:active{transform:scale(.97)}
.shop:hover{transform:none}
.qbtn{position:relative}
.qbadge{position:absolute;top:-3px;right:-4px;min-width:17px;height:17px;padding:0 4px;border-radius:9px;background:var(--glow);color:#04240f;
  font:700 11px/17px var(--sans);text-align:center}
.qbadge[hidden]{display:none}
.q{padding:14px 16px 12px;border-radius:18px;background:linear-gradient(180deg,rgba(255,196,93,.07),rgba(255,255,255,.03));box-shadow:inset 0 0 0 1px var(--line)}
.q-h{margin:0 0 2px;font:600 15.5px/1.3 var(--round);color:#fff4df}
.q-s{margin:0 0 8px;font-size:12px;line-height:1.45;color:var(--mist)}
.q-e{margin:6px 0 2px;font-size:13px;color:#b9c4bf}
.q-i{margin:8px 0 0;padding:10px 11px 11px;border-radius:13px;background:rgba(255,255,255,.035);box-shadow:inset 0 0 0 1px var(--line)}
.q-m{margin:0 0 4px;font-size:12px;font-weight:600;letter-spacing:.02em;color:#ffd79a}
.q-w{margin:0 0 6px;font-size:12px;line-height:1.45;color:var(--mist)}
.q-t{display:block;box-sizing:border-box;width:100%;min-height:74px;max-height:220px;padding:8px 10px;border:0;outline:0;border-radius:9px;resize:vertical;
  color:var(--bone);font:13.5px/1.45 var(--sans);background:rgba(0,0,0,.28);box-shadow:inset 0 0 0 1px var(--line)}
.q-t:focus{box-shadow:inset 0 0 0 1.5px var(--glow)}
.q-t[readonly]{opacity:.85}
.q-a{margin:6px 0 0;font-size:12px;color:#cdf8e2;word-break:break-all}
.q-row{display:flex;margin-top:8px}
.q-ok{flex:1 1 auto;height:34px;border-radius:10px;background:var(--glow);color:#04240f;font-weight:600}
.q-no{flex:0 0 auto;height:34px;margin-left:8px;padding:0 13px;border-radius:10px;color:var(--bone);background:var(--glass-hi);box-shadow:inset 0 0 0 1px var(--line)}
.q-ok:active,.q-no:active{transform:scale(.97)}
/* dovednosti a kontrola po pádu: karta pod odpovědí (příkazy jdou zpátky jako text úkolu) */
.dv{margin-top:10px;display:flex;flex-direction:column;gap:6px}
.dv-i{padding:8px 10px;border-radius:11px;background:rgba(255,255,255,.035);box-shadow:inset 0 0 0 1px var(--line)}
.dv-i.off .dv-t{opacity:.55}
.dv-t{font-size:13px;line-height:1.4;color:var(--bone)}
.dv-m{font-size:11px;color:var(--mist);margin-top:2px}
.dv-row{display:flex;flex-wrap:wrap;gap:5px;margin-top:6px}
.dv-b{height:26px;padding:0 9px;border-radius:7px;font-size:12px;color:var(--bone);background:var(--glass-hi);box-shadow:inset 0 0 0 1px var(--line)}
.dv-b.on{background:var(--glow);color:#04240f}
.dv-b:disabled{opacity:.4}
.dv-i.pad{box-shadow:inset 0 0 0 1px rgba(255,210,122,.45)}

.key-h{margin:0 0 5px;font:600 15.5px/1.3 var(--round);color:#fff7e6}
.key-p{margin:0 0 11px;font-size:13px;line-height:1.5;color:#b9c4bf}
.key-e{margin:0 0 10px;font-size:13px;line-height:1.45;color:#ffb9ab;overflow-wrap:anywhere}
.key-row{display:flex}
.key-i{flex:1 1 auto;min-width:0;height:36px;padding:0 12px;border:0;outline:0;border-radius:10px;color:var(--bone);font:14px var(--sans);
  background:rgba(0,0,0,.36);box-shadow:inset 0 0 0 1px rgba(160,255,220,.20);-webkit-user-select:text;user-select:text}
.key-i::placeholder{color:var(--dim)}
.key-i:focus{box-shadow:inset 0 0 0 1.5px var(--glow),0 0 0 3px rgba(93,255,158,.12)}
.key-b{flex:0 0 auto;height:36px;margin-left:8px;padding:0 14px;border-radius:10px;background:var(--glow);color:#04240f;font-weight:600;transition:opacity .16s,transform .12s}
.key-b:active{transform:scale(.96)}
.key-b:disabled,.key-i:disabled{opacity:.55;cursor:default}
.key.ok{padding:9px 14px 10px;background:var(--glass);box-shadow:inset 0 0 0 1px rgba(93,255,158,.28);color:#cdf8e2;font-size:13px}

.talk > .working{display:flex;align-items:center;margin-top:13px;padding-left:5px;font-size:12.5px;color:var(--mist);animation:rise .22s var(--ease) both}
.working i{display:block;width:6px;height:6px;margin-right:5px;border-radius:50%;background:var(--glow);animation:pulse 1.2s ease-in-out infinite}
.working i:nth-child(2){animation-delay:.16s}
.working i:nth-child(3){animation-delay:.32s;margin-right:9px}

.jump{position:absolute;left:50%;bottom:74px;z-index:4;transform:translateX(-50%);padding:5px 13px 6px;border-radius:999px;font-size:12px;color:#04240f;font-weight:600;
  background:var(--glow);box-shadow:0 6px 18px rgba(0,0,0,.5);animation:rise .2s var(--ease) both}

/* ---------------------------------------------------------------- input bar */
.bar{position:relative;flex:0 0 auto;padding:6px 12px 12px}
.field{display:flex;align-items:flex-end;padding:5px 5px 5px 15px;border-radius:22px;background:rgba(255,255,255,.06);
  box-shadow:inset 0 0 0 1px rgba(160,255,220,.17),inset 0 1px 0 rgba(255,255,255,.05);transition:box-shadow .2s}
.field:focus-within{box-shadow:inset 0 0 0 1.5px rgba(93,255,158,.62),0 0 0 4px rgba(93,255,158,.08)}
.den[data-state=ask] .field{animation:beckon 1.7s ease-in-out infinite}
.field.nudge{animation:nudge .32s ease-in-out}
#input{flex:1 1 auto;min-width:0;height:34px;max-height:132px;margin:0;padding:7px 8px 7px 0;border:0;outline:0;resize:none;overflow-y:hidden;
  background:transparent;color:var(--bone);font:14px/1.45 var(--sans);-webkit-user-select:text;user-select:text;cursor:text}
#input::placeholder{color:var(--dim)}
#input:disabled{cursor:default}
.send{flex:0 0 auto;width:34px;height:34px;border-radius:50%;background:var(--glow);color:#04240f;
  display:flex;align-items:center;justify-content:center;transition:background .18s,color .18s,transform .12s}
.send svg{width:16px;height:16px}
.send .i-stop{display:none}
.send:active{transform:scale(.9)}
.send:disabled{background:rgba(255,255,255,.08);color:var(--dim);cursor:default;transform:none}
.send.stop{background:var(--coral);color:#2a0d08}
.send.stop .i-send{display:none}
.send.stop .i-stop{display:block}
.bar > .hint{margin-top:6px;padding:0 8px;font-size:11.5px;line-height:1.35;color:var(--mist)}

@keyframes in-right{from{opacity:0;transform:translate(14px,6px) scale(.98)}to{opacity:1;transform:none}}
@keyframes in-left{from{opacity:0;transform:translate(-12px,5px)}to{opacity:1;transform:none}}
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@keyframes reveal{from{opacity:0;transform:translateY(10px);-webkit-clip-path:inset(0 0 100% 0 round 18px);clip-path:inset(0 0 100% 0 round 18px)}
  to{opacity:1;transform:none;-webkit-clip-path:inset(0 0 0 0 round 18px);clip-path:inset(0 0 0 0 round 18px)}}
@keyframes pulse{0%,100%{opacity:.4;transform:scale(.82)}50%{opacity:1;transform:scale(1.15)}}
@keyframes drop{0%{transform:scale(0)}60%{transform:scale(1.55)}100%{transform:scale(1)}}
@keyframes splash{from{box-shadow:0 0 0 0 rgba(93,255,158,.6)}to{box-shadow:0 0 0 13px rgba(93,255,158,0)}}
@keyframes breathe{0%,100%{transform:scale(1)}50%{transform:scale(1.045,.965)}}
@keyframes sway{0%,100%{transform:rotate(-5deg)}50%{transform:rotate(6deg)}}
@keyframes blink{0%,95.5%,100%{transform:scaleY(1)}97.5%{transform:scaleY(.12)}}
@keyframes beckon{0%,100%{box-shadow:inset 0 0 0 1.5px rgba(93,255,158,.55),0 0 0 3px rgba(93,255,158,.06)}
  50%{box-shadow:inset 0 0 0 1.5px rgba(93,255,158,.95),0 0 0 6px rgba(93,255,158,.14)}}
@keyframes nudge{0%,100%{transform:none}25%{transform:translateX(-5px)}75%{transform:translateX(5px)}}
@media (prefers-reduced-motion: reduce){
  *,*::before,*::after{animation:none !important;transition:none !important}
}
/* ---------------------------------------------------------------- ovládací panel (místo chatu) */
.row-me{display:none !important}
.who .status{display:none}
section.live{flex:0 0 auto;margin:12px 14px 0;padding:12px 14px 13px;border-radius:15px;
  background:linear-gradient(180deg,rgba(46,196,170,.10),rgba(46,196,170,.04));box-shadow:inset 0 0 0 1px rgba(46,196,170,.20)}
.live-l{display:flex;align-items:center;font:600 10.5px/1 var(--sans);letter-spacing:.09em;text-transform:uppercase;color:var(--teal-soft)}
.live-l i{width:7px;height:7px;margin-right:7px;border-radius:50%;background:var(--teal);opacity:.7}
.den[data-state=busy] .live-l i,.den[data-state=computer] .live-l i{background:var(--glow);opacity:1;box-shadow:0 0 8px rgba(93,255,158,.8);animation:pulse 1.25s ease-in-out infinite}
.den[data-state=busy] section.live,.den[data-state=computer] section.live{box-shadow:inset 0 0 0 1px rgba(93,255,158,.30)}
.live-t{margin-top:7px;font:500 15px/1.35 var(--round);color:#f3fbf7;min-height:20px;overflow:hidden;text-overflow:ellipsis;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.actions{flex:0 0 auto;display:grid;grid-template-columns:1fr 1fr;gap:8px;padding:10px 14px 2px}
.act{display:flex;align-items:center;gap:10px;padding:11px 12px;border-radius:14px;text-align:left;
  background:var(--glass);box-shadow:inset 0 0 0 1px var(--line);font:600 13.5px/1.2 var(--round);color:var(--bone);
  transition:background .16s,transform .16s var(--ease),opacity .2s}
.act:hover{background:var(--glass-hi);transform:translateY(-1px)}
.act:active{transform:translateY(0) scale(.98)}
.act .ic{flex:0 0 auto;width:30px;height:30px;border-radius:10px;display:flex;align-items:center;justify-content:center;
  background:rgba(46,196,170,.16);color:var(--teal-soft)}
.act .ic svg{width:16px;height:16px}
.act.stop .ic{background:rgba(255,143,122,.16);color:var(--coral)}
.act:disabled{opacity:.35;cursor:default;transform:none;background:var(--glass)}
.empty{display:none !important}
section.live{margin:10px 12px 0;padding:10px 12px}
.actions{padding:8px 12px 2px;gap:6px}
.act{padding:8px 10px;font-size:12.5px}
.act .ic{width:24px;height:24px}
.top{padding:9px 10px 8px 12px}
.blob{width:36px;height:36px}
.empty::before{content:"Rychlé úkoly";display:block;margin:0 2px 8px;font:600 10.5px/1 var(--sans);letter-spacing:.09em;text-transform:uppercase;color:var(--dim)}
.presets,.prefs{flex:0 0 auto;margin:10px 12px 0}
.sec-h{margin:0 2px 6px;font:600 10.5px/1 var(--sans);letter-spacing:.09em;text-transform:uppercase;color:var(--dim)}
.chips{display:flex;flex-wrap:wrap;gap:6px}
.chip{padding:7px 11px;border-radius:999px;background:var(--glass);box-shadow:inset 0 0 0 1px var(--line);
  font:500 12.5px/1.2 var(--round);color:var(--bone);transition:background .16s,transform .16s var(--ease)}
.chip:hover{background:var(--glass-hi);transform:translateY(-1px)}
.chip:disabled{opacity:.35;transform:none}
.prefs{padding:4px 10px;border-radius:14px;background:var(--glass);box-shadow:inset 0 0 0 1px var(--line)}
.pref{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:7px 2px;font:500 12.5px/1.3 var(--round);color:var(--bone);cursor:pointer}
.pref+.pref{border-top:1px solid var(--line)}
.pref small{display:block;color:var(--dim);font-size:11px}
.sw{flex:0 0 auto;position:relative;width:34px;height:20px;border-radius:999px;background:rgba(255,255,255,.14);transition:background .18s}
.sw::after{content:"";position:absolute;top:2px;left:2px;width:16px;height:16px;border-radius:50%;background:#e9f3ef;transition:transform .18s var(--ease)}
.pref[aria-checked=true] .sw{background:var(--teal,#2ec4aa)}
.pref[aria-checked=true] .sw::after{transform:translateX(14px)}
.clr{margin-top:8px;padding:5px 10px;border-radius:999px;background:var(--glass);box-shadow:inset 0 0 0 1px var(--line);font:500 11.5px/1.2 var(--round);color:var(--bone)}

/* ---- malé rozbalovací menu: jen tlačítka, zbytek schovaný pod ikonkami ---- */
.den:not(.open-chat){height:auto}
.den:not(.open-chat) .talk,.den:not(.open-chat) .bar,.den:not(.open-chat) .jump{display:none !important}
.den:not(.open-presets) .presets,.den:not(.open-prefs) .prefs{display:none !important}
.top{padding:8px 8px 6px 10px}
.blob{width:28px;height:28px}
section.live{margin:4px 10px 0;padding:7px 10px;border-radius:12px}
.live-t{font-size:12.5px;line-height:1.35;max-height:2.7em;overflow:hidden}
.actions{grid-template-columns:repeat(4,1fr);gap:5px;padding:8px 10px 0}
.act{flex-direction:column;gap:4px;padding:7px 2px 6px;font-size:10.5px;text-align:center;justify-content:center;border-radius:12px}
.act .ic{width:26px;height:26px;border-radius:9px}
.act #spiderLbl{white-space:nowrap}
.tabs{display:flex;gap:5px;padding:7px 10px 10px}
.tab{flex:1 1 0;display:flex;align-items:center;justify-content:center;gap:5px;padding:6px 4px;border-radius:10px;
  background:transparent;box-shadow:inset 0 0 0 1px var(--line);font:600 11.5px/1 var(--round);color:var(--dim);transition:background .15s,color .15s}
.tab:hover{color:var(--bone);background:var(--glass)}
.tab[aria-expanded=true]{color:var(--bone);background:rgba(46,196,170,.16);box-shadow:inset 0 0 0 1px rgba(46,196,170,.45)}
.presets,.prefs{margin:0 10px 10px}
.clr{display:none !important}

/* hlavička: jen čistá bílá ikonka, žádné jméno ani ikonky (Ke schválení jen když něco čeká) */
.top{padding:8px 10px 2px;min-height:0}
.top .who,#shop,#gear,#skin{display:none !important}
#queue:not(:has(.qbadge:not([hidden]))){display:none !important}
.blob.mark{width:26px;height:26px;padding:4px;border-radius:9px;background:#000;box-shadow:inset 0 0 0 1px rgba(255,255,255,.18)}
.blob.mark svg{width:100%;height:100%}
.blob.mark::before,.blob.mark::after{display:none !important}
.pref.link{color:var(--bone)}
.pref.link .go{color:var(--dim);font-size:14px}

.top{position:absolute;top:6px;right:8px;padding:0;z-index:3;background:none}
section.live{display:grid;grid-template-columns:auto 1fr;column-gap:10px;align-items:center;margin-top:10px}
section.live .mark{grid-row:1 / span 2;width:30px;height:30px;padding:5px;border-radius:10px;background:#000;box-shadow:inset 0 0 0 1px rgba(255,255,255,.18)}
section.live .mark svg{width:100%;height:100%;display:block}

#skin{display:none !important}
.tab{white-space:nowrap;font-size:10.5px;gap:3px;padding:6px 2px}

.prefs2{margin-top:0}
.prefs2 .sec-h{margin:6px 2px 2px}
.pref.pin{cursor:default}
.pref.pin input{flex:1 1 auto;min-width:0;max-width:60%;padding:5px 8px;border-radius:8px;border:0;outline:0;
  background:rgba(255,255,255,.07);color:var(--bone);font:500 12px/1.2 var(--round)}
.pref.pin input:focus{box-shadow:0 0 0 1px rgba(46,196,170,.6)}
.hard{margin:2px 2px 6px;font:400 10.5px/1.35 var(--round);color:var(--dim)}
.den:not(.open-prefs) .prefs2{display:none !important}

/* ================= čistý černobílý styl: žádná pavučina, žádné zelené záře ================= */
:root{--ink:#0b0b0c;--bone:#f2f2f2;--mist:#a3a3a3;--dim:#7a7a7a;--glow:#ffffff;--teal:#ffffff;--teal-soft:#e6e6e6;
  --glass:rgba(255,255,255,.05);--glass-hi:rgba(255,255,255,.09);--line:rgba(255,255,255,.09);
  --round:-apple-system,BlinkMacSystemFont,"SF Pro Text",system-ui,sans-serif}
::selection{background:rgba(255,255,255,.25)}
.den{background:#0b0b0c !important}
.den::before{display:none !important}
.den::after{box-shadow:inset 0 0 0 1px rgba(255,255,255,.10) !important;border-radius:inherit}
button:focus{outline-color:rgba(255,255,255,.6)}
section.live{background:transparent !important;box-shadow:none !important;padding:8px 6px 4px !important;margin:6px 8px 0 !important}
.live-l{color:var(--dim) !important;letter-spacing:.06em}
.live-l i{background:#fff !important;box-shadow:none !important}
section.live .mark{background:transparent !important;box-shadow:none !important;padding:0 !important}
.act{background:rgba(255,255,255,.04) !important;box-shadow:none !important;color:var(--bone)}
.act:hover{background:rgba(255,255,255,.09) !important;transform:none}
.act .ic{background:transparent !important;color:#fff !important;width:22px;height:22px}
.act.stop .ic{color:#fff !important}
.act:disabled{opacity:.3}
.tab{box-shadow:none !important;background:transparent;color:var(--dim)}
.tab[aria-expanded=true]{background:rgba(255,255,255,.10) !important;box-shadow:none !important;color:#fff}
.chip{background:rgba(255,255,255,.05);box-shadow:none}
.prefs{background:rgba(255,255,255,.035) !important;box-shadow:none !important}
.pref+.pref{border-top-color:rgba(255,255,255,.06)}
.sw{background:rgba(255,255,255,.16)}
.pref[aria-checked=true] .sw{background:#fff !important}
.pref[aria-checked=true] .sw::after{background:#0b0b0c}
.field{box-shadow:inset 0 0 0 1px rgba(255,255,255,.14) !important;background:rgba(255,255,255,.04) !important}
.field:focus-within{box-shadow:inset 0 0 0 1px rgba(255,255,255,.35) !important}
.send{background:#fff !important;color:#000 !important}
.send:disabled{background:rgba(255,255,255,.12) !important;color:var(--dim) !important}
.ask{box-shadow:inset 0 0 0 1px rgba(255,255,255,.14) !important;background:rgba(255,255,255,.04) !important}
.ask-b{background:rgba(255,255,255,.08) !important;box-shadow:none !important;color:#fff !important}
.note::before,.note.read::before{background:#fff !important;box-shadow:none !important}
.hoard::before,.hoard.tied::before{background:rgba(255,255,255,.18) !important}

/* hacker-tool nádech: monospace popisky, ostřejší rohy, tenké linky */
.live-l,.tab,.act,.sec-h,.chip,.pref small,.hard,.live-t{font-family:var(--mono) !important}
.tab,.act,.sec-h,.live-l{text-transform:uppercase;letter-spacing:.08em}
.tab{font-size:10px !important;border-radius:6px !important}
.act{font-size:9.5px !important;border-radius:8px !important}
.live-t{font-size:12px !important;color:#d9d9d9}
.live-t::before{content:"> ";color:var(--dim)}
.chip{border-radius:6px !important;font-size:11.5px !important}
.presets .chip::before{content:"$ ";color:var(--dim)}
.prefs{border-radius:8px !important}
section.live .mark{border-radius:7px}
.sw{border-radius:4px !important;width:30px !important;height:16px !important}
.sw::after{border-radius:2px !important;width:12px !important;height:12px !important}
.pref[aria-checked=true] .sw::after{transform:translateX(14px) !important}
.field{border-radius:8px !important}
.field textarea{font-family:var(--mono) !important;font-size:12.5px !important}

.den:not(.admin) .act[data-act=learn]{display:none !important}
.den:not(.admin) .actions{grid-template-columns:repeat(3,1fr)}

/* ---- SÍTĚ: smyčka na sociálních sítích a štos toho, co našel a napsal ---- */
.actions{grid-template-columns:repeat(5,1fr) !important}
.den:not(.admin) .actions{grid-template-columns:repeat(4,1fr) !important}
.act{position:relative}
.act[aria-expanded=true]{background:rgba(255,255,255,.12) !important}
.abadge{position:absolute;top:3px;right:5px;min-width:15px;height:15px;padding:0 4px;border-radius:4px;background:#fff;color:#000;
  font:700 9.5px/15px var(--mono);letter-spacing:0;text-transform:none}
.den:not(.open-site) .site{display:none !important}
.site{margin:0 10px 10px;padding:10px 10px 8px;border-radius:8px;background:rgba(255,255,255,.035)}
.site-top{display:flex;align-items:center;gap:7px;font:600 10.5px/1.3 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:#fff}
.site-dot{width:7px;height:7px;border-radius:50%;box-shadow:inset 0 0 0 1.5px var(--dim)}
.site-dot.on{background:#fff;box-shadow:none}
.site-dot.run{background:#fff;box-shadow:0 0 0 3px rgba(255,255,255,.18);animation:sitepulse 1.1s ease-in-out infinite}
@keyframes sitepulse{50%{box-shadow:0 0 0 6px rgba(255,255,255,0)}}
.site-acc{margin-left:auto;color:var(--dim);font-weight:500;text-transform:none;letter-spacing:.02em}
.site-n{margin:6px 0 8px;font:400 11.5px/1.45 var(--mono);color:var(--mist)}
.site-go{display:block;width:100%;height:32px;border-radius:6px;background:#fff;color:#000;font:700 11px/32px var(--mono);
  letter-spacing:.08em;text-transform:uppercase}
.site-go.on{background:transparent;color:#fff;box-shadow:inset 0 0 0 1px rgba(255,255,255,.35)}
.site-go:disabled{opacity:.45}
.site-h{display:flex;justify-content:space-between;margin:12px 0 4px !important}
.site-h span+span{text-transform:none;letter-spacing:0;color:var(--dim)}
.site-l{max-height:300px;overflow-y:auto;margin:0 -4px;padding:0 4px}
.site-i{padding:7px 0 8px;border-top:1px solid rgba(255,255,255,.07)}
.site-i:first-child{border-top:0}
.site-i.new{animation:sitein .9s var(--ease)}
@keyframes sitein{0%{opacity:0;transform:translateY(-8px);background:rgba(255,255,255,.16)}100%{opacity:1;transform:none;background:transparent}}
.site-m{margin:0;font:400 10.5px/1.4 var(--mono);color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.site-k{color:#fff;font-weight:600;text-transform:uppercase;letter-spacing:.06em}
.site-i.n .site-k{color:var(--mist)}
.site-o{margin:2px 0 0;font-size:12px;line-height:1.4;color:var(--mist)}
.site-t{margin:3px 0 0;font-size:12.5px;line-height:1.45;color:#fff}
.site-a{margin:3px 0 0;font:400 10.5px/1.4 var(--mono)}
.site-a .lnk{margin-right:12px;color:var(--bone);cursor:pointer;text-decoration:underline;text-decoration-color:rgba(255,255,255,.3);text-underline-offset:2px}
.site-e{margin:4px 0 2px;font:400 11px/1.45 var(--mono);color:var(--dim)}
.site-c{display:flex;flex-wrap:wrap;align-items:center;gap:5px;margin:0 0 7px}
.site-cl{width:30px;font:500 9.5px/1.3 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--dim)}
.site-tg{padding:4px 9px 5px;border-radius:999px;background:transparent;color:var(--mist);font:500 10.5px/1.25 var(--mono);
  box-shadow:inset 0 0 0 1px rgba(255,255,255,.22);cursor:pointer;transition:background .15s,color .15s}
.site-tg:hover{color:#fff;box-shadow:inset 0 0 0 1px rgba(255,255,255,.5)}
.site-tg[aria-pressed=true]{background:#fff;color:#000;box-shadow:none}
.site-tg[aria-pressed=true]::before{content:'✓ '}
.site-c+.site-go{margin-top:9px}
.site-u{margin:2px 0 8px}
.site-u>summary{cursor:pointer;list-style:none;font:500 10px/1.4 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--mist)}
.site-u>summary::-webkit-details-marker{display:none}
.site-u>summary::before{content:'▸ '}
.site-u[open]>summary::before{content:'▾ '}
.site-u>summary span{text-transform:none;letter-spacing:0;color:var(--dim)}
.site-ur{display:flex;flex-wrap:wrap;align-items:center;gap:5px;padding:6px 0;border-top:1px solid rgba(255,255,255,.07)}
.site-ur b{width:74px;font:600 10.5px/1.3 var(--mono);color:#fff}
.site-ur .ok{flex:1;font:400 10.5px/1.3 var(--mono);color:var(--mist)}
.site-ui{flex:1 1 120px;min-width:0;box-sizing:border-box;padding:5px 8px;border:0;border-radius:6px;background:rgba(255,255,255,.08);
  color:#fff;font:400 11.5px/1.3 var(--mono);box-shadow:inset 0 0 0 1px rgba(255,255,255,.14)}
.site-ui:focus{outline:none;box-shadow:inset 0 0 0 1px rgba(255,255,255,.6)}
.site-i.v .site-k{color:#000;background:#fff;padding:0 4px;border-radius:3px}
.site-w{margin:3px 0 0;font:400 10.5px/1.4 var(--mono);color:var(--dim)}
.site-q{margin:4px 0 2px}
.site-q .site-w{margin:0 0 6px}
.site-qi{padding:8px 0 9px;border-top:1px solid rgba(255,255,255,.07)}
.site-qt{display:block;box-sizing:border-box;width:100%;min-height:54px;max-height:180px;margin:5px 0 6px;padding:7px 9px;border:0;
  outline:0;border-radius:7px;resize:vertical;background:rgba(255,255,255,.06);color:#fff;font:400 12.5px/1.45 var(--sans, inherit)}
.site-qt:focus{box-shadow:inset 0 0 0 1.5px rgba(255,255,255,.5)}
.site-qt[readonly]{opacity:.8}
.site-qr{display:flex;flex-wrap:wrap;align-items:center;gap:6px}
.site-qb{height:26px;padding:0 11px;border-radius:5px;background:#fff;color:#000;font:700 10.5px/26px var(--mono);
  letter-spacing:.06em;text-transform:uppercase;cursor:pointer}
.site-qb.o{background:transparent;color:var(--mist);box-shadow:inset 0 0 0 1px rgba(255,255,255,.3)}
.site-qb:disabled{opacity:.45}
.site-qs{font:400 10.5px/1.4 var(--mono);color:var(--dim)}
.site-qr .lnk{margin-left:auto;font:400 10.5px/1.4 var(--mono);color:var(--bone);cursor:pointer;text-decoration:underline;
  text-decoration-color:rgba(255,255,255,.3);text-underline-offset:2px}
.abadge.hot{background:#000;color:#fff;box-shadow:inset 0 0 0 1.5px #fff}

/* ---------------------------------------------------------------- průvodce prvním spuštěním (černobílý, mono) */
.pv{position:fixed;inset:0;z-index:50;display:flex;flex-direction:column;background:#0a0a0a;color:#ececec;
  font:13px/1.45 var(--mono);-webkit-user-select:none;user-select:none}
.pv-top{padding:16px 16px 10px;border-bottom:1px solid #222}
.pv-h{margin:0;font:700 12px/1.2 var(--mono);letter-spacing:.14em;text-transform:uppercase;color:#fff}
.pv-s{margin:6px 0 0;color:#8a8a8a;font-size:12px}
.pv-bar{height:3px;margin-top:10px;background:#222;border-radius:2px;overflow:hidden}
.pv-bar>i{display:block;height:100%;width:0;background:#fff;transition:width .4s var(--ease)}
.pv-l{flex:1 1 auto;overflow:auto;padding:8px 10px}
.pv-k{display:flex;align-items:flex-start;gap:8px;margin:6px 0;padding:10px 11px;border-radius:10px;background:#141414;
  box-shadow:inset 0 0 0 1px #222}
.pv-k.ok{opacity:.62}
.pv-k.cur{box-shadow:inset 0 0 0 1px #fff}
.pv-m{flex:0 0 auto;width:28px;white-space:nowrap;color:#666}
.pv-a{display:flex;gap:6px;margin-top:7px}
.pv-k.ok .pv-m{color:#fff}
.pv-k.cur .pv-m{color:#fff;animation:pvblink 1s steps(2) infinite}
@keyframes pvblink{50%{opacity:.2}}
.pv-t{flex:1 1 auto;min-width:0}
.pv-n{color:#fff;font-weight:600}
.pv-n small{margin-left:6px;color:#666;font-weight:400;font-size:11px}
.pv-d{color:#8a8a8a;font-size:11.5px}
.pv-b{flex:0 0 auto;height:28px;padding:0 11px;border-radius:7px;background:#fff;color:#000;font:600 12px var(--mono)}
.pv-b.g{background:#1e1e1e;color:#ececec;box-shadow:inset 0 0 0 1px #333}
.pv-b:disabled{opacity:.4;cursor:default}
.pv-foot{display:flex;gap:8px;padding:10px 12px 14px;border-top:1px solid #222}
.pv-go{flex:1 1 auto;height:36px;border-radius:9px;background:#fff;color:#000;font:700 13px var(--mono);letter-spacing:.04em}
.pv-go:disabled{background:#2a2a2a;color:#777}
.pv-later{flex:0 0 auto;height:36px;padding:0 14px;border-radius:9px;color:#aaa;box-shadow:inset 0 0 0 1px #333;font:12px var(--mono)}

/* ================= menu v1 (17. 12.): stav · příkazová řádka · jedno menu · jeden panel ================= */
.den{position:relative}
.actions.quick{position:absolute;top:10px;right:10px;display:flex !important;gap:4px;padding:0 !important;z-index:4}
.actions.quick .act{flex-direction:row !important;gap:5px;height:24px;padding:0 8px !important;border-radius:5px !important;
  font:600 9.5px/24px var(--mono) !important;letter-spacing:.08em;text-transform:uppercase}
.actions.quick .act .ic{width:12px !important;height:12px !important}
.actions.quick .act .ic svg{width:12px;height:12px}
.actions.quick .act.stop:not(:disabled){background:#fff !important;color:#000 !important}
.actions.quick .act.stop:not(:disabled) .ic{color:#000 !important}
.actions.quick .act.stop:disabled{display:none}
section.live{padding-right:150px !important;cursor:default}
.den.has-feed section.live{cursor:pointer}
.den .bar,.den:not(.open-chat) .bar{display:block !important;padding:6px 10px 2px !important}
.field{border-radius:6px !important;padding:3px 3px 3px 10px !important}
.field::before{content:">";align-self:center;margin-right:7px;color:var(--dim);font:600 12px/1 var(--mono)}
#input{height:30px;padding:6px 6px 6px 0;font-size:12.5px !important}
.send{width:28px !important;height:28px !important;border-radius:5px !important}
.menu{display:flex;gap:2px;padding:8px 10px 8px !important;border-bottom:1px solid rgba(255,255,255,.07)}
.menu .tab{position:relative;flex:1 1 0;padding:7px 2px !important;border-radius:5px !important;font-size:9.5px !important}
.menu .tab .abadge{top:-5px;right:-2px}
.den:not(.open-klony) .klony,.den:not(.open-ucty) .ucty{display:none !important}
.den.open-klony .site:not(.klony),.den.open-ucty .site:not(.ucty){display:none !important}
.presets,.prefs,.site{margin-top:8px !important}
.den.has-feed .presets{display:block}
.den.open-chat .presets{display:none !important}
.qa-row{display:flex;gap:5px;margin:2px 0 8px}
.qa{flex:1 1 0;height:30px;border-radius:6px !important;background:rgba(255,255,255,.06) !important;color:#fff;
  font:600 10px/30px var(--mono) !important;letter-spacing:.08em;text-transform:uppercase;padding:0 6px !important;
  display:block !important;text-align:center}
.qa:hover{background:rgba(255,255,255,.12) !important}
.qa:disabled{opacity:.35}
.qa-chat{background:#fff !important;color:#000 !important}
.uc-ob{display:flex;flex-wrap:wrap;align-items:center;gap:4px;margin:6px 0 4px}
.uc-obl{font:400 10.5px/1.4 var(--mono);color:var(--dim);margin-right:2px}
.uc-oc{padding:2px 8px;border-radius:4px;font:500 10.5px/1.5 var(--mono);color:var(--mist);box-shadow:inset 0 0 0 1px rgba(255,255,255,.18)}
.uc-oc.on{background:#fff;color:#000;box-shadow:none}
.uc-dv{display:block;font:400 10.5px/1.35 var(--mono);color:var(--dim);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.uc-de{display:flex;gap:6px;margin:0 0 6px 22px}
.uc-de input{flex:1 1 auto;min-width:0;padding:5px 8px;border-radius:6px;border:0;outline:0;background:rgba(255,255,255,.07);color:var(--bone);font:400 12px/1.3 var(--mono)}
.uc-de input:focus{box-shadow:0 0 0 1px rgba(255,255,255,.6)}
section.live .live-k,section.live .live-d{grid-column:1 / -1;margin-right:-140px}
.den.prace-on .live-t{-webkit-line-clamp:3;max-height:4.1em}
.live-k{list-style:none;margin:8px 0 0;padding:0;font:400 11px/1.45 var(--mono);color:var(--mist)}
.live-k li{position:relative;padding-left:14px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.live-k li::before{content:'✓';position:absolute;left:0;color:#fff}
.live-k[hidden],.live-d[hidden]{display:none}
.live-d{margin-top:6px;font:400 11px/1.4 var(--mono);color:var(--dim)}
.nahled{grid-column:1 / -1;margin:9px -140px 0 0;padding:0}
.nahled[hidden]{display:none}
.nh-top{display:flex;gap:8px;align-items:baseline;font:400 10.5px/1.3 var(--mono);color:var(--mist);overflow:hidden}
.nh-top b{flex:0 0 auto;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--glow)}
.nh-top span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.nh-box{position:relative;margin-top:5px;border-radius:8px;overflow:hidden;background:#000;box-shadow:inset 0 0 0 1px rgba(255,255,255,.14);line-height:0}
.nh-box img{display:block;width:100%;height:auto}
.nh-bod{position:absolute;width:16px;height:16px;margin:-8px 0 0 -8px;border-radius:50%;border:2px solid var(--glow);box-shadow:0 0 0 2px rgba(0,0,0,.55),0 0 10px rgba(93,255,158,.8);pointer-events:none}
.nh-bod[hidden],.nh-pauza[hidden]{display:none}
.nh-pauza{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;background:rgba(7,9,11,.62);font:600 13px/1.3 var(--round);letter-spacing:.04em;color:var(--amber);text-align:center;padding:8px}
.nahled.pozastaveno .nh-top b{color:var(--amber)}
.nahled.pozastaveno img{filter:grayscale(1) brightness(.7)}
.nahled figcaption{margin-top:4px;font:400 10px/1.35 var(--mono);color:var(--dim);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.den.open-site section.klony{display:block !important}
.ted-n{display:flex;gap:6px;margin:0 0 8px}
.ted-n div{flex:1;text-align:center;padding:6px 0;border-radius:6px;background:#141414;font:400 10px/1.3 var(--mono);color:var(--dim)}
.ted-n b{display:block;font:700 16px/1.2 var(--mono);color:#fff}
.ted-dop{margin-top:8px}
.ted-dop .lnk,.site-h .lnk{margin-left:auto;font:400 10.5px/1.4 var(--mono);color:var(--bone);text-decoration:underline;text-decoration-color:rgba(255,255,255,.3)}
details.pokr{margin:4px 0}
details.pokr>summary{cursor:pointer;list-style:none;padding:8px 2px;font:600 10.5px/1.2 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:var(--dim)}
details.pokr>summary::before{content:'▸ '}
details.pokr[open]>summary::before{content:'▾ '}
.presets .site-q{margin:0 0 6px}
/* ===== jednoduché Doupě: ikony, dlaždice, málo textu ===== */
.tabs.menu{order:99;margin:10px 0 0 !important;padding:0 !important;border-top:1px solid #222;border-bottom:0 !important;background:transparent !important}
.tabs.menu .tab{position:relative;display:flex !important;flex-direction:column;align-items:center;gap:3px;padding:8px 0 10px !important;
  background:transparent !important;border-radius:0 !important;color:#777 !important;font:500 10px/1.2 -apple-system,Helvetica,sans-serif !important;
  letter-spacing:0 !important;text-transform:none !important}
.tabs.menu .tab svg{width:20px;height:20px}
.tabs.menu .tab[aria-expanded=true]{color:#fff !important}
.tabs.menu .tab .abadge{position:absolute;top:2px;right:auto;left:calc(50% + 7px);min-width:16px;width:auto;height:16px;padding:0 4px;border:0 !important;border-radius:8px;background:#fff;color:#000;font:700 10px/16px -apple-system,Helvetica,sans-serif;text-align:center;box-sizing:border-box}
.tiles{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:2px 0 0}
.tile{display:flex;flex-direction:column;align-items:center;gap:7px;padding:14px 8px;border-radius:12px;background:#151515;color:#ddd;
  font:500 12px/1.2 -apple-system,Helvetica,sans-serif}
.tile svg{width:26px;height:26px;color:#fff}
.tile:hover{background:#1f1f1f}
.tile[hidden]{display:none}
.pills{display:flex;gap:8px;margin:10px 0 0}
.pill{flex:1;display:flex;align-items:center;gap:8px;padding:10px 12px;border-radius:10px;background:#151515;color:#ddd;font:500 12px/1.2 -apple-system,Helvetica,sans-serif}
.pill b{font:700 16px/1 -apple-system,Helvetica,sans-serif;color:#fff}
.pill.hot{background:#fff;color:#000}.pill.hot b{color:#000}
.presets .ted-n{display:flex;justify-content:space-around;gap:0;margin:12px 0 2px}
.presets .ted-n div{flex:0 0 auto;display:flex;align-items:center;gap:5px;background:transparent;padding:0;color:#8a8a8a}
.presets .ted-n svg{width:15px;height:15px}
.presets .ted-n b{display:inline;font:600 13px/1 -apple-system,Helvetica,sans-serif;color:#fff}
.presets .ted-dop{display:none !important}
.presets .site-q{margin:8px 0 0}
.presets .site-q.zavreno{display:none !important}
.qa[hidden]{display:none !important}
.qa{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;line-height:30px !important;padding:0 8px !important;min-width:0}
.actions.quick .act[hidden]{display:none !important}
.actions.quick .act.xx{width:28px;justify-content:center;padding:0 !important;font:600 13px/24px var(--sans) !important}
.actions.quick .act.zz{background:#fff !important;color:#000 !important}
.xmenu{position:absolute;top:30px;right:0;z-index:9;width:230px;padding:4px;border-radius:7px;background:#111;
  box-shadow:0 0 0 1px rgba(255,255,255,.18),0 10px 30px rgba(0,0,0,.6)}
.xmenu[hidden]{display:none}
.xmenu button{display:block;width:100%;text-align:left;padding:7px 9px;border-radius:5px;background:transparent;color:#fff;cursor:pointer}
.xmenu button:hover{background:rgba(255,255,255,.1)}
.xmenu b{display:block;font:700 10.5px/1.3 var(--mono);letter-spacing:.08em;text-transform:uppercase}
.xmenu small{display:block;margin-top:2px;font:400 10.5px/1.3 var(--mono);color:var(--mist)}
.den.ztlumeno section.live .live-l{color:#fff !important}
/* panely: posouvají se uvnitř, okno nepřeroste obrazovku */
.den .presets,.den .prefs,.den .site{max-height:470px;overflow-y:auto;overscroll-behavior:contain}
.den .prefs2{max-height:none}
.site-l{max-height:none !important}
/* rozbalovací skupiny */
details.grp{border-top:1px solid rgba(255,255,255,.08)}
details.grp>summary{display:flex;align-items:center;gap:8px;padding:9px 0;cursor:pointer;list-style:none;
  font:700 10.5px/1.3 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:#fff}
details.grp>summary::-webkit-details-marker{display:none}
details.grp>summary::before{content:'▸';color:var(--dim);width:10px}
details.grp[open]>summary::before{content:'▾'}
details.grp>summary .gs{margin-left:auto;font-weight:400;letter-spacing:0;text-transform:none;color:var(--dim)}
details.grp .site-ur:first-of-type{border-top:0}
.uc-dop>details>summary{padding:0}
.kl.grp{padding:0}
.kl.grp .kl-h{margin:0}
.kl.grp>summary{padding:9px 0}
.kl.grp .kl-a{text-transform:none;letter-spacing:0;font-weight:400}
.uc-dh{min-width:0;width:100%}
.uc-ds{flex:1 1 auto;min-width:0;max-width:100%}
.kl.grp .kl-b{padding:0 0 8px}
.den:not(.admin) .qa[data-act=learn]{display:none !important}
#siteC,#siteW{display:none !important}
.site-sum{margin:0 0 9px;padding:7px 9px;border-radius:6px;background:rgba(255,255,255,.05);font:500 10.5px/1.45 var(--mono);color:var(--mist);cursor:pointer}
.site-sum:hover{color:#fff;background:rgba(255,255,255,.09)}
.site-sum b{color:#fff;font-weight:600}
.site-top .site-tg.kl-all{margin-left:auto;text-transform:none;letter-spacing:0}
.kl{padding:9px 0 10px;border-top:1px solid rgba(255,255,255,.08)}
.kl:first-child{border-top:0}
.kl.off .kl-b{opacity:.4}
.kl-h{display:flex;align-items:center;gap:8px;margin-bottom:6px}
.kl-n{font:700 11px/1.3 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:#fff}
.kl-a{flex:1;min-width:0;font:400 10.5px/1.3 var(--mono);color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.kl-a.lnk{cursor:pointer;text-decoration:underline;text-decoration-color:rgba(255,255,255,.3);text-underline-offset:2px;color:var(--mist)}
.kl-sw{flex:0 0 auto}
.kl .site-c{margin:0 0 5px}
.kl .site-cl{width:52px}
.kl-sel{flex:1 1 auto;min-width:0;height:26px;padding:0 8px;border:0;border-radius:6px;background:rgba(255,255,255,.08);color:#fff;
  font:500 11px/26px var(--mono);box-shadow:inset 0 0 0 1px rgba(255,255,255,.22);cursor:pointer}
.kl-sel:focus{outline:none;box-shadow:inset 0 0 0 1px rgba(255,255,255,.6)}
.ucty .site-ur b{width:96px}
.uc-g{margin:10px 0 2px;font:600 9.5px/1.3 var(--mono);letter-spacing:.1em;text-transform:uppercase;color:var(--dim)}
.uc-g:first-child{margin-top:2px}
.ucty .site-u{margin-top:10px}
.uc-dop{margin:2px 0 10px;padding:9px 10px 6px;border-radius:7px;box-shadow:inset 0 0 0 1px rgba(255,255,255,.22)}
.uc-dh{display:flex;align-items:center;gap:8px;margin-bottom:6px}
.uc-dt{font:700 10.5px/1.3 var(--mono);letter-spacing:.08em;text-transform:uppercase;color:#fff;white-space:nowrap}
.uc-ds{height:24px;font-size:10.5px}
.uc-dn{font:600 10.5px/1 var(--mono);color:var(--mist)}
.uc-di{display:flex;align-items:center;gap:8px;padding:5px 0;border-top:1px solid rgba(255,255,255,.07);font:400 11.5px/1.35 var(--mono);color:#fff}
.uc-di i{font-style:normal;width:12px;color:var(--dim)}
.uc-di span{flex:1;min-width:0}
.uc-di.ok{color:var(--dim)}
.uc-di.ok i{color:#fff}
.den.open-klony .klony,.den.open-ucty .ucty{display:block !important}
</style>
</head>
<body>
<div id="den" class="den" data-state="idle">
  <header class="top">
    <div class="who">
      <h1>Tvor</h1>
      <p class="status"><span class="dot"></span><span id="statusText">Čekám na úkol.</span></p>
    </div>
    <button id="shop" class="gear shop" type="button" aria-label="Obchod" title="Obchod – s čím mám pracovat">
      <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
        <path d="M3.4 7.6h13.2l-.9 8.1a1.5 1.5 0 0 1-1.5 1.3H5.8a1.5 1.5 0 0 1-1.5-1.3z"/><path d="M7 7.4V6.2a3 3 0 0 1 6 0v1.2"/>
      </svg>
    </button>
    <button id="queue" class="gear shop qbtn" type="button" aria-label="Ke schválení" title="Ke schválení – co má odejít ven">
      <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
        <path d="M3 4.5h14v9H8.5L5 16.5v-3H3z"/><path d="m7.2 9 1.9 1.9 3.8-3.8"/>
      </svg>
      <span id="qbadge" class="qbadge" hidden>0</span>
    </button>
    <button id="skin" class="gear" type="button" aria-label="Šatna" title="Šatna – skiny (⌘K)">
      <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
        <path d="M10 6.2a1.9 1.9 0 1 1 1.9-1.9c0 1-.8 1.4-1.9 2.1v.9l7 5.1c.7.5.4 1.6-.5 1.6H3.5c-.9 0-1.2-1.1-.5-1.6l7-5.1"/>
      </svg>
    </button>
    <button id="gear" class="gear" type="button" aria-label="Nastavení" title="Nastavení">
      <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
        <circle cx="10" cy="10" r="2.6"/>
        <path d="M10 2.2v2.1M10 15.7v2.1M2.2 10h2.1M15.7 10h2.1M4.5 4.5 6 6M14 14l1.5 1.5M4.5 15.5 6 14M14 6l1.5-1.5"/>
      </svg>
    </button>
  </header>

  <section class="live" aria-live="polite">
    <div class="mark" aria-hidden="true">
      <svg viewBox="0 0 48 48" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-label="CLOVV">
        <path d="M17 19 10 11 3 13M16 24 7 22 2 26M17 29 9 34 6 42"/>
        <path d="M31 19 38 11 45 13M32 24 41 22 46 26M31 29 39 34 42 42"/>
        <path d="M24 14 33 24 24 34 15 24Z" fill="#fff" stroke="none"/>
        <circle cx="24" cy="24" r="4.2" fill="#000" stroke="none"/><circle cx="24" cy="24" r="1.8" fill="#fff" stroke="none"/>
      </svg>
    </div>

    <div class="live-l"><i></i><span id="liveL">Připraven</span></div>
    <div class="live-t" id="liveT">Čekám na úkol.</div>
    <ul class="live-k" id="liveK" hidden></ul>
    <div class="live-d" id="liveD" hidden></div>
    <figure id="nahled" class="nahled" hidden aria-label="Živý náhled okna, ve kterém Tvor pracuje">
      <div class="nh-top"><b id="nhStav">Živě</b><span id="nhTitul"></span></div>
      <div class="nh-box"><img id="nhImg" alt="Živý náhled pracovního okna"><i id="nhBod" class="nh-bod" title="poslední kontakt" hidden></i><div id="nhPauza" class="nh-pauza" hidden>Pozastaveno</div></div>
      <figcaption><span id="nhUrl"></span> · <time id="nhCas"></time></figcaption>
    </figure>
    <button id="clr" class="clr" type="button" hidden>Zpět na menu</button>
  </section>
  <nav class="actions quick" aria-label="Rychlé ovládání">
    <button class="act stop" type="button" data-act="stop" title="Zastavit (Esc)" aria-label="Zastavit"><span class="ic"><svg viewBox="0 0 16 16" fill="currentColor"><rect x="4" y="4" width="8" height="8" rx="1.8"/></svg></span><span class="al">Stop</span></button>
    <button class="act zz" type="button" id="probudit" hidden title="Tvor je ztlumený – probudit">Probudit</button>
    <button class="act xx" type="button" id="xBtn" title="Ztlumit nebo vypnout Tvora" aria-haspopup="true" aria-expanded="false">✕</button>
    <div id="xMenu" class="xmenu" role="menu" hidden>
      <button type="button" role="menuitem" data-x="ztlumit"><b>Ztlumit</b><small>zůstane zapnutý, ale nic nedělá a není vidět</small></button>
      <button type="button" role="menuitem" data-x="vypnout"><b>Vypnout</b><small>Tvor úplně skončí</small></button>
    </div>
    <button class="act" type="button" data-act="spider" hidden title="Schovat / ukázat Tvora na ploše"><span class="ic"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><ellipse cx="8" cy="8.5" rx="3" ry="2.6"/><path d="M5.3 7 2 4.5M5.2 9.5 1.8 11M10.7 7 14 4.5M10.8 9.5 14.2 11"/></svg></span><span class="al" id="spiderLbl">Schovat</span></button>
  </nav>

  <footer class="bar">
    <div id="field" class="field">
      <textarea id="input" rows="1" maxlength="4000" autocomplete="off" autocorrect="off" autocapitalize="off" spellcheck="false" aria-label="Zpráva pro tvora" placeholder="Co mám najít nebo udělat?"></textarea>
      <button id="send" class="send" type="button" aria-label="Poslat" title="Poslat (Enter)" disabled>
        <svg class="i-send" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M8 13V3.5M3.8 7.4 8 3.2l4.2 4.2"/></svg>
        <svg class="i-stop" viewBox="0 0 16 16" fill="currentColor"><rect x="4" y="4" width="8" height="8" rx="1.8"/></svg>
      </button>
    </div>
    <p id="hint" class="hint" hidden></p>
  </footer>

  <nav class="tabs menu" aria-label="Menu">
    <button class="tab" type="button" data-open="presets" aria-expanded="false" title="Teď"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 11 12 4l9 7v9H3z"/></svg><span>Teď</span><span id="siteBadge" class="abadge" hidden>0</span></button>
    <button class="tab" type="button" data-open="site" aria-expanded="false" title="Sítě a klony"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="12" r="3"/><circle cx="18" cy="6" r="3"/><circle cx="18" cy="18" r="3"/><path d="m8.6 10.6 6.8-3.2M8.6 13.4l6.8 3.2"/></svg><span>Sítě</span></button>
    <button class="tab" type="button" data-open="ucty" aria-expanded="false" title="Účty a propojení"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4.5-6 8-6s7 2 8 6"/></svg><span>Účty</span><span id="ucBadge" class="abadge" hidden>0</span></button>
    <button class="tab" type="button" data-open="prefs" aria-expanded="false" title="Nastavení"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"/></svg><span>Nastavení</span></button>
  </nav>

  <section class="presets" aria-label="Teď">
    <div class="tiles">
      <button class="tile" type="button" data-do="uklid"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="8" height="7" rx="1"/><rect x="13" y="4" width="8" height="7" rx="1"/><rect x="3" y="13" width="18" height="7" rx="1"/></svg><span>Uklidit</span></button>
      <button class="tile" type="button" data-open-go="site"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="12" r="3"/><circle cx="18" cy="6" r="3"/><circle cx="18" cy="18" r="3"/><path d="m8.6 10.6 6.8-3.2M8.6 13.4l6.8 3.2"/></svg><span>Sítě</span></button>
      <button class="tile" type="button" hidden data-task="Projdi můj e-mail a připrav odpovědi na nové poptávky. Nic neodesílej – dej mi je ke schválení."><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/></svg><span>Poptávky</span></button>
      <button class="tile" type="button" hidden data-task="Napiš návrh příspěvku na Facebook a Instagram o tom, co nabízím. Nic nezveřejňuj – dej mi ho ke schválení."><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20h4L19 9l-4-4L4 16z"/></svg><span>Příspěvek</span></button>
      <button class="tile" type="button" hidden data-task="Najdi 10 lidí nebo firem, které teď řeší to, co nabízím, a dej mi seznam s odkazy a proč."><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="10" r="6"/><path d="m15 15 5 5"/></svg><span>Zájemci</span></button>
    </div>
    <div class="pills">
      <button class="pill" type="button" id="tedQp"><b id="tedQn">0</b>ke schválení ›</button>
      <button class="pill" type="button" id="tedCh"><b id="tedChn">0</b>chybí ›</button>
    </div>
    <div id="siteQ" class="site-q" hidden>
      <span id="siteQn" hidden></span>
      <div id="siteQL"></div>
    </div>
    <div class="ted-n" id="tedN" title="Dnes na sítích">
      <div title="komentáře"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5h16v11H9l-5 4z"/></svg><b id="tedKom">0</b></div>
      <div title="lajky"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20s-7-4.5-7-10a4 4 0 0 1 7-2.5A4 4 0 0 1 19 10c0 5.5-7 10-7 10z"/></svg><b id="tedLaj">0</b></div>
      <div title="sledování"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="10" cy="8" r="4"/><path d="M3 21c1-4 4-6 7-6M18 14v6M15 17h6"/></svg><b id="tedSled">0</b></div>
      <div title="odpovědi"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 6 6v4"/></svg><b id="tedOdp">0</b></div>
    </div>
    <div id="tedDop" class="ted-dop" hidden></div>
    <div class="qa-row">
      <button class="act qa" type="button" data-act="learn">Uč se</button>
      <button class="qa" type="button" id="openSkills" title="Naučené postupy: náhled, vypnutí, návrat verze">Dovednosti</button>
      <button class="qa qa-chat" type="button" id="openChat" hidden>Konverzace ›</button>
    </div>
  </section>

  <section class="prefs" aria-label="Nastavení pavouka">
    <div class="pref" role="switch" tabindex="0" data-key="uklid_po_startu" aria-checked="false"><span>Nabídnout úklid po spuštění<small>ukáže plán a zeptá se</small></span><i class="sw"></i></div>
    <div class="pref" role="switch" tabindex="0" data-key="mys_po_kliku" aria-checked="true"><span>Myš jen po kliknutí na Tvora<small>klikneš na něj → za 3 s si ji vezme · pohneš myší → pustí ji</small></span><i class="sw"></i></div>
    <div class="pref" role="switch" tabindex="0" data-key="packa" aria-checked="true"><span>Ťuká packou, kurzor schová<small>při práci je vidět jen Tvor · pak ti kurzor vrátí, kde byl</small></span><i class="sw"></i></div>
    <div class="pref link" role="button" tabindex="0" data-link="pruvodce"><span>Nastavit Mac…<small>oprávnění, Chrome, účty, spouštění s Macem</small></span><i class="go">›</i></div>
    <div class="pref link" role="button" tabindex="0" data-link="locker"><span>Šatna – vzhled hlavního Tvora…<small>klony mají panáčky v Sítích a klonech</small></span><i class="go">›</i></div>
    <details class="pokr"><summary>Pokročilé</summary>
    <div class="pref" role="switch" tabindex="0" data-key="drzi_kurzor" aria-checked="true"><span>Drží kurzor při práci<small>visí na něm, když hýbeš myší</small></span><i class="sw"></i></div>
    <div class="pref" role="switch" tabindex="0" data-key="chyta_vyber" aria-checked="false"><span>Chytá výběr myší<small>efekt při označování</small></span><i class="sw"></i></div>
    <div class="pref" role="switch" tabindex="0" data-key="pruhledny" aria-checked="true"><span>Průhledný u kurzoru</span><i class="sw"></i></div>
    <div class="pref" role="switch" tabindex="0" data-key="aktualizace" aria-checked="true"><span>Aktualizovat se sám<small id="aktStav">nová verze z GitHubu, když nic neděláš</small></span><i class="sw"></i></div>
    <div class="pref" role="switch" tabindex="0" data-pol="omezit_pohyb" aria-checked="false"><span>Omezit pohyb<small>Tvor se po ploše hýbe jen málo a klidně</small></span><i class="sw"></i></div>
    </details>
  </section>

  <section class="prefs prefs2" aria-label="Co tvor smí">
    <div class="sec-h">Co smí</div>
    <div class="pref" role="switch" tabindex="0" data-pol="web" aria-checked="true"><span>Internet</span><i class="sw"></i></div>
    <div class="pref" role="switch" tabindex="0" data-pol="apps_files" aria-checked="true"><span>Aplikace a soubory</span><i class="sw"></i></div>
    <div class="pref" role="switch" tabindex="0" data-pol="control" aria-checked="true"><span>Ovládat Mac<small>myš a klávesnice · Esc ho zastaví</small></span><i class="sw"></i></div>
    <div class="pref" role="switch" tabindex="0" data-pol="ask" aria-checked="false"><span>Ptát se před každou akcí</span><i class="sw"></i></div>
    <div class="pref" role="switch" tabindex="0" data-pol="publish_own" aria-checked="false"><span>Zveřejňovat bez ptaní<small>jen na mých účtech, když o to požádám</small></span><i class="sw"></i></div>
    <label class="pref pin"><span>Nesahej na</span><input id="polBlocked" type="text" placeholder="např. Terminál, Klíčenka" autocomplete="off" spellcheck="false"></label>
    <p id="polHard" class="hard"></p>
  </section>

  <main id="talk" class="talk">
    <div id="empty" class="empty">
      <p></p>
      <button class="try" type="button">Najdi nejlevnější 4K monitor do 8 000 Kč</button>
      <button class="try" type="button">Co je tento týden nového ve světě AI?</button>
      <button class="try" type="button">Najdi v Dokumentech nájemní smlouvu</button>
    </div>
    <div id="feed" class="feed" role="log" aria-live="polite"></div>
    <div id="working" class="working" hidden><i></i><i></i><i></i><span id="workingText">pracuju…</span></div>
  </main>

  <button id="jump" class="jump" type="button" hidden>Nové zprávy dole</button>


  <section class="site" aria-label="Sociální sítě">
    <div class="site-top"><i id="siteDot" class="site-dot"></i><span id="siteSt">Vypnuto</span><span id="siteAcc" class="site-acc">facebook</span></div>
    <p id="siteN" class="site-n">Tvor projde sítě a připraví komentáře a odpovědi. Ven jdou až po tvém Odeslat. Esc ho zastaví.</p>
    <p id="siteSum" class="site-sum" role="button" tabindex="0" title="Nastavit v Klonech níže"></p>
    <div id="siteC" class="site-c" role="group" aria-label="Co Tvor na sítích dělá">
      <span class="site-cl">dělá</span>
      <button class="site-tg" type="button" data-co="komentovat" aria-pressed="false" title="Komentuje cizí příspěvky z oboru">Komentuje</button>
      <button class="site-tg" type="button" data-co="sledovat" aria-pressed="false" title="Hledá účty z oboru a pár jich denně začne sledovat">Sleduje účty</button>
      <button class="site-tg" type="button" data-co="lajkovat" aria-pressed="false" title="Lajkuje dobré příspěvky z oboru, které našel (každý jednou)">Lajkuje</button>
      <button class="site-tg" type="button" data-co="odpovidat" aria-pressed="false" title="Odpovídá na komentáře pod tvými příspěvky; cenu a citlivé věci nechá tobě">Odpovídá</button>
      <button class="site-tg" type="button" data-co="prispevky" aria-pressed="false" title="Připraví návrh příspěvku z realizací; zveřejní ho až po tvém Schválit (Facebook)">Navrhuje příspěvky</button>
    </div>
    <div id="siteW" class="site-c" role="group" aria-label="Na kterých sítích">
      <span class="site-cl">kde</span>
      <button class="site-tg" type="button" data-co="facebook" aria-pressed="false">Facebook</button>
      <button class="site-tg" type="button" data-co="instagram" aria-pressed="false">Instagram</button>
      <button class="site-tg" type="button" data-co="tiktok" aria-pressed="false">TikTok</button>
    </div>
    <button id="siteGo" class="site-go" type="button">▶ Spustit</button>
    <div class="sec-h site-h"><span>Úlovky</span><span id="siteCount"></span></div>
    <div id="siteL" class="site-l" role="log" aria-live="polite"></div>
    <p id="siteE" class="site-e">Zatím nic. Co najde a napíše, se bude skládat sem.</p>
  </section>

  <section class="site klony" aria-label="Klony">
    <div class="site-top"><span>Klony</span><button id="siteKlony" class="site-tg kl-all" type="button" aria-pressed="false" title="Každá síť ve vlastním okně Chromu najednou">Najednou ve vlastních oknech</button></div>
    <p class="site-n">Každá síť má svého klona s vlastním oknem a panáčkem.</p>
    <div id="klL"></div>
    <p id="klE" class="site-e">Načítám…</p>
  </section>

  <section class="site ucty" aria-label="Účty a propojení">
    <div class="site-top"><span>Účty a propojení</span><span id="siteUs" class="site-acc"></span></div>
    <p class="site-n">Hesla jen v Klíčence tohoto Macu. Tvor je nikdy nečte z prohlížeče.</p>
    <div id="ucDop" class="uc-dop" hidden></div>
    <div id="siteUL"></div>
    <details id="ucAdd" class="site-u">
      <summary>+ Přidat web nebo aplikaci</summary>
      <div class="site-ur">
        <input id="ucNazev" class="site-ui" type="text" placeholder="název (např. Shopify)" autocomplete="off" spellcheck="false">
        <input id="ucUrl" class="site-ui" type="text" placeholder="adresa přihlášení (https://…)" autocomplete="off" spellcheck="false">
        <button id="ucPridat" class="site-tg" type="button">Přidat</button>
      </div>
    </details>
    <p id="siteUn" class="site-w" role="status"></p>
  </section>
</div>

<script nonce="doupe">
(function () {
  'use strict';
  function $(id) { return document.getElementById(id); }
  var den = $('den'), talk = $('talk'), feed = $('feed'), empty = $('empty'), working = $('working'),
      workingText = $('workingText'), input = $('input'), field = $('field'), sendBtn = $('send'),
      hint = $('hint'), statusText = $('statusText'), jump = $('jump'),
      liveT = $('liveT'), liveL = $('liveL'), spiderLbl = $('spiderLbl');
  var S = { busy: false, computer: false, keyMode: false, keyCheck: false, ask: null, hoard: null, keyCard: null, biz: null, q: null,
            stick: true, keyTimer: 0, hintTimer: 0, lastStop: 0, lastTask: null };
  var MAX_ITEMS = 240, LIVE_NOTES = 4, MAX_GROW = 132;

  // ------------------------------------------------------------------ bridge to the host
  // klik do pole: Doupě je panel bez aktivace – bez tohohle by psaní šlo do aplikace vepředu
  document.addEventListener('mousedown', function (e) {
    var t = e.target;
    if (t && t.closest && t.closest('input,textarea,select,[contenteditable]')) post({ klavesnice: true });
  }, true);

  function post(obj) {
    try {
      var w = window.webkit, h = w && w.messageHandlers && w.messageHandlers.den;
      if (h && typeof h.postMessage === 'function') { h.postMessage(obj); return; }
    } catch (e) { /* no host: tests read window.__denOut */ }
    (window.__denOut = window.__denOut || []).push(obj);
  }

  // ------------------------------------------------------------------ small helpers (text only, never HTML)
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function txt(s) { return document.createTextNode(s); }
  function clean(s, max) {
    s = String(s == null ? '' : s).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f‎‏‪-‮⁦-⁩]/g, '');
    if (max && s.length > max) s = s.slice(0, max - 1).replace(/\s+$/, '') + '…';
    return s;
  }
  function oneLine(s, max) { return clean(String(s == null ? '' : s).replace(/\s+/g, ' ').replace(/^ | $/g, ''), max); }
  function trim(s) { return String(s).replace(/^\s+|\s+$/g, ''); }
  function plural(n, one, few, many) { return n === 1 ? one : (n >= 2 && n <= 4 ? few : many); }
  function safeUrl(u) {
    u = trim(u == null ? '' : u);
    return (u.length < 2000 && /^https?:\/\/[^\s\u0000-\u001f<>"]+$/i.test(u)) ? u : null;
  }
  function hostOf(u) {
    var m = /^https?:\/\/([^\/?#]+)/i.exec(u || '');
    if (!m) return '';
    return m[1].replace(/^.*@/, '').replace(/:\d+$/, '').replace(/^www\./i, '').toLowerCase();
  }
  function normUrl(u) { return String(u).replace(/#.*$/, '').replace(/^(https?:\/\/)(www\.)?/i, '').replace(/\/+$/, '').toLowerCase(); }
  function open(url) { url = safeUrl(url); if (url) post({ open: url }); }
  function linkish(node, url) {            // clickable WITHOUT href: the den itself can never navigate away
    node.setAttribute('role', 'link');
    node.setAttribute('tabindex', '0');
    node.title = url;
    node.addEventListener('click', function (e) {
      var sel = window.getSelection && window.getSelection();
      if (sel && String(sel).length > 0 && node.contains(sel.anchorNode)) return;      // the owner is selecting text
      e.preventDefault(); open(url);
    });
    node.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); open(url); } });
    return node;
  }

  // ------------------------------------------------------------------ scrolling: stay at the bottom unless the owner scrolled up
  function nearBottom() { return talk.scrollHeight - talk.scrollTop - talk.clientHeight < 56; }
  function toBottom() { talk.scrollTop = talk.scrollHeight; S.stick = true; jump.hidden = true; }
  function settle(force) { if (force || S.stick) toBottom(); else jump.hidden = false; }
  talk.addEventListener('scroll', function () { S.stick = nearBottom(); if (S.stick) jump.hidden = true; });
  jump.addEventListener('click', function () { toBottom(); });
  if (typeof ResizeObserver === 'function') {
    try { var ro = new ResizeObserver(function () { if (S.stick) toBottom(); }); ro.observe(talk); ro.observe(feed); } catch (e) { /* older WebKit */ }
  }
  window.addEventListener('resize', function () { if (S.stick) toBottom(); });

  function add(node, force) {
    empty.hidden = true;
    den.classList.add('live');
    feed.appendChild(node);
    while (feed.children.length > MAX_ITEMS) feed.removeChild(feed.firstChild);
    settle(force);
    return node;
  }

  // ------------------------------------------------------------------ markdown-lite -> DOM (text nodes only)
  var INLINE = /(\*\*([^\n]+?)\*\*)|(__([^_\n]+?)__)|(`([^`\n]+)`)|(\[([^\]\n]+)\]\(\s*([^()\s]+(?:\([^()\s]*\)[^()\s]*)*)\s*\))|(https?:\/\/[^\s<>"]+)|(\*([^*\s](?:[^*\n]*[^*\s])?)\*)/gi;
  var WORD = /[0-9A-Za-z_\u00c0-\uffff]/;
  function link(label, url) { return linkish(el('span', 'lnk', label), url); }
  function inline(text, parent, depth) {
    var re = new RegExp(INLINE.source, 'gi'), last = 0, m, u, raw, tail, node;
    depth = depth || 0;
    while ((m = re.exec(text))) {
      if ((m[3] || m[11]) && (WORD.test(text.charAt(m.index - 1)) || (m[3] && WORD.test(text.charAt(re.lastIndex))))) {
        re.lastIndex = m.index + 1;                  // snake__case__ / 2*3*4: marks inside a word are just characters
        continue;
      }
      if (m.index > last) parent.appendChild(txt(text.slice(last, m.index)));
      if (m[1] || m[3]) {
        node = el('strong');
        if (depth < 4) inline(m[2] || m[4], node, depth + 1); else node.textContent = m[2] || m[4];
        parent.appendChild(node);
      } else if (m[5]) {
        parent.appendChild(el('code', null, m[6]));
      } else if (m[7]) {
        u = safeUrl(m[9]);
        parent.appendChild(u ? link(m[8], u) : txt(m[8]));          // javascript:, file:, data: ... stay plain text
      } else if (m[10]) {
        raw = m[10]; tail = '';
        while (/[.,;:!?…]$/.test(raw) || (/\)$/.test(raw) && raw.indexOf('(') < 0)) { tail = raw.slice(-1) + tail; raw = raw.slice(0, -1); }
        u = safeUrl(raw);
        parent.appendChild(u ? link(raw, u) : txt(raw));
        if (tail) parent.appendChild(txt(tail));
      } else if (m[11]) {
        node = el('em');
        if (depth < 4) inline(m[12], node, depth + 1); else node.textContent = m[12];
        parent.appendChild(node);
      }
      last = re.lastIndex;
    }
    if (last < text.length) parent.appendChild(txt(text.slice(last)));
  }
  function cells(line) {
    var t = trim(line).replace(/^\|/, '').replace(/\|$/, ''), out = t.split('|'), i;
    for (i = 0; i < out.length; i++) out[i] = trim(out[i]);
    return out;
  }
  var TABLE_SEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
  function renderMd(src, root) {
    var lines = clean(src).replace(/\r\n?/g, '\n').split('\n'), i, ln, t, m, para = null, stack = [], quote = null;
    function flush() { para = null; stack = []; quote = null; }
    function item(indent, ordered, text, num) {
      var top = stack[stack.length - 1], list, li;
      while (stack.length > 1 && indent < top.indent) { stack.pop(); top = stack[stack.length - 1]; }
      if (top && indent >= top.indent + 2 && top.li && stack.length < 4) {
        list = el(ordered ? 'ol' : 'ul'); top.li.appendChild(list);
        top = { list: list, indent: indent, ordered: ordered, li: null }; stack.push(top);
      } else if (!top || (stack.length === 1 && top.ordered !== ordered)) {
        list = el(ordered ? 'ol' : 'ul'); root.appendChild(list);
        top = { list: list, indent: indent, ordered: ordered, li: null }; stack = [top];
      }
      li = el('li');
      if (ordered && num) li.value = num;
      inline(text, li);
      top.list.appendChild(li); top.li = li;
      para = null; quote = null;
    }
    for (i = 0; i < lines.length; i++) {
      ln = lines[i].replace(/\t/g, '    '); t = trim(ln);
      if (/^```/.test(t)) {
        var code = [];
        for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) code.push(lines[i]);
        var pre = el('pre'); pre.appendChild(el('code', null, code.join('\n'))); root.appendChild(pre);
        flush(); continue;
      }
      if (!t) { flush(); continue; }
      if ((m = /^(#{1,6})\s+(.*?)\s*#*$/.exec(t))) {
        var h = el(m[1].length <= 2 ? 'h3' : 'h4'); inline(m[2], h); root.appendChild(h); flush(); continue;
      }
      if (/^([-*_])(\s*\1){2,}$/.test(t)) { root.appendChild(el('hr')); flush(); continue; }
      if (t.indexOf('|') >= 0 && i + 1 < lines.length && TABLE_SEP.test(lines[i + 1]) && lines[i + 1].indexOf('-') >= 0) {
        var wrap = el('div', 'tbl'), table = el('table'), tr = el('tr'), head = cells(t), row, c;
        for (c = 0; c < head.length; c++) { var th = el('th'); inline(head[c], th); tr.appendChild(th); }
        table.appendChild(tr);
        for (i += 2; i < lines.length && lines[i].indexOf('|') >= 0 && trim(lines[i]); i++) {
          row = cells(lines[i]); tr = el('tr');
          for (c = 0; c < head.length; c++) { var td = el('td', (row[c] || '').length <= 14 ? 'nw' : null); inline(row[c] || '', td); tr.appendChild(td); }
          table.appendChild(tr);
        }
        i--; wrap.appendChild(table); root.appendChild(wrap); flush(); continue;
      }
      if ((m = /^(\s*)[-*+•]\s+(.*)$/.exec(ln))) { item(m[1].length, false, m[2]); continue; }
      if ((m = /^(\s*)(\d{1,3})[.)]\s+(.*)$/.exec(ln))) { item(m[1].length, true, m[3], parseInt(m[2], 10)); continue; }
      if ((m = /^>\s?(.*)$/.exec(t))) {
        if (!quote) { quote = el('blockquote'); root.appendChild(quote); para = null; stack = []; } else quote.appendChild(el('br'));
        inline(m[1], quote); continue;
      }
      if (stack.length && /^\s{2,}\S/.test(ln) && stack[stack.length - 1].li) {      // continuation of a list item
        stack[stack.length - 1].li.appendChild(txt(' ')); inline(t, stack[stack.length - 1].li); continue;
      }
      stack = []; quote = null;
      if (!para) { para = el('p'); root.appendChild(para); } else para.appendChild(el('br'));
      inline(t, para);
    }
  }

  // ------------------------------------------------------------------ conversation items
  function addMe(text) {
    var row = el('div', 'row-me');
    row.appendChild(el('div', 'me sel', text));
    return add(row, true);
  }

  function layoutHoard(h) {
    var n = h.notes.length, i, hosts = {}, nh = 0, show, older;
    if (h.done) {
      for (i = 0; i < n; i++) { h.notes[i].el.hidden = !h.open; if (h.notes[i].host && !hosts[h.notes[i].host]) { hosts[h.notes[i].host] = 1; nh++; } }
      h.more.hidden = false;
      h.more.textContent = n + ' ' + plural(n, 'nález', 'nálezy', 'nálezů') + (nh ? ', ' + nh + ' ' + plural(nh, 'web', 'weby', 'webů') : '');
    } else {
      show = h.open ? n : Math.min(n, LIVE_NOTES); older = n - Math.min(n, LIVE_NOTES);
      for (i = 0; i < n; i++) h.notes[i].el.hidden = i < n - show;
      h.more.hidden = older < 1;
      h.more.textContent = h.open ? 'Sbalit starší' : '+ ' + older + ' ' + plural(older, 'starší nález', 'starší nálezy', 'starších nálezů');
    }
    h.more.setAttribute('aria-expanded', h.open ? 'true' : 'false');
    if (h.open) h.box.classList.add('open'); else h.box.classList.remove('open');
    if (h.done) h.box.classList.add('done');
  }
  function hoard() {
    if (S.hoard && !S.hoard.done) return S.hoard;
    var box = el('section', 'hoard'), more = el('button', 'hoard-more'), list = el('div', 'hoard-list');
    box.setAttribute('aria-label', 'Nálezy');
    more.type = 'button'; more.hidden = true;
    box.appendChild(more); box.appendChild(list);
    var h = { box: box, more: more, list: list, notes: [], byUrl: {}, open: false, done: false };
    more.addEventListener('click', function () { h.open = !h.open; layoutHoard(h); if (S.stick) toBottom(); });
    S.hoard = h;
    add(box, false);
    return h;
  }
  function closeHoard(tie) {
    var h = S.hoard;
    if (!h || h.done) return null;
    h.done = true; h.open = false;
    if (tie) h.box.classList.add('tied');
    layoutHoard(h);
    return h;
  }
  function note(m) {
    var title = oneLine(m.title, 160), url = safeUrl(m.url), snippet = oneLine(m.snippet, 320), host = url ? hostOf(url) : '';
    var kind = m.kind === 'read' ? 'read' : 'found', h, n, key;
    if (!title && !url && !snippet) return;
    taskSign();
    h = hoard(); key = url ? normUrl(url) : null; n = key ? h.byUrl[key] : null;
    if (n) {                                   // the same page again: the search hit becomes "read"
      if (kind === 'read') {
        n.el.classList.remove('found'); n.el.classList.add('read');
        if (title) n.t.textContent = title;
        if (snippet) { n.s.textContent = snippet; n.s.hidden = false; }
        h.notes.splice(h.notes.indexOf(n), 1); h.notes.push(n); h.list.appendChild(n.el);
      } else if (snippet && !n.s.textContent) { n.s.textContent = snippet; n.s.hidden = false; }
    } else {
      n = { el: el('article', 'note sel ' + kind), host: host };
      n.t = el('div', 'note-t', title || host || 'Nález');
      n.h = el('div', 'note-h', host); n.h.hidden = !host;
      n.s = el('div', 'note-s', snippet); n.s.hidden = !snippet;
      n.el.appendChild(n.t); n.el.appendChild(n.h); n.el.appendChild(n.s);
      if (url) linkish(n.el, url);
      if (key) h.byUrl[key] = n;
      h.notes.push(n); h.list.appendChild(n.el);
      if (h.notes.length > 60) { var old = h.notes.shift(); h.list.removeChild(old.el); }
    }
    n.el.classList.remove('flash'); void n.el.offsetWidth; n.el.classList.add('flash');
    layoutHoard(h); settle(false);
  }

  function answer(m) {
    var text = clean(m.text, 40000), kind = m.kind, warn = /^\s*⚠️?\s*/, tied, card, md, src, list, seen = {}, i, s, url, title, chip, label;
    taskSign();
    if (!kind && warn.test(text)) kind = 'error';
    if (!kind && /^\s*Zastaveno/.test(text)) kind = 'stopped';
    text = trim(text.replace(warn, ''));
    tied = closeHoard(kind !== 'error' && kind !== 'stopped');
    if (kind === 'error') {
      card = el('div', 'err sel'); card.setAttribute('role', 'alert');
      card.appendChild(el('span', 'err-i', '!')); card.appendChild(el('div', 'err-t', text || 'Něco se pokazilo.'));
      return add(card, false);
    }
    if (kind === 'stopped') return add(el('div', 'sys', trim(text.replace(/\s*\u23f9\ufe0f?\s*/g, ' ')) || 'Zastaveno.'), false);
    card = el('article', 'answer sel'); md = el('div', 'md');
    renderMd(text || '(Tvor se vrátil bez odpovědi.)', md);
    card.appendChild(md);
    list = m.sources instanceof Array ? m.sources : [];
    src = el('div', 'src'); src.appendChild(el('span', 'src-l', 'Zdroje'));
    for (i = 0; i < list.length && src.children.length <= 12; i++) {
      s = list[i];
      if (s && typeof s === 'object') { url = safeUrl(s.url); title = oneLine(s.title, 160); } else { url = safeUrl(s); title = url ? '' : oneLine(s, 80); }
      label = url ? hostOf(url) : title;
      if (!label || seen[url || label]) continue;
      seen[url || label] = 1;
      if (url) { chip = el('button', 'chip', label); chip.type = 'button'; chip.title = (title ? title + '\n' : '') + url; chip.addEventListener('click', open.bind(null, url)); }
      else chip = el('span', 'chip', label);
      src.appendChild(chip);
    }
    if (src.children.length > 1) card.appendChild(src);
    if (m.dovednosti instanceof Array) card.appendChild(skillsList(m.dovednosti));
    if (m.kontrola instanceof Array && m.kontrola.length) card.appendChild(checkList(m.kontrola));
    if (tied && feed.lastChild !== tied.box) tied.box.classList.remove('tied');     // something came in between
    return add(card, false);                 // (an owner who scrolled up to read is not yanked away)
  }

  // ------------------------------------------------------------------ dovednosti a kontrola po pádu
  // tlačítka posílají textový příkaz jako úkol („dovednost vypni 2“) – žádná nová cesta k tvorovi
  function runCmd(t) {
    if (S.busy || S.computer || S.keyMode) return;
    fresh(); S.busy = true; post({ task: t }); render();
  }
  function dvBtn(label, cmd, cls) {
    var b = el('button', 'dv-b' + (cls ? ' ' + cls : ''), label); b.type = 'button';
    b.addEventListener('click', function () { runCmd(cmd); });
    return b;
  }
  function skillsList(items) {
    var box = el('div', 'dv'), i, d, it, row, n, vs, j;
    box.setAttribute('aria-label', 'Dovednosti');
    if (!items.length) box.appendChild(el('p', 'dv-m', 'Žádné uložené dovednosti.'));
    for (i = 0; i < items.length && i < 60; i++) {
      d = items[i] || {}; n = String(+d.n || i + 1);
      it = el('div', 'dv-i' + (d.zapnuto === false ? ' off' : ''));
      it.appendChild(el('div', 'dv-t', n + '. ' + oneLine(d.ucel, 200)));
      vs = d.verzi instanceof Array ? d.verzi : [];
      it.appendChild(el('div', 'dv-m', (d.zapnuto === false ? 'vypnutá · ' : 'zapnutá · ') + 'verze ' +
        oneLine(d.verze, 6) + ' z ' + vs.length + ' · kroků ' + (+d.kroku || 0) + ' · použito ' + (+d.used || 0) + '×'));
      row = el('div', 'dv-row');
      row.appendChild(dvBtn('Náhled', 'dovednost náhled ' + n));
      row.appendChild(d.zapnuto === false ? dvBtn('Zapnout', 'dovednost zapni ' + n, 'on') : dvBtn('Vypnout', 'dovednost vypni ' + n));
      for (j = 0; j < vs.length && j < 8; j++) {
        if (String(vs[j]) === String(d.verze)) continue;
        row.appendChild(dvBtn('Vrátit v' + (+vs[j]), 'dovednost vrať ' + n + ' ' + (+vs[j])));
      }
      it.appendChild(row); box.appendChild(it);
    }
    return box;
  }
  function checkList(items) {
    var box = el('div', 'dv'), i, d, it, row, id;
    box.setAttribute('aria-label', 'Ke kontrole po pádu');
    for (i = 0; i < items.length && i < 30; i++) {
      d = items[i] || {}; id = String(d.id || '').replace(/[^0-9a-f]/g, '').slice(0, 8);
      if (!id) continue;
      it = el('div', 'dv-i pad');
      it.appendChild(el('div', 'dv-t', clean(d.text, 600)));
      row = el('div', 'dv-row');
      row.appendChild(dvBtn('Zkontrolováno', 'zkontrolováno ' + id, 'on'));
      it.appendChild(row); box.appendChild(it);
    }
    return box;
  }

  function closeAsk(id, quiet) {
    var a = S.ask;
    if (!a || (id != null && a.id != null && String(id) !== String(a.id))) return;
    S.ask = null;
    a.card.classList.remove('open');
    if (!quiet) { a.card.classList.add('closed'); a.foot.textContent = 'Otázka už neplatí.'; a.foot.hidden = false; }
    render();
  }
  function ask(m) {
    var q = trim(clean(m.question != null ? m.question : m.text, 800)) || 'Tvor se na něco ptá.';
    taskSign();
    closeAsk(null);
    closeHoard(false);                     // what it finds after the question hangs on a new thread below it
    var card = el('div', 'ask sel open'), wait = Math.round(+m.wait || 0);
    var foot = el('div', 'ask-f', 'Vyber, napiš vlastní odpověď dole, nebo nech na tvorovi.' +
                  (wait > 0 ? ' Když neodpovíš do ' + wait + ' s, rozhodne sám.' : ''));
    var opts = el('div', 'ask-o'), list = (m.options && m.options.length ? m.options : []).slice(0, 4);
    card.setAttribute('role', 'group'); card.setAttribute('aria-label', 'Otázka od tvora');
    card.appendChild(el('div', 'ask-q', q));
    S.ask = { id: m.id == null ? null : m.id, card: card, foot: foot };
    function pick(text, label) {           // a quick answer: "Najdi sám" = an empty reply (the creature decides)
      var a = S.ask;
      if (!a) return;
      addMe(label);
      post({ reply: a.id, text: text });
      a.foot.hidden = true;
      closeAsk(null, true);
    }
    list.forEach(function (o) {
      var t = trim(clean(o, 60));
      if (!t) return;
      var b = el('button', 'ask-b', t); b.type = 'button';
      b.addEventListener('click', function () { pick(t, t); });
      opts.appendChild(b);
    });
    var self = el('button', 'ask-b ask-self', 'Najdi sám'); self.type = 'button';
    self.addEventListener('click', function () { pick('', 'Najdi sám'); });
    opts.appendChild(self);
    card.appendChild(opts); card.appendChild(foot);
    add(card, true); render(); focusInput();
  }

  // ------------------------------------------------------------------ API key card
  function keyDone(ok) {
    var c = S.keyCard;
    clearTimeout(S.keyTimer); S.keyTimer = 0;
    if (!c) return;
    S.keyCard = null;
    if (!ok) { if (c.box.parentNode) c.box.parentNode.removeChild(c.box); return; }
    while (c.box.firstChild) c.box.removeChild(c.box.firstChild);
    c.box.className = 'key ok'; c.box.textContent = 'Klíč funguje a je uložený.';
    settle(false);
  }
  function sendKey() {
    var c = S.keyCard, key;
    if (!c || S.keyCheck) return;
    key = c.input.value.replace(/\s+/g, '');
    if (!key) { c.input.focus(); return; }
    c.input.value = ''; c.input.disabled = true; c.btn.disabled = true; c.btn.textContent = 'Ověřuju…'; c.err.hidden = true;
    S.keyMode = false; S.keyCheck = true;
    post({ key: key });
    render();
  }
  function needKey(m) {
    var err = oneLine(m.error, 300), c = S.keyCard, p;
    clearTimeout(S.keyTimer); S.keyTimer = 0;
    S.keyMode = true; S.keyCheck = false;
    closeHoard(false);
    if (!c) {
      c = { box: el('section', 'key') };
      c.box.appendChild(el('h2', 'key-h', 'Vlož svůj klíč Tvora'));
      p = el('p', 'key-p sel');
      p.appendChild(txt('Klíč začíná na tvor_ a dostal jsi ho po nákupu. Zkopíruj ho, vlož sem (Cmd+V) a zmáčkni Enter. Máš vlastní klíč od Anthropic (sk-ant-…)? Funguje taky, najdeš ho na '));
      p.appendChild(link('console.anthropic.com', 'https://console.anthropic.com/settings/keys'));
      p.appendChild(txt('. Klíč se uloží jen u tebe v počítači.'));
      c.box.appendChild(p);
      c.err = el('p', 'key-e sel'); c.err.setAttribute('role', 'alert'); c.err.hidden = true; c.box.appendChild(c.err);
      var row = el('div', 'key-row');
      c.input = el('input', 'key-i'); c.input.type = 'password'; c.input.placeholder = 'tvor_…';
      c.input.setAttribute('autocomplete', 'off'); c.input.setAttribute('spellcheck', 'false'); c.input.setAttribute('aria-label', 'Klíč Tvora');
      c.btn = el('button', 'key-b', 'Uložit klíč'); c.btn.type = 'button';
      row.appendChild(c.input); row.appendChild(c.btn); c.box.appendChild(row);
      c.input.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); sendKey(); } });
      c.btn.addEventListener('click', sendKey);
      S.keyCard = c;
      add(c.box, true);
    }
    c.input.disabled = false; c.btn.disabled = false; c.btn.textContent = 'Uložit klíč';
    c.err.textContent = err ? 'Klíč nefunguje: ' + err : ''; c.err.hidden = !err;
    if (feed.lastChild !== c.box) feed.appendChild(c.box);
    render(); settle(true); focusInput();
  }
  // ------------------------------------------------------------------ ke schválení: nic neodejde ven bez majitele
  function qItem(c, it) {
    var box = el('div', 'q-i'), meta = [], t, row, ok, no, id = oneLine(it.id, 20), orig = clean(it.text, 3000);
    meta.push('Krok ' + (it.krok || '?') + ' · ' + oneLine(it.typ, 30));
    if (it.sit) meta.push(oneLine(it.sit, 30));
    if (it.komu) meta.push(oneLine(it.komu, 60));
    box.appendChild(el('p', 'q-m', meta.join(' · ')));
    if (it.proc) box.appendChild(el('p', 'q-w sel', oneLine(it.proc, 300)));
    t = el('textarea', 'q-t'); t.value = orig; t.setAttribute('aria-label', 'Text návrhu ' + id); t.setAttribute('spellcheck', 'true');
    if (it.video) t.readOnly = true;
    box.appendChild(t);
    if (it.priloha) box.appendChild(el('p', 'q-a sel', '📎 ' + oneLine(it.priloha, 200)));
    row = el('div', 'q-row');
    ok = el('button', 'q-ok', it.video ? 'Použít video' : 'Schválit'); ok.type = 'button';
    no = el('button', 'q-no', 'Zahodit'); no.type = 'button';
    t.addEventListener('input', function () { ok.textContent = trim(t.value) !== trim(orig) ? 'Uložit a schválit' : 'Schválit'; });
    ok.addEventListener('click', function () {
      var m = { id: id, action: 'approve' };
      if (!it.video && trim(t.value) !== trim(orig)) m.text = clean(t.value, 3000);
      ok.disabled = no.disabled = true; post({ queue: m });
    });
    no.addEventListener('click', function () { ok.disabled = no.disabled = true; post({ queue: { id: id, action: 'reject' } }); });
    row.appendChild(ok); row.appendChild(no); box.appendChild(row);
    c.list.appendChild(box);
  }
  function queueCard(m) {
    var items = Array.isArray(m.items) ? m.items : [], c = S.q, i, badge = $('qbadge');
    badge.textContent = String(items.length); badge.hidden = !items.length;
    if (!c) {
      if (!items.length && !m.note) return;
      c = { box: el('section', 'q') };
      c.h = el('h2', 'q-h'); c.box.appendChild(c.h);
      c.sum = el('p', 'q-s sel'); c.box.appendChild(c.sum);
      c.note = el('p', 'q-e sel'); c.note.setAttribute('role', 'status'); c.box.appendChild(c.note);
      c.all = el('button', 'q-ok', 'Schválit vše'); c.all.type = 'button';
      c.all.addEventListener('click', function () { c.all.disabled = true; post({ queue: { action: 'approve_all' } }); });
      c.box.appendChild(c.all);
      c.list = el('div', 'q-l'); c.box.appendChild(c.list);
      S.q = c;
      add(c.box, true);
    }
    c.h.textContent = items.length ? 'Ke schválení (' + items.length + ')' : 'Ke schválení';
    c.all.hidden = items.length < 2; c.all.disabled = false; c.all.style.width = '100%';
    c.sum.textContent = oneLine(m.summary, 300);
    c.note.textContent = oneLine(m.note, 300) || (items.length ? 'Tohle jde cizím lidem, tak to čeká na tebe. Text můžeš upravit.' : 'Nic nečeká.');
    while (c.list.firstChild) c.list.removeChild(c.list.firstChild);
    for (i = 0; i < items.length && i < 30; i++) if (items[i] && items[i].id) qItem(c, items[i]);
    if (feed.lastChild !== c.box) feed.appendChild(c.box);
    var ts = c.list.querySelectorAll('.q-t');
    for (i = 0; i < ts.length; i++) ts[i].style.height = Math.min(220, Math.max(74, ts[i].scrollHeight + 4)) + 'px';
    render(); settle(true);
  }
  // ------------------------------------------------------------------ obchod: s čím má tvor pracovat
  function bizSend(extra) {
    var c = S.biz, m = { web: oneLine(c.web.value, 300), about: oneLine(c.about.value, 600) }, k;
    for (k in extra) if (Object.prototype.hasOwnProperty.call(extra, k)) m[k] = extra[k];
    post({ biz: m });
  }
  function bizConnect(e) {
    if (S.busy) { S.biz.note.textContent = 'Teď pracuju – propojíme to, až skončím.'; return; }
    bizSend({ connect: e.currentTarget.getAttribute('data-id') });
  }
  function bizOther() {
    var c = S.biz, u = oneLine(c.other.value, 300);
    if (!u) { c.other.focus(); return; }
    if (S.busy) { c.note.textContent = 'Teď pracuju – propojíme to, až skončím.'; return; }
    c.other.value = '';
    bizSend({ connect: u });
  }
  function bizField(c, label, key, placeholder) {
    var l = el('label', 'biz-l', label), i = el('input', 'biz-i');
    i.type = 'text'; i.placeholder = placeholder; i.setAttribute('autocomplete', 'off'); i.setAttribute('spellcheck', 'false');
    i.setAttribute('aria-label', label);
    c.box.appendChild(l); c.box.appendChild(i); c[key] = i;
    return i;
  }
  function biz(m) {
    var p = (m && m.profile) || {}, apps = Array.isArray(p.apps) ? p.apps : [], c = S.biz, i, a, b, row, end;
    closeHoard(false);
    if (!c) {
      c = { box: el('section', 'biz') };
      c.box.appendChild(el('h2', 'biz-h', 'Obchod – s čím mám pracovat'));
      c.box.appendChild(el('p', 'biz-p sel', 'Dej mi, co máš. Čím víc toho vím a kam se dostanu, tím hotovější výsledek ti přinesu.'));
      bizField(c, 'Tvůj web nebo obchod', 'web', 'tvuj-web.cz (nemáš? nech prázdné)');
      bizField(c, 'Co prodáváš nebo umíš', 'about', 'např. stříhám videa, dělám šablony…');
      c.box.appendChild(el('span', 'biz-l', 'Propojené aplikace'));
      c.apps = el('div', 'biz-apps'); c.box.appendChild(c.apps);
      row = el('div', 'biz-row');
      c.other = el('input', 'biz-i'); c.other.type = 'text'; c.other.placeholder = 'jiná aplikace: adresa přihlášení';
      c.other.setAttribute('autocomplete', 'off'); c.other.setAttribute('spellcheck', 'false'); c.other.setAttribute('aria-label', 'Adresa jiné aplikace');
      c.add = el('button', 'biz-add', 'Propojit'); c.add.type = 'button';
      row.appendChild(c.other); row.appendChild(c.add); c.box.appendChild(row);
      c.box.appendChild(el('span', 'biz-l', 'Tvoje AI – Tvor ji bude ovládat a tvořit s ní (texty, web)'));
      c.ais = el('div', 'biz-apps'); c.box.appendChild(c.ais);
      c.rez = el('button', 'biz-app', ''); c.rez.type = 'button';
      c.rez.addEventListener('click', function () { bizSend({ rezim: S.biz.rezim === 'spolu' ? 'sam' : 'spolu' }); });
      c.box.appendChild(c.rez);
      c.warn = el('p', 'biz-n sel'); c.box.appendChild(c.warn);
      c.webBox = el('div', 'biz-webbox');
      c.webBox.appendChild(el('span', 'biz-l', 'Nemáš web? Napiš, jaký chceš, a Tvor ti ho postaví'));
      c.pokyny = el('textarea', 'q-t'); c.pokyny.placeholder = 'např. kavárna v Brně, útulná, menu, otevírací doba, rezervace telefonem…';
      c.pokyny.setAttribute('aria-label', 'Pokyny k webu');
      c.webBox.appendChild(c.pokyny);
      c.mk = el('button', 'biz-go', 'Vytvořit web'); c.mk.type = 'button';
      c.mk.addEventListener('click', function () {
        if (S.busy) { S.biz.note.textContent = 'Teď pracuju – web udělám, až skončím.'; return; }
        bizSend({ pokyny: clean(S.biz.pokyny.value, 2000), create_web: true });
      });
      c.webBox.appendChild(c.mk);
      c.box.appendChild(c.webBox);
      c.note = el('p', 'biz-n sel'); c.note.setAttribute('role', 'status'); c.box.appendChild(c.note);
      end = el('div', 'biz-end');
      c.save = el('button', 'biz-save', 'Uložit'); c.save.type = 'button';
      c.go = el('button', 'biz-go', 'Uložit a pustit se do práce'); c.go.type = 'button';
      end.appendChild(c.save); end.appendChild(c.go); c.box.appendChild(end);
      c.save.addEventListener('click', function () { bizSend({}); });
      c.go.addEventListener('click', function () { if (!S.busy) bizSend({ start: true }); });
      c.add.addEventListener('click', bizOther);
      c.other.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); bizOther(); } });
      c.web.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); bizSend({}); } });
      c.about.addEventListener('keydown', function (e) { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); bizSend({}); } });
      S.biz = c;
      add(c.box, true);
    }
    c.web.value = oneLine(p.web, 300);       // every message from the card carries both fields, so this never eats typing
    c.about.value = oneLine(p.about, 600);
    while (c.apps.firstChild) c.apps.removeChild(c.apps.firstChild);
    for (i = 0; i < apps.length && i < 14; i++) {
      a = apps[i];
      if (!a || !a.id) continue;
      b = el('button', 'biz-app' + (a.ok ? ' on' : ''), (a.ok ? '✓ ' : '+ ') + oneLine(a.name || a.id, 40)); b.type = 'button';
      b.title = a.ok ? 'Propojeno – kliknutím otevřu znovu' : 'Propojit: otevřu přihlášení';
      b.setAttribute('data-id', oneLine(a.id, 300));
      b.addEventListener('click', bizConnect);
      c.apps.appendChild(b);
    }
    var ais = Array.isArray(p.ais) ? p.ais : [], cur = (p.ai && p.ai.id) || '', aiB;
    c.rezim = (p.ai && p.ai.rezim) || 'sam';
    while (c.ais.firstChild) c.ais.removeChild(c.ais.firstChild);
    ais = ais.concat([{ id: '', name: 'Žádnou nemám' }]);
    for (i = 0; i < ais.length && i < 10; i++) {
      aiB = el('button', 'biz-app' + (ais[i].id === cur ? ' on' : ''), (ais[i].id === cur ? '✓ ' : '') + oneLine(ais[i].name, 30));
      aiB.type = 'button'; aiB.setAttribute('data-ai', oneLine(ais[i].id, 20));
      aiB.addEventListener('click', function (e) { bizSend({ ai: e.currentTarget.getAttribute('data-ai') }); });
      c.ais.appendChild(aiB);
    }
    c.rez.hidden = c.warn.hidden = !cur;
    c.rez.className = 'biz-app' + (c.rezim === 'spolu' ? ' on' : '');
    c.rez.textContent = c.rezim === 'spolu' ? '✓ Enter v AI mačkám já' : 'Tvor v AI odesílá sám (přepnout: Enter mačkám já)';
    c.warn.textContent = cur ? oneLine(p.ai_upozorneni, 400) : '';
    c.webBox.hidden = false;
    if (p.pokyny_web && !c.pokyny.value) c.pokyny.value = clean(p.pokyny_web, 2000);
    c.mk.textContent = p.web ? 'Upravit web podle pokynů' : 'Vytvořit web';
    c.note.textContent = oneLine(m.note, 300) || 'Klikni na aplikaci: otevřu ji a ty se přihlásíš, pokud tam ještě nejsi. Heslo nikdy nepíšu já.';
    if (feed.lastChild !== c.box) feed.appendChild(c.box);
    render(); settle(true);
  }

  // ------------------------------------------------------------------ SÍTĚ: smyčka na sociálních sítích + štos úlovků
  function siteItem(it) {
    var kom = /^(komentar|sledovani|lajk|odpoved|zprava|prispevek)$/.test(it.druh || ''), vyr = it.druh === 'k_vyrizeni',
        row = el('div', 'site-i ' + (vyr ? 'v' : kom ? 'k' : 'n')), head = el('p', 'site-m'), links, u, b,
        KIND = { komentar: '✎ komentář', nalez: '◎ nalezeno', sledovani: '+ sleduje', lajk: '♥ lajk', odpoved: '↩ odpověď',
                 zprava: '✉ zpráva',
                 k_vyrizeni: '! pro tebe', navrh: '▢ návrh příspěvku', prispevek: '▲ zveřejněno',
                 ucet: it.typ === 'skupina' ? '◇ skupina pro tebe' : '◇ účet' },
        STAV = { ceka: 'čeká na tvoje schválení', schvaleno: 'schválený, zveřejní ho', odesila: 'právě ho zveřejňuje',
                 odeslano: 'zveřejněný', zamitnuto: 'zahozený' };
    head.appendChild(el('span', 'site-k', KIND[it.druh] || '◎ nalezeno'));
    head.appendChild(txt('  ' + oneLine(it.cas, 20) + (it.sit === 'instagram' ? ' · IG' : it.sit === 'tiktok' ? ' · TikTok' : '') + ' · ' +
      oneLine(it.autor || 'příspěvek', 70)));
    row.appendChild(head);
    if (it.o_cem) row.appendChild(el('p', 'site-o sel', (it.druh === 'odpoved' || it.druh === 'zprava' ? 'na: „' : '') + oneLine(it.o_cem, 240) + (it.druh === 'odpoved' || it.druh === 'zprava' ? '“' : '')));
    if (it.text) row.appendChild(el('p', 'site-t sel', '„' + oneLine(it.text, it.druh === 'navrh' || it.druh === 'prispevek' ? 600 : 400) + '“'));
    if (it.proc) row.appendChild(el('p', 'site-w sel', oneLine(it.proc, 240)));
    if (it.druh === 'navrh' && it.stav) row.appendChild(el('p', 'site-w', STAV[it.stav] || oneLine(it.stav, 30)));
    links = el('p', 'site-a');
    if (it.druh === 'navrh' && it.stav === 'ceka') {
      b = el('span', 'lnk', 'schválit / upravit ›'); b.setAttribute('role', 'link'); b.setAttribute('tabindex', '0');
      b.addEventListener('click', function () { var q = $('queue'); if (q) q.click(); });
      links.appendChild(b);
    }
    u = safeUrl(it.url);
    if (u) links.appendChild(linkish(el('span', 'lnk', 'otevřít ›'), u));
    if (it.snimek) {
      b = el('span', 'lnk', 'snímek ›'); b.setAttribute('role', 'link'); b.setAttribute('tabindex', '0');
      b.addEventListener('click', function () { post({ social: { action: 'snimek', id: oneLine(it.id, 24) } }); });
      links.appendChild(b);
    }
    if (links.firstChild) row.appendChild(links);
    return row;
  }

  // ------------------------------------------------------------------ průvodce prvním spuštěním
  function setupCard(m) {
    var kroky = Array.isArray(m.kroky) ? m.kroky : [], b = S.pv, i, k, row, mark, t, btn, hot = 0, cur = null, zbyva = 0;
    if (m.close) { if (b) { b.box.remove(); S.pv = null; } return; }
    if (!b) {
      b = { box: el('section', 'pv') };
      b.box.setAttribute('role', 'dialog'); b.box.setAttribute('aria-label', 'První spuštění');
      var top = el('div', 'pv-top');
      top.appendChild(el('h2', 'pv-h', '> První spuštění'));
      b.sub = el('p', 'pv-s'); top.appendChild(b.sub);
      b.bar = el('div', 'pv-bar'); b.fill = el('i'); b.bar.appendChild(b.fill); top.appendChild(b.bar);
      b.list = el('div', 'pv-l');
      var foot = el('div', 'pv-foot');
      b.later = el('button', 'pv-later', 'Později'); b.later.type = 'button';
      b.go = el('button', 'pv-go', 'Hotovo – začít'); b.go.type = 'button';
      // průvodce jde zavřít VŽDY, hned (i když agent zrovna pracuje nebo něco selže); agent ho případně vrátí
      b.later.addEventListener('click', function () { post({ setup: { action: 'pozdeji' } }); setupCard({ close: true }); });
      b.go.addEventListener('click', function () { post({ setup: { action: 'hotovo' } }); setupCard({ close: true }); });
      foot.appendChild(b.later); foot.appendChild(b.go);
      b.box.appendChild(top); b.box.appendChild(b.list); b.box.appendChild(foot);
      document.body.appendChild(b.box);
      S.pv = b;
    }
    b.list.textContent = '';
    for (i = 0; i < kroky.length; i++) {
      k = kroky[i] || {};
      var ok = k.hotovo === true || k.preskoceno;
      if (ok) hot++;
      if (k.nutny && k.hotovo === false) zbyva++;
      row = el('div', 'pv-k' + (ok ? ' ok' : ''));
      if (!ok && !cur && k.hotovo === false) { cur = row; row.classList.add('cur'); }
      mark = el('span', 'pv-m', k.hotovo === true ? '[x]' : k.preskoceno ? '[-]' : k.hotovo === false ? '[ ]' : '[?]');
      t = el('div', 'pv-t');
      var n = el('div', 'pv-n', oneLine(k.nazev, 60));
      if (!k.nutny) n.appendChild(el('small', null, 'volitelné'));
      t.appendChild(n);
      t.appendChild(el('div', 'pv-d', oneLine(k.stav_text || k.popis, 200)));
      row.appendChild(mark); row.appendChild(t);
      if (k.hotovo !== true && k.akce) {
        btn = el('button', 'pv-b' + (cur === row ? '' : ' g'), oneLine(k.akce, 30)); btn.type = 'button';
        btn.disabled = !!k.ceka;
        (function (id, bt) { bt.addEventListener('click', function () { bt.disabled = true; post({ setup: { action: 'krok', krok: id } }); }); })(String(k.id || ''), btn);
        var acts = el('div', 'pv-a'); acts.appendChild(btn); t.appendChild(acts);
        if (!k.nutny && !k.preskoceno) {
          var sk = el('button', 'pv-b g', 'Přeskočit'); sk.type = 'button';
          (function (id) { sk.addEventListener('click', function () { post({ setup: { action: 'preskocit', krok: id } }); }); })(String(k.id || ''));
          acts.appendChild(sk);
        }
      }
      b.list.appendChild(row);
    }
    b.sub.textContent = oneLine(m.note || (zbyva ? 'Nic tu není povinné. Co přeskočíš, doděláš kdykoli v Nastavení → Nastavit Mac.' :
      'Všechno důležité je hotové.'), 240);
    b.fill.style.width = (kroky.length ? Math.round(100 * hot / kroky.length) : 0) + '%';
    b.go.disabled = false;               // nikdy neblokuje: chybějící věci se dají dodělat později v Nastavení
    b.go.textContent = zbyva ? 'Pokračovat' : 'Hotovo – začít';
  }

  function socialCard(m) {
    var on = !!m.on, run = !!m.running, items = Array.isArray(m.items) ? m.items : [], list = $('siteL'), seen = {}, i, row, go = $('siteGo');
    S.soc = m;
    $('siteDot').className = 'site-dot' + (run ? ' run' : on ? ' on' : '');
    $('siteSt').textContent = run ? 'Právě loví' : on ? 'Běží' : m.varovani ? oneLine('Zastaveno – varování: ' + m.varovani, 90) : 'Vypnuto';
    var c = m.cinnosti || {}, site = Array.isArray(m.site) ? m.site : [], parts = [];
    $('siteAcc').textContent = oneLine((m.ucet ? m.ucet + ' · ' : '') + (site.length ? site.join(' + ') : 'žádná síť'), 60);
    if (c.komentovat) parts.push(pocet(m.dnes, 'komentář', 'komentáře', 'komentářů'));
    if (c.sledovat) parts.push((m.sled || 0) + ' sledování');
    if (c.lajkovat && m.lajk) parts.push(pocet(m.lajk, 'lajk', 'lajky', 'lajků'));
    if (c.odpovidat) parts.push(pocet(m.odp, 'odpověď', 'odpovědi', 'odpovědí'));
    if (m.ceka) parts.push(pocet(m.ceka, 'návrh', 'návrhy', 'návrhů') + ' ke schválení');
    var cq = (Array.isArray(m.k_odeslani) ? m.k_odeslani : []).filter(function (x) { return x && (x.stav === 'ceka' || x.stav === 'rucne'); }).length;
    parts = (parts.length ? ['Dnes: ' + parts.join(' · ')] : []).concat([oneLine(m.dalsi, 80).replace(/^další kolo v /, 'další kolo ')]);
    if (m.note) parts.push(oneLine(m.note, 120));
    $('siteN').textContent = oneLine(parts.filter(Boolean).join(' · '), 300);
    Array.prototype.forEach.call(document.querySelectorAll('.site-tg[data-co]'), function (t) {
      t.setAttribute('aria-pressed', c[t.getAttribute('data-co')] ? 'true' : 'false'); t.disabled = false;
    });
    var kl = $('siteKlony');
    kl.hidden = typeof m.klony !== 'boolean'; kl.setAttribute('aria-pressed', m.klony ? 'true' : 'false'); kl.disabled = false;
    klonyCard(m);
    siteQueue(Array.isArray(m.k_odeslani) ? m.k_odeslani : []);
    go.textContent = on ? '■ Zastavit' : '▶ Spustit'; go.classList.toggle('on', on); go.disabled = false;
    list.textContent = '';
    for (i = 0; i < items.length && i < 60; i++) {
      if (!items[i] || !items[i].id) continue;
      row = siteItem(items[i]);
      if (S.socIds && !S.socIds[items[i].id]) row.classList.add('new');
      seen[items[i].id] = 1;
      list.appendChild(row);
    }
    S.socIds = seen;
    $('siteE').hidden = items.length > 0;
    $('siteCount').textContent = (m.komentaru || m.nalezu || m.uctu || m.odpovedi || m.lajku) ? [
      pocet(m.komentaru, 'komentář', 'komentáře', 'komentářů'), m.odpovedi ? pocet(m.odpovedi, 'odpověď', 'odpovědi', 'odpovědí') : '', m.lajku ? pocet(m.lajku, 'lajk', 'lajky', 'lajků') : '',
      m.nalezu ? pocet(m.nalezu, 'nález', 'nálezy', 'nálezů') : '', pocet(m.uctu, 'účet', 'účty', 'účtů')].filter(Boolean).join(' · ') : '';
    $('tedKom').textContent = String(m.dnes || 0); $('tedLaj').textContent = String(m.lajk || 0);
    $('tedSled').textContent = String(m.sled || 0); $('tedOdp').textContent = String(m.odp || 0);
    var badge = $('siteBadge'), n = cq || ((m.dnes || 0) + (m.sled || 0) + (m.lajk || 0) + (m.odp || 0));
    badge.textContent = String(n); badge.hidden = !(on || n); badge.classList.toggle('hot', !!cq);
    badge.title = cq ? 'Čeká na tvoje Odeslat' : 'Dnešní práce';
    sizeUp();
  }
  function pocet(n, a, b, c) {           // 1 komentář · 2 komentáře · 5 komentářů
    n = Math.max(0, Math.floor(Number(n) || 0));
    return n + ' ' + (n === 1 ? a : n >= 2 && n <= 4 ? b : c);
  }
  var UCTY_G = [['site', 'Sociální sítě'], ['posta', 'E-mail'], ['jine', 'Další weby a aplikace']];
  function uctyCard(m) {
    var p = (m && m.prehled) || {}, list = $('siteUL'), n = 0,
        kat = (m && Array.isArray(m.katalog) && m.katalog.length) ? m.katalog : [
          { id: 'facebook', nazev: 'Facebook', skupina: 'site', napoveda: 'e-mail nebo telefon' },
          { id: 'instagram', nazev: 'Instagram', skupina: 'site', napoveda: 'uživatel nebo e-mail' },
          { id: 'tiktok', nazev: 'TikTok', skupina: 'site', napoveda: 'e-mail nebo uživatel' }],
        grp = (m && Array.isArray(m.skupiny) && m.skupiny.length) ? m.skupiny : UCTY_G;
    S.ucty = p; S.ucForm = {}; S.grpOpen = S.grpOpen || {};
    list.textContent = '';
    grp.forEach(function (g) {
      var xs = kat.filter(function (k) { return k && k.skupina === g[0]; });
      if (!xs.length) return;
      var det = el('details', 'grp'), sm = el('summary'), nUl = xs.filter(function (k) { return p[k.id]; }).length;
      sm.appendChild(txt(g[1])); sm.appendChild(el('span', 'gs', nUl + '/' + xs.length + ' uloženo'));
      det.appendChild(sm); det.open = !!S.grpOpen[g[0]];
      det.addEventListener('toggle', function () { S.grpOpen[g[0]] = det.open; sizeUp(); });
      list.appendChild(det);
      xs.forEach(function (u) {
        var row = el('div', 'site-ur'), sit = String(u.id), name = oneLine(u.nazev, 30), login, heslo, b;
        row.appendChild(el('b', '', name));
        function btn(label, cls, fn) { var e = el('button', 'site-tg' + (cls ? ' ' + cls : ''), label); e.type = 'button'; e.addEventListener('click', fn); row.appendChild(e); return e; }
        function okno() { btn('Přihlásit v okně', '', function () { this.disabled = true; post({ ucty: { action: 'okno', sit: sit } }); }); }
        function form() {
          row.textContent = ''; row.appendChild(el('b', '', name));
          login = el('input', 'site-ui'); login.type = 'text'; login.placeholder = oneLine(u.napoveda, 40) || 'jméno'; login.autocomplete = 'off';
          login.setAttribute('autocapitalize', 'off'); login.setAttribute('spellcheck', 'false'); login.setAttribute('aria-label', name + ': ' + login.placeholder);
          heslo = el('input', 'site-ui'); heslo.type = 'password'; heslo.placeholder = 'heslo'; heslo.autocomplete = 'new-password';
          heslo.setAttribute('aria-label', name + ': heslo');
          row.appendChild(login); row.appendChild(heslo);
          b = btn('Uložit', '', function () {
            if (!trim(login.value) || !heslo.value) { $('siteUn').textContent = 'Vyplň jméno i heslo.'; return; }
            b.disabled = true;
            post({ ucty: { action: 'ulozit', sit: sit, login: trim(login.value), heslo: heslo.value } });
            heslo.value = '';
          });
          heslo.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); b.click(); } });
          try { login.focus(); } catch (e) {}
        }
        S.ucForm[sit] = function () { det.open = true; form(); try { row.scrollIntoView({ block: 'center' }); } catch (e) {} };
        if (p[sit]) {
          n++;
          row.appendChild(el('span', 'ok', '✓ ' + oneLine(p[sit], 40)));
          btn('Změnit', '', form);
          btn('Smazat', '', function () { this.disabled = true; post({ ucty: { action: 'smazat', sit: sit } }); });
        } else {
          row.appendChild(el('span', 'ok', '–'));
          btn('Heslo…', '', form);
          okno();
        }
        if (u.skupina === 'jine') btn('Odebrat', '', function () { this.disabled = true; post({ ucty: { action: 'odebrat', sit: sit } }); });
        det.appendChild(row);
      });
    });
    $('siteUs').textContent = n ? n + ' ' + plural(n, 'uložený', 'uložené', 'uložených') : 'nic uloženo';
    dopCard(m && m.doporuceni);
    $('siteUn').textContent = oneLine(m && m.note, 200);
    if (m && m.otevri) openPart('ucty', true);
    if (S.soc) klonyCard(S.soc);
    sizeUp();
  }
  function dopCard(d) {                  // Co ještě chybí pro tenhle typ podnikání (Tvor to ví sám)
    var box = $('ucDop'), badge = $('ucBadge');
    box.textContent = '';
    if (!d || !Array.isArray(d.polozky)) { box.hidden = true; badge.hidden = true; return; }
    box.hidden = false;
    var dd = el('details', 'grp'), dsum = el('summary');
    dd.open = S.dopOpen !== false;
    dd.addEventListener('toggle', function () { S.dopOpen = dd.open; sizeUp(); });
    var h = el('div', 'uc-dh');
    h.appendChild(el('span', 'uc-dt', d.hotovo >= d.celkem ? 'Máš všechno' : 'Co ještě chybí'));
    var sel = el('select', 'kl-sel uc-ds');
    sel.setAttribute('aria-label', 'Typ podnikání');
    var oa = el('option', '', 'Podle popisu: ' + oneLine(d.nazev, 40)); oa.value = 'auto'; if (d.auto) oa.selected = true; sel.appendChild(oa);
    (d.typy || []).forEach(function (t) { var o = el('option', '', oneLine(t[1], 40)); o.value = t[0]; if (!d.auto && t[0] === d.typ) o.selected = true; sel.appendChild(o); });
    sel.addEventListener('change', function () { post({ ucty: { action: 'typ', typ: sel.value } }); });
    h.appendChild(sel);
    h.appendChild(el('span', 'uc-dn', d.hotovo + '/' + d.celkem));
    sel.addEventListener('click', function (e) { e.stopPropagation(); });
    dsum.appendChild(h); dd.appendChild(dsum); box.appendChild(dd);
    if (Array.isArray(d.oblasti)) {          // co zrovna řešíš → obecné důležité věci k tomu
      var ob = el('div', 'uc-ob');
      ob.appendChild(el('span', 'uc-obl', 'Řeším:'));
      d.oblasti.forEach(function (o) {
        var c = el('button', 'uc-oc' + (o[0] === d.oblast ? ' on' : ''), o[1]);
        c.type = 'button';
        c.setAttribute('aria-pressed', o[0] === d.oblast ? 'true' : 'false');
        c.addEventListener('click', function () { if (o[0] !== d.oblast) post({ ucty: { action: 'oblast', oblast: o[0] } }); });
        ob.appendChild(c);
      });
      dd.appendChild(ob);
    }
    d.polozky.forEach(function (it) {
      var r = el('div', 'uc-di' + (it.hotovo ? ' ok' : ''));
      r.appendChild(el('i', '', it.hotovo ? '✓' : '○'));
      var tx = el('span', '', oneLine(it.text, 80));
      r.appendChild(tx);
      if (it.akce && it.akce.info) {         // krátký údaj: napíšeš ho rovnou tady (žádná hesla)
        var a0 = it.akce;
        if (a0.hodnota) tx.appendChild(el('small', 'uc-dv', oneLine(a0.hodnota, 120)));
        var eb = el('button', 'site-tg', a0.hodnota ? 'Změnit' : 'Doplnit');
        eb.type = 'button';
        eb.addEventListener('click', function () {
          if (r.nextSibling && r.nextSibling.classList && r.nextSibling.classList.contains('uc-de')) { r.parentNode.removeChild(r.nextSibling); sizeUp(); return; }
          var f = el('div', 'uc-de'), inp = el('input'), ok = el('button', 'site-qb', 'Uložit');
          inp.type = 'text'; inp.maxLength = 300; inp.placeholder = a0.napoveda || ''; inp.value = a0.hodnota || '';
          inp.setAttribute('autocomplete', 'off'); inp.setAttribute('aria-label', it.text);
          ok.type = 'button';
          function uloz() { post({ ucty: { action: 'info', klic: a0.info, text: inp.value } }); ok.disabled = true; }
          ok.addEventListener('click', uloz);
          inp.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); uloz(); } });
          f.appendChild(inp); f.appendChild(ok);
          r.parentNode.insertBefore(f, r.nextSibling);
          post({ klavesnice: true }); inp.focus(); sizeUp();
        });
        r.appendChild(eb);
      } else if (!it.hotovo && it.akce) {
        var a = it.akce, b = el('button', 'site-tg', a.open === 'klony' ? 'Zapnout' : a.open === 'obchod' ? 'Vyplnit' : 'Připojit');
        b.type = 'button';
        b.addEventListener('click', function () {
          if (a.ucet && S.ucForm && S.ucForm[a.ucet]) S.ucForm[a.ucet]();
          else if (a.web) { b.disabled = true; post({ ucty: { action: 'pridat', nazev: a.web[0], url: a.web[1] } }); }
          else if (a.open === 'klony') openPart('klony', true);
          else if (a.open === 'obchod') { openPart('chat', true); $('shop').click(); }
        });
        r.appendChild(b);
      }
      dd.appendChild(r);
    });
    var td = $('tedDop'); td.textContent = '';      // na Teď jen 3 nejdůležitější, celé v Účtech
    var chybi = d.polozky.filter(function (x) { return !x.hotovo; }).slice(0, 3);
    td.hidden = !chybi.length;
    if (chybi.length) {
      var th = el('div', 'sec-h site-h'); th.appendChild(el('span', '', 'Co ještě chybí'));
      var tl = el('button', 'lnk', 'Vše v Účtech ›'); tl.type = 'button';
      tl.addEventListener('click', function () { openPart('ucty', true); });
      th.appendChild(tl); td.appendChild(th);
      chybi.forEach(function (it) {
        var r = el('div', 'uc-di'); r.appendChild(el('i', '', '○')); r.appendChild(el('span', '', oneLine(it.text, 70)));
        var b = el('button', 'site-tg', it.akce && it.akce.info ? 'Doplnit' : it.akce && it.akce.open === 'klony' ? 'Zapnout' : it.akce && it.akce.open === 'obchod' ? 'Vyplnit' : 'Připojit');
        b.type = 'button'; b.addEventListener('click', function () { openPart('ucty', true); });
        r.appendChild(b); td.appendChild(r);
      });
    }
    var miss = d.celkem - d.hotovo;
    $('tedChn').textContent = String(miss); $('tedCh').hidden = !miss;
    badge.textContent = String(miss); badge.hidden = !miss; badge.title = 'Pro tvůj typ podnikání ještě chybí ' + miss;
  }
  (function () {                         // ✕ nahoře: Ztlumit / Vypnout
    var xb = $('xBtn'), xm = $('xMenu');
    function zavri() { xm.hidden = true; xb.setAttribute('aria-expanded', 'false'); }
    xb.addEventListener('click', function (e) { e.stopPropagation(); xm.hidden = !xm.hidden; xb.setAttribute('aria-expanded', xm.hidden ? 'false' : 'true'); });
    Array.prototype.forEach.call(xm.querySelectorAll('[data-x]'), function (b) {
      b.addEventListener('click', function () { zavri(); post({ action: b.getAttribute('data-x') }); });
    });
    document.addEventListener('click', function (e) { if (!xm.hidden && !xm.contains(e.target)) zavri(); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !xm.hidden) zavri(); });
    $('probudit').addEventListener('click', function () { post({ action: 'probudit' }); });
  })();
  function pracePanel(m) {                // „Teď dělám“: jedna lidská věta, poslední hotové kroky, co bude dál
    S.prace = m || null;
    den.classList.toggle('prace-on', !!(m && m.ted));
    var k = $('liveK'), d = $('liveD');
    k.textContent = '';
    if (m && m.ted) liveT.textContent = m.ted;
    var kroky = (m && Array.isArray(m.kroky)) ? m.kroky.slice(-4) : [];
    kroky.forEach(function (t) { k.appendChild(el('li', '', oneLine(t, 110))); });
    k.hidden = !kroky.length;
    d.textContent = (m && m.dal) ? 'Dál: ' + oneLine(m.dal, 140) : '';
    d.hidden = !(m && m.dal);
    sizeUp();
  }
  // živý náhled pracovního okna (zadání, odd. 4/11): snímek, název okna, URL, čas pořízení, bod posledního kontaktu.
  // Snímek starší než 2 s (nebo m.pozastaveno) = „Pozastaveno“ – agent v tu dobu do zakrytého okna nic nepošle.
  var NAHLED_STARY_MS = 2000;
  function nahledCas(t) {
    var d = new Date(t), p = function (n) { return (n < 10 ? '0' : '') + n; };
    return p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
  }
  function nahledStav() {
    var n = S.nahled, f = $('nahled');
    if (!f || !n) return;
    var stary = !n.t || (Date.now() - n.t) > NAHLED_STARY_MS, pauza = !!n.pozastaveno || stary;
    f.classList.toggle('pozastaveno', pauza);
    $('nhStav').textContent = pauza ? 'Pozastaveno' : 'Živě';
    var pz = $('nhPauza');
    pz.hidden = !pauza;
    pz.textContent = pauza ? ('Pozastaveno' + (n.duvod ? ' – ' + oneLine(n.duvod, 90) : (stary ? ' – snímek je starší než 2 s' : ''))) : '';
    f.setAttribute('data-stav', pauza ? 'pozastaveno' : 'zive');
  }
  function nahledPanel(n) {
    var f = $('nahled');
    if (!f) return;
    if (!n || typeof n !== 'object' || n.konec) {
      S.nahled = null; f.hidden = true; $('nhImg').removeAttribute('src'); f.removeAttribute('data-stav');
      if (S.nahledTimer) { clearInterval(S.nahledTimer); S.nahledTimer = null; }
      sizeUp(); return;
    }
    var old = S.nahled || {}, img = $('nhImg'), b = $('nhBod');
    var src = (typeof n.img === 'string' && /^data:image\/(jpeg|png);base64,[A-Za-z0-9+\/=]+$/.test(n.img)) ? n.img : null;
    var cur = { t: src ? Number(n.t) || 0 : old.t, w: src ? Number(n.w) || 0 : old.w, h: src ? Number(n.h) || 0 : old.h,
                bod: src ? n.bod : old.bod, titul: n.titul != null ? n.titul : old.titul, url: n.url != null ? n.url : old.url,
                pozastaveno: !!n.pozastaveno, duvod: n.duvod || '' };
    S.nahled = cur;
    if (src) img.src = src;
    $('nhTitul').textContent = oneLine(cur.titul || 'Okno prohlížeče', 120);
    $('nhUrl').textContent = oneLine(cur.url || '', 200);
    $('nhUrl').title = cur.url || '';
    $('nhCas').textContent = cur.t ? 'pořízeno ' + nahledCas(cur.t) : 'zatím bez snímku';
    if (cur.t) $('nhCas').setAttribute('datetime', new Date(cur.t).toISOString());
    var bod = Array.isArray(cur.bod) ? cur.bod : null;
    if (bod && cur.w > 0 && cur.h > 0 && isFinite(bod[0]) && isFinite(bod[1])) {
      b.style.left = Math.max(0, Math.min(100, bod[0] / cur.w * 100)) + '%';
      b.style.top = Math.max(0, Math.min(100, bod[1] / cur.h * 100)) + '%';
      b.hidden = false;
    } else b.hidden = true;
    f.hidden = !img.getAttribute('src');
    nahledStav();
    if (!S.nahledTimer) S.nahledTimer = setInterval(nahledStav, 500);
    sizeUp();
  }
  S.nahledPanel = nahledPanel;
  function ztlumeno(on) {
    den.classList.toggle('ztlumeno', !!on);
    $('probudit').hidden = !on;
    if (on) { liveL.textContent = 'Ztlumeno'; liveT.textContent = 'Nic nedělám, dokud mě neprobudíš.'; }
    else { liveT.textContent = ''; render(); }
  }
  $('ucPridat').addEventListener('click', function () {
    var nz = trim($('ucNazev').value), u = trim($('ucUrl').value);
    if (!nz || !u) { $('siteUn').textContent = 'Vyplň název i adresu.'; return; }
    post({ ucty: { action: 'pridat', nazev: nz, url: u } });
    $('ucNazev').value = ''; $('ucUrl').value = ''; $('ucAdd').open = false;
  });

  // ------------------------------------------------------------------ KLONY: každá síť svůj klon
  var SIT_N = { facebook: 'Facebook', instagram: 'Instagram', tiktok: 'TikTok' };
  var CIN = [['komentovat', 'Komentuje'], ['sledovat', 'Sleduje'], ['lajkovat', 'Lajkuje'], ['odpovidat', 'Odpovídá'], ['prispevky', 'Příspěvky']];
  function klonyCard(m) {
    var kn = m.klony_nast || {}, site = kn.site || {}, skiny = Array.isArray(kn.skiny) ? kn.skiny : [], c = m.cinnosti || {},
        list = $('klL'), sum = [];
    list.textContent = '';
    Object.keys(SIT_N).forEach(function (sit) {
      var k = site[sit] || {}, on = !!c[sit], cin = k.cinnosti || {}, box = el('details', 'kl grp' + (on ? '' : ' off'));
      S.klOpen = S.klOpen || {};
      box.open = !!S.klOpen[sit];
      box.addEventListener('toggle', function () { S.klOpen[sit] = box.open; sizeUp(); });
      var h = el('summary', 'kl-h'), sw = el('button', 'site-tg kl-sw', on ? 'Zapnuto' : 'Vypnuto');
      h.appendChild(el('span', 'kl-n', SIT_N[sit]));
      var ucet = (S.ucty && S.ucty[sit]) || k.ucet;
      var a = el('span', 'kl-a' + (ucet ? '' : ' lnk'), ucet ? oneLine(ucet, 40) : 'bez účtu – přidat v Účtech');
      if (!ucet) a.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); openPart('ucty', true); });
      h.appendChild(a);
      sw.type = 'button'; sw.setAttribute('aria-pressed', on ? 'true' : 'false');
      sw.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); sw.disabled = true; post({ social: { action: 'cinnost', co: sit, on: !on } }); });
      h.appendChild(sw); box.appendChild(h);
      var body = el('div', 'kl-b');
      if (skiny.length) {                 // panáček: jeden rozbalovací seznam, druhy po skupinách (barvy uvnitř)
        var r1 = el('div', 'site-c'); r1.appendChild(el('span', 'site-cl', 'panáček'));
        var sel = el('select', 'kl-sel'), groups = {}, order = [];
        sel.setAttribute('aria-label', SIT_N[sit] + ': panáček');
        skiny.forEach(function (sk) {
          var fam = String(sk.id).split('-')[0];
          if (!groups[fam]) { groups[fam] = el('optgroup'); groups[fam].label = oneLine(fam.charAt(0).toUpperCase() + fam.slice(1), 20); order.push(fam); }
          var o = el('option', '', oneLine(sk.name, 30)); o.value = sk.id; if (k.skin === sk.id) o.selected = true;
          groups[fam].appendChild(o);
        });
        order.forEach(function (f) { sel.appendChild(groups[f]); });
        sel.addEventListener('change', function () { post({ social: { action: 'klon_skin', sit: sit, skin: sel.value } }); });
        r1.appendChild(sel);
        body.appendChild(r1);
      }
      var r2 = el('div', 'site-c'); r2.appendChild(el('span', 'site-cl', 'dělá'));
      CIN.forEach(function (ci) {
        if (ci[0] === 'prispevky' && sit !== 'facebook') return;
        var t = el('button', 'site-tg', ci[1]), v = !!cin[ci[0]]; t.type = 'button';
        t.setAttribute('aria-pressed', v ? 'true' : 'false');
        t.addEventListener('click', function () { t.disabled = true; post({ social: { action: 'cinnost', co: ci[0], on: !v, sit: sit } }); });
        r2.appendChild(t);
      });
      body.appendChild(r2);
      box.appendChild(body);
      list.appendChild(box);
      var skn = (skiny.filter(function (x) { return x.id === k.skin; })[0] || {}).name;
      if (on) sum.push(SIT_N[sit] + (skn ? ' (' + skn + ')' : ''));
    });
    $('klE').hidden = true;
    var ss = $('siteSum'); ss.textContent = '';
    ss.appendChild(el('b', '', sum.length ? sum.join(' · ') : 'Žádná síť není zapnutá'));
    ss.appendChild(txt(m.klony ? ' · klony najednou' : ' · jeden Tvor postupně'));
    ss.appendChild(txt('  › nastavit níže'));
  }
  $('siteSum').addEventListener('click', function () { openPart('klony', true); });
  function siteQueue(xs) {
    var box = $('siteQ'), list = $('siteQL'), i, live = 0;
    list.textContent = '';
    for (i = 0; i < xs.length && i < 30; i++) {
      if (!xs[i] || !xs[i].id) continue;
      if (xs[i].stav === 'ceka' || xs[i].stav === 'rucne') live++;
      list.appendChild(siteQItem(xs[i]));
    }
    box.hidden = !list.firstChild;
    $('siteQn').textContent = live ? String(live) : '';
    $('tedQn').textContent = String(live);
    $('tedQp').classList.toggle('hot', live > 0);
  }
  $('siteQ').classList.add('zavreno');
  $('tedQp').addEventListener('click', function () { $('siteQ').classList.toggle('zavreno'); });
  $('tedCh').addEventListener('click', function () { openPart('ucty', true); });
  function siteQItem(x) {
    var row = el('div', 'site-qi'), head = el('p', 'site-m'), id = oneLine(x.id, 24), orig = oneLine(x.text, 1500), t, r, b, u,
        KIND = { komentar: 'Komentář', odpoved: 'Odpověď', zprava: 'Zpráva', prispevek: 'Příspěvek' },
        kde = [x.sit === 'instagram' ? 'Instagram' : x.sit === 'tiktok' ? 'TikTok' : '', oneLine(x.autor, 70)].filter(Boolean).join(' · ');
    head.appendChild(el('span', 'site-k', KIND[x.druh] || 'Komentář'));
    if (kde) head.appendChild(txt(' · ' + kde));
    row.appendChild(head);
    if (x.o_cem) row.appendChild(el('p', 'site-o sel', (x.druh === 'odpoved' || x.druh === 'zprava' ? 'na: „' : '') + oneLine(x.o_cem, 240) + (x.druh === 'odpoved' || x.druh === 'zprava' ? '“' : '')));
    t = el('textarea', 'site-qt'); t.value = orig; t.setAttribute('aria-label', 'Text ' + id); t.setAttribute('spellcheck', 'true');
    t.readOnly = x.stav !== 'ceka';
    row.appendChild(t);
    r = el('div', 'site-qr');
    function btn(label, cls, msg) {
      var e = el('button', 'site-qb' + (cls ? ' ' + cls : ''), label); e.type = 'button';
      e.addEventListener('click', function () {
        Array.prototype.forEach.call(r.querySelectorAll('button'), function (q) { q.disabled = true; });
        var m = msg(); m.id = id; post({ social: m });
      });
      r.appendChild(e); return e;
    }
    if (x.stav === 'ceka') {
      if (x.proc) row.insertBefore(el('p', 'site-w sel', oneLine(x.proc, 200)), t);
      btn('Odeslat', '', function () { var m = { action: 'odeslat' }; if (trim(t.value) !== trim(orig)) m.text = oneLine(t.value, 600); return m; });
      btn('Zahodit', 'o', function () { return { action: 'zahodit' }; });
    } else if (x.stav === 'rucne') {
      if (x.proc) row.insertBefore(el('p', 'site-w sel', oneLine(x.proc, 200)), t);
      r.appendChild(el('span', 'site-qs', 'Text máš ve schránce: klikni do pole, ⌘V a odešli.'));
      btn('Hotovo', '', function () { return { action: 'hotovo' }; });
      btn('Znovu do schránky', 'o', function () { return { action: 'kopirovat' }; });
      btn('Zahodit', 'o', function () { return { action: 'zahodit' }; });
    } else {
      r.appendChild(el('span', 'site-qs', x.stav === 'odesila' ? 'právě odesílá…' : 'odešle se po pauze…'));
    }
    u = safeUrl(x.url);
    if (u) { b = linkish(el('span', 'lnk', 'otevřít ›'), u); r.appendChild(b); }
    row.appendChild(r);
    return row;
  }
  $('siteKlony').addEventListener('click', function () {
    var on = this.getAttribute('aria-pressed') !== 'true';
    this.setAttribute('aria-pressed', on ? 'true' : 'false'); this.disabled = true;
    post({ social: { action: 'klony', on: on } });
  });
  Array.prototype.forEach.call(document.querySelectorAll('.site-tg[data-co]'), function (t) {
    t.addEventListener('click', function () {
      var on = t.getAttribute('aria-pressed') !== 'true';
      t.setAttribute('aria-pressed', on ? 'true' : 'false'); t.disabled = true;
      post({ social: { action: 'cinnost', co: t.getAttribute('data-co'), on: on } });
    });
  });
  $('siteGo').addEventListener('click', function () {
    var on = !!(S.soc && S.soc.on);
    this.disabled = true;
    if (!on) { $('siteSt').textContent = 'Startuju…'; $('siteDot').className = 'site-dot run'; }
    post({ social: { action: on ? 'stop' : 'start' } });
  });

  function taskSign() {                    // anything that only happens during a task: the key check is over
    if (S.keyCheck) { S.keyCheck = false; keyDone(true); render(); }
  }

  // ------------------------------------------------------------------ state -> controls
  function canStop() { return ((S.busy && !S.keyMode && !S.keyCheck) || S.computer) && !S.ask; }
  function render() {
    var stop = canStop(), locked = S.keyMode || S.keyCheck;
    den.setAttribute('data-state', S.keyMode ? 'key' : S.ask ? 'ask' : S.computer ? 'computer' : (S.busy ? 'busy' : 'idle'));
    if (stop) sendBtn.classList.add('stop'); else sendBtn.classList.remove('stop');
    var label = stop ? 'Zastavit' : (S.ask ? 'Odpovědět' : 'Poslat');
    sendBtn.setAttribute('aria-label', label);
    sendBtn.title = stop ? 'Zastavit (Esc)' : label + ' (Enter)';
    sendBtn.disabled = !stop && (locked || !trim(input.value));
    input.disabled = locked;
    input.placeholder = S.ask ? 'Odpověz tvorovi…' : locked ? 'Nejdřív vlož klíč v kartě nahoře' :
      (S.busy || S.computer) ? 'Tvor pracuje… Esc ho zastaví' : 'Co mám udělat?';
    var work = (S.busy || S.computer) && !S.ask && !S.keyMode;
    workingText.textContent = S.keyCheck ? 'ověřuju klíč…' : (S.computer ? 'ovládám počítač…' : 'pracuju…');
    if (working.hidden === work) { working.hidden = !work; if (S.stick) toBottom(); }
    var acts = document.querySelectorAll('.act'), busyNow = S.busy || S.computer;
    for (var i = 0; i < acts.length; i++) {
      var a = acts[i].getAttribute('data-act');
      acts[i].disabled = a === 'stop' ? !stop : (a === 'learn' || a === 'uklid') ? (busyNow || S.keyMode) : false;
    }
    den.classList.toggle('has-feed', !!feed.firstChild || busyNow || !!S.ask);
    $('clr').hidden = !(feed.firstChild && !busyNow && !S.ask);
    Array.prototype.forEach.call(document.querySelectorAll('.chip[data-task], .tile[data-task]'), function (c) { c.disabled = busyNow || S.keyMode; });
    liveL.textContent = den.classList.contains('ztlumeno') ? 'Ztlumeno' : S.ask ? 'Ptám se' : S.computer ? 'Ovládám počítač' : busyNow ? 'Právě dělám' : 'Připraven';
    if (!busyNow && !S.ask && !trim(liveT.textContent)) liveT.textContent = 'Čekám na úkol.';
    openChatBtn();
  }
  function setBusy(on) {
    S.busy = !!on;
    if (!S.busy) {
      S.computer = false;
      if (S.keyCheck) {                    // a failed key is followed by need_key within a moment; silence = it works
        clearTimeout(S.keyTimer);
        S.keyTimer = setTimeout(function () { if (S.keyCheck) { S.keyCheck = false; keyDone(true); render(); } }, 450);
      }
      closeAsk(null);
      closeHoard(false);
    }
    render();
  }
  function say(text, ms) {
    clearTimeout(S.hintTimer);
    hint.textContent = text; hint.hidden = !text;
    if (text) S.hintTimer = setTimeout(function () { hint.hidden = true; }, ms || 3200);
  }
  function nudge(text) {
    field.classList.remove('nudge'); void field.offsetWidth; field.classList.add('nudge');
    say(text);
  }
  function grow() {
    input.style.height = 'auto';
    var h = input.scrollHeight;
    input.style.height = Math.max(34, Math.min(h, MAX_GROW)) + 'px';
    input.style.overflowY = h > MAX_GROW ? 'auto' : 'hidden';
    if (S.stick) toBottom();
  }
  function focusInput() {
    try {
      if (S.keyMode && S.keyCard) S.keyCard.input.focus();
      else if (!input.disabled) input.focus();
    } catch (e) { /* not focusable right now */ }
  }
  function stop() {
    var now = Date.now();
    if (now - S.lastStop < 300) return;
    S.lastStop = now;
    post({ stop: true });
  }
  function fresh() {                       // nový úkol = čistá tabule (žádná historie konverzace)
    feed.textContent = ''; S.hoard = null;
  }
  function act(name) {
    if (!name) return;                     // ✕ a Probudit mají vlastní obsluhu
    if (name === 'stop') { stop(); return; }
    if (name === 'site') { openPart('site'); return; }
    if (name === 'learn') {
      if (S.busy || S.computer || S.keyMode) return;
      fresh(); S.busy = true; post({ task: 'uč se' }); render(); return;
    }
    post({ action: name });
  }
  Array.prototype.forEach.call(document.querySelectorAll('.act'), function (b) {
    b.addEventListener('click', function () { act(b.getAttribute('data-act')); });
  });
  Array.prototype.forEach.call(document.querySelectorAll('.chip:not([data-link]):not(.act)'), function (b) {
    b.addEventListener('click', function () {
      var task = b.getAttribute('data-task'), fill = b.getAttribute('data-fill'), d0 = b.getAttribute('data-do');
      if (d0) { act(d0); return; }
      if (task) {
        if (S.busy || S.computer || S.keyMode) return;
        fresh(); S.busy = true; post({ task: task }); render(); return;
      }
      input.value = fill || ''; grow(); render(); focusInput();
      try { input.setSelectionRange(input.value.length, input.value.length); } catch (e) {}
    });
  });
  Array.prototype.forEach.call(document.querySelectorAll('.tile'), function (b) {
    b.addEventListener('click', function () {
      var go = b.getAttribute('data-open-go'), d0 = b.getAttribute('data-do'), task = b.getAttribute('data-task');
      if (go) { openPart(go, true); return; }
      if (d0) { act(d0); return; }
      if (task && !(S.busy || S.computer || S.keyMode)) { fresh(); S.busy = true; post({ task: task }); render(); }
    });
  });
  function setPolicy(p) {
    Array.prototype.forEach.call(document.querySelectorAll('.pref[data-pol]'), function (el) {
      var k = el.getAttribute('data-pol');
      if (k in p) el.setAttribute('aria-checked', p[k] ? 'true' : 'false');
    });
    var b = $('polBlocked');
    if (b && document.activeElement !== b && p.blocked_apps) b.value = (p.blocked_apps || []).join(', ');
    if (p.hard != null) $('polHard').textContent = p.hard;
  }
  Array.prototype.forEach.call(document.querySelectorAll('.pref[data-pol]'), function (el) {
    function flip() {
      var on = el.getAttribute('aria-checked') !== 'true';
      el.setAttribute('aria-checked', on ? 'true' : 'false');
      post({ policy: { key: el.getAttribute('data-pol'), value: on } });
    }
    el.addEventListener('click', flip);
    el.addEventListener('keydown', function (e) { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); flip(); } });
  });
  (function () {
    var b = $('polBlocked'), last = null;
    function save() { if (b.value !== last) { last = b.value; post({ policy: { key: 'blocked_apps', value: b.value } }); } }
    b.addEventListener('change', save);
    b.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); save(); b.blur(); } });
    b.addEventListener('focus', function () { if (last === null) last = b.value; });
  })();
  function setPrefs(v) {
    if (v && 'admin' in v) { den.classList.toggle('admin', !!v.admin); if (S.sizeUp) S.sizeUp(); }
    Array.prototype.forEach.call(document.querySelectorAll('.pref'), function (p) {
      var k = p.getAttribute('data-key');
      if (v && k in v) p.setAttribute('aria-checked', v[k] ? 'true' : 'false');
    });
  }
  Array.prototype.forEach.call(document.querySelectorAll('.pref[data-key]'), function (p) {
    function flip() {
      var on = p.getAttribute('aria-checked') !== 'true';
      p.setAttribute('aria-checked', on ? 'true' : 'false');
      post({ setting: { key: p.getAttribute('data-key'), value: on } });
    }
    p.addEventListener('click', flip);
    p.addEventListener('keydown', function (e) { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); flip(); } });
  });
  setTimeout(function () { post({ action: 'settings' }); post({ ucty: { action: 'nacti' } }); }, 300);
  Array.prototype.forEach.call(document.querySelectorAll('[data-link]'), function (b) {
    function go() { var l = b.getAttribute('data-link'); if (l === 'settings') post({ settings: true }); else if (l === 'locker') post({ locker: true }); else if (l === 'pruvodce') post({ task: 'průvodce' }); else if (l === 'shop') $('shop').click(); else if (l === 'site') openPart('site', true); }
    b.addEventListener('click', go);
    b.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(); } });
  });
  function openPart(name, on) {
    if (name === 'klony') {                 // klony jsou teď v záložce Sítě a klony
      openPart('site', true);
      setTimeout(function () { var k = document.querySelector('section.klony'); if (k) k.scrollIntoView({ block: 'start' }); }, 30);
      return;
    }
    var cls = 'open-' + name, tab = document.querySelector('.tab[data-open=' + name + ']');
    if (on == null) on = !den.classList.contains(cls);
    if (on) { ['presets', 'prefs', 'site', 'klony', 'ucty'].forEach(function (p) { if (p !== name) den.classList.remove('open-' + p); }); if (name !== 'chat') den.classList.remove('open-chat'); }
    den.classList.toggle(cls, on);
    if (on && name === 'chat') den.classList.remove('open-presets');
    var sa = document.querySelector('.act[data-act=site]');
    if (sa) sa.setAttribute('aria-expanded', den.classList.contains('open-site') ? 'true' : 'false');
    if (on && (name === 'site' || name === 'klony')) post({ social: { action: 'refresh' } });
    if (on && name === 'ucty') post({ ucty: { action: 'nacti' } });
    openChatBtn();
    Array.prototype.forEach.call(document.querySelectorAll('.tab[data-open]'), function (b) {
      b.setAttribute('aria-expanded', den.classList.contains('open-' + b.getAttribute('data-open')) ? 'true' : 'false');
    });
    if (on && name === 'chat') { setTimeout(focusInput, 60); if (S.stick) toBottom(); }
    sizeUp();
  }
  S.openPart = openPart;
  function openChatBtn() {
    var b = $('openChat'); if (!b) return;
    b.hidden = !feed.firstChild || den.classList.contains('open-chat');
  }
  $('openChat').addEventListener('click', function () { openPart('chat', true); });
  document.querySelector('section.live').addEventListener('click', function (e) {
    if (e.target.closest('button')) return;
    if (feed.firstChild || S.busy || S.ask) openPart('chat');
  });
  Array.prototype.forEach.call(document.querySelectorAll('.tab[data-open]'), function (b) {
    b.addEventListener('click', function () { openPart(b.getAttribute('data-open')); });
  });
  var lastH = 0;
  function sizeUp() {
    var h = den.classList.contains('open-chat') ? 540 : Math.ceil(den.getBoundingClientRect().height) + 2;
    if (Math.abs(h - lastH) > 1) { lastH = h; post({ height: h }); }
  }
  S.sizeUp = sizeUp;
  if (window.ResizeObserver) new ResizeObserver(sizeUp).observe(den);
  setTimeout(sizeUp, 80);
  $('clr').addEventListener('click', function () { fresh(); liveT.textContent = ''; render(); });
  function submit() {
    var text = trim(clean(input.value, 4000));
    if (S.keyMode || S.keyCheck) return;
    if (S.ask) {
      if (!text) return;
      var a = S.ask;
      addMe(text);
      post({ reply: a.id, text: text });
      a.foot.hidden = true;
      closeAsk(null, true);
    } else if (S.busy || S.computer) {
      nudge('Tvor ještě pracuje. Mezerník ho pozastaví (můžeš mu to ukázat), Esc nebo Stop ho zastaví.');
      return;
    } else {
      if (!text) return;
      S.lastTask = text;
      fresh();
      addMe(text);
      S.busy = true;                       // until the host says busy=false (no double sends)
      post({ task: text });
      openPart('chat', true);              // výsledek hned pod příkazovou řádkou
    }
    input.value = ''; say(''); grow(); render(); focusInput();
  }

  // stav aktualizace (agent ho posílá v 'busy' jako m.aktualizace): text u přepínače „Aktualizovat se sám“
  var AKT_VYCHOZI = 'nová verze z GitHubu, když nic neděláš';
  function aktStav(t) {
    var e = $('aktStav'); if (!e) return;
    t = oneLine(String(t == null ? '' : t), 200);
    e.textContent = t || AKT_VYCHOZI; e.title = t;
    e.classList.toggle('akt-hlaseni', !!t);
  }

  // ------------------------------------------------------------------ commands from the host
  function handle(m) {
    if (typeof m === 'string') { try { m = JSON.parse(m); } catch (e) { return false; } }
    if (!m || typeof m !== 'object') return false;
    try {
      if (m.aktualizace != null) aktStav(m.aktualizace);
      switch (m.cmd) {
        case 'status': var st = oneLine(String(m.text == null ? '' : m.text).replace(/\*\*|__|`|^#+\s*/g, '').replace(/\s*[:：]\s*$/, ''), 300);
          var cut = st.search(/[a-zá-ž)][.!?](\s|$)/i); if (cut > 20 && cut < st.length - 2) st = st.slice(0, cut + 2);
          st = oneLine(st, 120); statusText.textContent = st; statusText.title = st;
          if (!(S.prace && S.prace.ted)) liveT.textContent = st || (S.busy ? 'Pracuju.' : 'Čekám na úkol.');
          break;
        case 'prace': if (m.nahled !== undefined) nahledPanel(m.nahled); if (m.ted !== undefined || m.kroky !== undefined || m.dal !== undefined || m.nahled === undefined) pracePanel(m); break;
        case 'settings': setPrefs(m.values); if (m.policy) setPolicy(m.policy); break;
        case 'spider': spiderLbl.textContent = m.visible === false ? 'Ukázat' : 'Schovat'; break;
        case 'user': if (S.openPart) S.openPart('chat', true);
          var u = trim(clean(m.text, 4000));
          taskSign();
          if (u && u !== S.lastTask) addMe(u);
          S.lastTask = null;
          break;
        case 'note': note(m); break;
        case 'answer': S.lastTask = null; if (S.openPart) S.openPart('chat', true); answer(m); render(); break;
        case 'busy': setBusy(m.on !== false && m.on !== 0); if (!S.busy) S.lastTask = null; break;
        case 'computer': S.computer = (m.on !== false && m.on !== 0); if (S.computer) taskSign(); render(); break;
        case 'need_key': needKey(m); break;
        case 'biz': biz(m); break;
        case 'queue': queueCard(m); break;
        case 'social': socialCard(m); break;
        case 'ucty': uctyCard(m); break;
        case 'ztlumeno': ztlumeno(m.on); break;
        case 'setup': setupCard(m); break;
        case 'ask': if (S.openPart) S.openPart('chat', true); ask(m); break;
        case 'ask_close': closeAsk(m.id == null ? null : m.id); break;
        case 'focus': focusInput(); break;
        case 'ping': post({ pong: true }); break;
        default: return false;
      }
    } catch (e) {
      post({ log: 'handle ' + m.cmd + ': ' + (e && e.message ? e.message : e) });
      return false;
    }
    return true;
  }

  // ------------------------------------------------------------------ events
  input.addEventListener('input', function () { grow(); render(); });
  input.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && !e.shiftKey && !e.altKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); submit(); }
  });
  sendBtn.addEventListener('click', function () { if (canStop()) stop(); else submit(); });
  $('gear').addEventListener('click', function () { post({ settings: true }); });
  $('skin').addEventListener('click', function () { post({ locker: true }); });
  $('shop').addEventListener('click', function () {
    if (S.biz && S.biz.box.parentNode) { feed.appendChild(S.biz.box); settle(true); }
    if (!S.busy) post({ biz: { open: true } });
  });
  $('queue').addEventListener('click', function () { post({ queue: { action: 'open' } }); });
  $('openSkills').addEventListener('click', function () { runCmd('dovednosti'); });
  var tries = empty.querySelectorAll('.try'), k;
  function tryIt(e) { input.value = e.currentTarget.textContent; grow(); render(); focusInput(); }
  for (k = 0; k < tries.length; k++) tries[k].addEventListener('click', tryIt);
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && canStop()) { e.preventDefault(); stop(); }
    else if ((e.metaKey || e.ctrlKey) && e.key === ',') { e.preventDefault(); post({ settings: true }); }
    else if ((e.metaKey || e.ctrlKey) && (e.key === 'k' || e.key === 'K')) { e.preventDefault(); post({ locker: true }); }
  });
  // nothing may ever replace the den: no dropped files/links, no "Reload" from the context menu
  document.addEventListener('dragover', function (e) { e.preventDefault(); });
  document.addEventListener('drop', function (e) { e.preventDefault(); });
  document.addEventListener('contextmenu', function (e) {
    var t = e.target, tag = t && t.tagName, sel = window.getSelection && String(window.getSelection());
    if (tag === 'TEXTAREA' || tag === 'INPUT' || sel) return;
    e.preventDefault();
  });
  window.addEventListener('error', function (e) { post({ log: String(e && e.message || e) }); });

  window.den = { handle: handle, state: function () {
    return { busy: S.busy, computer: S.computer, keyMode: S.keyMode, keyCheck: S.keyCheck,
             ask: S.ask ? S.ask.id : null, asking: !!S.ask, stop: canStop(), items: feed.children.length };
  } };
  grow(); render(); focusInput();
  post({ ready: true });
  setTimeout(function () {                // Teď hned s daty: dnešek, ke schválení, co chybí
    post({ social: { action: 'refresh' } }); post({ ucty: { action: 'nacti' } });
    if (!/\bopen-(presets|site|ucty|prefs|chat)\b/.test(den.className)) openPart('presets', true);
  }, 400);
})();
</script>
</body>
</html>
"""


# ====================================================================================================
#  Noční verze doupěte: tvor si v noční směně (nocni.py) vylepšuje tuhle stránku a majitel ji přijme
#  příkazem „nasadit“.  Přijatá verze leží vedle kódu jako den.html; tovární DEN_HTML výše se nikdy
#  nemění a je vždy po ruce jako pojistka.
# ====================================================================================================
import hashlib as _hashlib  # noqa: E402
import os as _os  # noqa: E402
import re as _re  # noqa: E402
import sys as _sys  # noqa: E402

HERE = _os.path.dirname(_os.path.abspath(__file__))
CUSTOM_NAME = "den.html"
MAX_HTML = 400000
# co v noční verzi nesmí přibýt oproti tovární (počet výskytů se jen porovnává – nic se nespouští)
GUARDED = ("<iframe", "<object", "<embed", "<link", "<base", "<form", "<frame", "<meta", "<script", "srcdoc",
           "src=", "@import", "url(", "http://", "https://", "javascript:", "eval(", "new function", "import(",
           "fetch(", "xmlhttprequest", "websocket", "eventsource", "sendbeacon", "window.open", "location.",
           "document.cookie", "localstorage", "sessionstorage", "indexeddb", "serviceworker", "document.write",
           "innerhtml", "outerhtml", "insertadjacenthtml", "postmessage", "messagehandlers", "__denout")
_CSP_RE = _re.compile(r'<meta http-equiv="Content-Security-Policy" content="[^"]*">')
_POST_RE = _re.compile(r"\bpost\(")
_STAMP_RE = _re.compile(r"\n?<!-- zaklad:([0-9a-f]{12}) -->\s*$")


def factory_id():
    """Otisk tovární stránky: noční verze platí jen pro tu tovární, ze které vznikla."""
    return _hashlib.sha1(DEN_HTML.encode("utf-8")).hexdigest()[:12]


def base_of(html):
    m = _STAMP_RE.search(html or "")
    return m.group(1) if m else None


def unstamp(html):
    return _STAMP_RE.sub("", html or "")


def stamp(html):
    return unstamp(html).rstrip("\n") + "\n<!-- zaklad:%s -->\n" % factory_id()


def check_html(html):
    """Pevná pravidla pro noční verzi stránky.  Vrací seznam vad (prázdný = v pořádku).  Stránka smí mít
    jiný vzhled a chování, ale nesmí umět nic navíc: stejný zákaz sítě (CSP) a žádné nové cesty ven."""
    if not isinstance(html, str):
        return ["stránka není text"]
    body = unstamp(html)
    if not 2000 <= len(body) <= MAX_HTML:
        return ["stránka má podivnou velikost (%d znaků)" % len(body)]
    bad = []
    csp = _CSP_RE.search(DEN_HTML)
    csp = csp.group(0) if csp else None
    if not csp or body.count(csp) != 1 or len(_CSP_RE.findall(body)) != 1:
        bad.append("zákaz sítě (meta Content-Security-Policy) musí zůstat přesně jak je")
    elif body.index(csp) > min([i for i in (body.find("<script"), body.find("<style")) if i >= 0] or [0]):
        bad.append("zákaz sítě musí být v hlavičce před prvním skriptem a stylem")
    low, ref = body.lower(), DEN_HTML.lower()
    for tok in GUARDED:
        if low.count(tok) > ref.count(tok):
            bad.append("přibylo „%s“ (v noční verzi nesmí přibývat)" % tok)
    if len(_POST_RE.findall(body)) > len(_POST_RE.findall(DEN_HTML)):
        bad.append("přibylo posílání zpráv tvorovi (post) – okno nesmí umět nic navíc")
    return bad


def current_html(base=None):
    """(html, custom): přijatá noční verze doupěte, když patří k téhle tovární stránce a projde pravidly;
    jinak tovární stránka.  Nikdy nevyhodí výjimku."""
    path = _os.path.join(base or HERE, CUSTOM_NAME)
    try:
        if not _os.path.isfile(path):
            return DEN_HTML, False
        with open(path, encoding="utf-8") as f:
            html = f.read()
        if base_of(html) != factory_id():
            raise ValueError("je z jiné verze tvora")
        bad = check_html(html)
        if bad:
            raise ValueError(bad[0])
        return unstamp(html), True
    except Exception as e:
        try:
            _sys.stderr.write("[doupě] noční verzi (%s) nepoužiju: %s – beru tovární\n" % (CUSTOM_NAME, e))
            _sys.stderr.flush()
        except Exception:
            pass
        return DEN_HTML, False


def mark_bad(why="", base=None):
    """Noční verze se v okně nerozběhla → odložit ji (den.html.vadne), ať příště naběhne tovární."""
    path = _os.path.join(base or HERE, CUSTOM_NAME)
    try:
        if _os.path.isfile(path):
            _os.replace(path, path + ".vadne")
            return True
    except Exception:
        pass
    return False
