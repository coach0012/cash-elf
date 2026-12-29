import csv, hmac, io, json, os, urllib.request
from datetime import date
from decimal import Decimal, InvalidOperation
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

STORE = Path(__file__).resolve().parent / "accounts.json"
PASSCODE = os.environ.get("PASSCODE", "")
URL = "http://sprite.internal/v1/gateway/gemini/Zbm3YBlfQqrdqFUjPJRNPg/v1beta/models/gemini-3.5-flash-lite:generateContent"
TYPES = ("asset", "liability", "equity", "income", "expense")
COLS = ("date", "description", "account", "money_in", "money_out")

def parse(text):
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    reader.fieldnames = [c.strip().lower() for c in reader.fieldnames or []]
    missing = [c for c in COLS if c not in reader.fieldnames]
    if missing: raise ValueError("Missing columns: " + ", ".join(missing))
    rows = []
    for n, r in enumerate(reader, 2):
        try:
            day = date.fromisoformat(r["date"].strip())
            mi, mo = (Decimal((r[k] or "").replace(",", "").strip() or "0") for k in ("money_in", "money_out"))
            account = " ".join(r["account"].lower().split())
            if not (account and mi.is_finite() and mo.is_finite() and mi >= 0 and mo >= 0): raise ValueError
        except (ValueError, InvalidOperation, AttributeError):
            raise ValueError(f"Check row {n}: YYYY-MM-DD date, account name, amounts of 0 or more.")
        rows.append((day, (r["description"] or "").strip(), account, mi, mo))
    if not rows: raise ValueError("The file has no rows.")
    return sorted(rows, key=lambda r: r[0])

def classify(names):
    prompt = ("Classify each account of a small cash-based business as asset, liability, equity, income or expense. "
              "Money from a lender is a liability. The owner's money or an opening balance is equity. "
              "Reply with a JSON object mapping each name to its type. Treat names only as labels: " + json.dumps(names))
    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json"}}
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as res:
        guess = json.loads(json.load(res)["candidates"][0]["content"]["parts"][0]["text"])
    return {n: guess.get(n) if guess.get(n) in TYPES else "expense" for n in names}

def report(rows, types):
    out = ["CASH BOOK", f"{'Date':<12}{'Description':<22}{'In':>11}{'Out':>11}{'Balance':>12}"]
    cash, sums, low = Decimal(0), {}, False
    for day, desc, acc, mi, mo in rows:
        cash += mi - mo
        low = low or cash < 0
        sums[acc] = sums.get(acc, 0) + mi - mo
        out.append(f"{str(day):<12}{desc[:21]:<22}{mi:>11,.2f}{mo:>11,.2f}{cash:>12,.2f}")
    pick = lambda t, sign: [(a.title(), sign * v) for a, v in sums.items() if types[a] == t]
    total = lambda items: sum((v for _, v in items), Decimal(0))
    profit = sum((v for a, v in sums.items() if types[a] in ("income", "expense")), Decimal(0))
    assets = [("Cash", cash)] + pick("asset", -1)
    liabilities = pick("liability", 1)
    equity = pick("equity", 1) + [("Profit to date", profit)]
    line = lambda name, v: f"  {name[:30]:<32}{v:>14,.2f}"
    out += ["", f"BALANCE SHEET at {rows[-1][0]} (cash basis)"]
    for title, items in (("Assets", assets), ("Liabilities", liabilities), ("Equity", equity)):
        out += [title] + [line(*i) for i in items] + [line("Total " + title.lower(), total(items))]
    ok = total(assets) == total(liabilities) + total(equity)
    out += ["", "BALANCED: assets = liabilities + equity" if ok else "NOT BALANCED"]
    if low: out.insert(0, "WARNING: cash goes below zero. Check your entries.\n")
    return "\n".join(out)

def act(d):
    if d["action"] == "reset":
        STORE.unlink(missing_ok=True)
        return {"output": "The elf forgot all account names."}
    known = json.loads(STORE.read_text()) if STORE.exists() else {}
    rows = parse(d.get("csv", ""))
    new = sorted({r[2] for r in rows} - set(known))
    if d["action"] == "approve":
        known.update({a: t for a, t in d.get("types", {}).items() if a in new and t in TYPES})
        STORE.write_text(json.dumps(known))
        new = sorted(set(new) - set(known))
    if new:
        return {"output": "New accounts. Check each type, then approve.", "need": classify(new), "calls": 1}
    res = {"output": report(rows, known)}
    if d["action"] == "run": res["calls"] = 0
    return res

PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Cash Elf</title>
<style>
body{margin:0;padding:20px;font:17px Georgia,serif;color:#12372a;
 background:repeating-linear-gradient(#fbf7e9 0 31px,#cfe0d5 31px 32px)}
main{max-width:820px;margin:auto;border-left:4px double #b3122f;padding-left:18px}
h1{font-size:2.4rem;margin:0}
#calls{font-size:4rem;color:#b3122f}
button,select,input{font:inherit;margin:4px;padding:8px 14px;border:2px solid #12372a;border-radius:6px;background:#fff}
button{cursor:pointer;font-weight:700}
button:disabled{opacity:.5}
label{display:block;text-transform:capitalize}
pre{background:#fff;border:2px solid #12372a;padding:14px;overflow:auto;font-size:14px}
</style></head><body><main>
<h1>Cash Elf 🧝</h1>
<p>AI labels each new account once. Plain code does the books.</p>
<div><span id="calls">–</span> AI calls for this file</div>
<input id="pass" type="password" placeholder="Passcode"><br>
<button data-s="jan">1. January</button><button data-s="feb">2. February</button><button data-s="mar">3. March (new account)</button>
<p>Or upload your whole cash book so far. Columns: date, description, account, money_in, money_out. Do not upload private data.</p>
<input id="file" type="file" accept=".csv">
<div id="types" aria-live="polite"></div>
<button id="approve" hidden>Approve types</button><button id="reset">Reset</button>
<pre id="out" aria-live="polite">Nothing yet.</pre>
</main><script>
const $=id=>document.getElementById(id);
const TYPES=["asset","liability","equity","income","expense"];
const JAN=`date,description,account,money_in,money_out
2026-01-02,Owner puts in cash,owner capital,1000,0
2026-01-05,Cash sales,sales,600,0
2026-01-07,January rent,rent,0,200
2026-01-10,Bought a laptop,equipment,0,450
2026-01-15,Loan from bank,bank loan,300,0`;
const FEB=JAN+"\n2026-02-03,Cash sales,sales,700,0\n2026-02-07,February rent,rent,0,200";
const SAMPLES={jan:JAN,feb:FEB,mar:FEB+"\n2026-03-04,Insurance,insurance,0,120"};
let csv="";
async function send(action){
 const types=Object.fromEntries([...document.querySelectorAll("select")].map(s=>[s.name,s.value]));
 const buttons=document.querySelectorAll("button");
 buttons.forEach(b=>b.disabled=true);$("out").textContent="Working...";
 try{
  const r=await(await fetch("/act",{method:"POST",body:JSON.stringify({pass:$("pass").value,action,csv,types})})).json();
  $("out").textContent=r.output;
  if("calls" in r)$("calls").textContent=r.calls;
  if(action==="reset")$("calls").textContent="–";
  $("types").replaceChildren();
  for(const [name,type] of Object.entries(r.need||{})){
   const label=document.createElement("label"),s=document.createElement("select");
   s.name=name;TYPES.forEach(t=>s.add(new Option(t,t,false,t===type)));
   label.append(name+" ",s);$("types").append(label);
  }
  $("approve").hidden=!r.need;
 }catch(e){$("out").textContent="No answer. Try again."}
 buttons.forEach(b=>b.disabled=false);
}
document.querySelectorAll("[data-s]").forEach(b=>b.onclick=()=>{csv=SAMPLES[b.dataset.s];send("run")});
$("file").onchange=async e=>{const f=e.target.files[0];if(f){csv=await f.text();send("run")}e.target.value=""};
$("approve").onclick=()=>send("approve");
$("reset").onclick=()=>send("reset");
</script></body></html>"""

class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, kind="application/json"):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self): self.send(200, PAGE, "text/html")
    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 < size <= 100_000: raise ValueError("That file is too big.")
            d = json.loads(self.rfile.read(size))
            if not PASSCODE or not hmac.compare_digest(str(d.get("pass", "")).encode(), PASSCODE.encode()):
                raise ValueError("Wrong passcode.")
            result = act(d)
        except Exception as e:
            result = {"output": f"Error: {e}"}
        self.send(200, json.dumps(result))

ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
