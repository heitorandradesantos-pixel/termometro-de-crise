#!/usr/bin/env python3
"""Monta o HTML animado do vídeo 5 (Warren Buffett) e o áudio final com pausas entre capítulos."""
import json, re, subprocess, unicodedata, html
from difflib import SequenceMatcher
from pathlib import Path

P = Path(__file__).resolve().parent
REPO = Path("/home/claude/termometro-de-crise")
LEAD, PAUSA, CAUDA = 0.8, 1.5, 8.0
CAPS = [(5, "A notícia"), (10, "Do chiclete à bolsa"), (21, "A fábrica que virou gigante"), (30, "Os erros que ele contou"),
        (39, "A vida simples"), (47, "A aposta contra os especialistas"), (58, "5 lições pra quem ganha em real"), (78, "O legado")]

def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in s if unicodedata.category(c) != "Mn"))

# ---------- texto e alinhamento ----------
paras = (P / "frases.txt").read_text().strip().split("\n\n")
NP = len(paras)

pal = []  # (paragrafo, palavra original, normalizada)
for i, p in enumerate(paras):
    for w in p.split():
        n = norm(w)
        if n:
            pal.append([i, w, n])

tr = json.loads((P / "t" / "transcricao.json").read_text())
wh = [(w[0], w[1], norm(w[2])) for s in tr for w in s["palavras"] if norm(w[2])]
sm = SequenceMatcher(None, [x[2] for x in pal], [x[2] for x in wh], autojunk=False)
ini = [None] * len(pal); fim = [None] * len(pal)
for a, b, n in sm.get_matching_blocks():
    for k in range(n):
        ini[a + k], fim[a + k] = wh[b + k][0], wh[b + k][1]
casadas = sum(1 for x in ini if x is not None)
# interpola as que não casaram
conhecidos = [i for i, x in enumerate(ini) if x is not None]
for i in range(len(pal)):
    if ini[i] is None:
        ant = max([c for c in conhecidos if c < i], default=None)
        pos = min([c for c in conhecidos if c > i], default=None)
        if ant is None: ini[i] = fim[i] = max(0.0, ini[pos] - 0.3)
        elif pos is None: ini[i] = fim[i] = fim[ant] + 0.3
        else:
            f = (i - ant) / (pos - ant)
            ini[i] = fim[ant] + (ini[pos] - fim[ant]) * f
            fim[i] = ini[i] + 0.2
print(f"palavras {len(pal)}, casadas {casadas} ({100*casadas/len(pal):.0f}%)")

prim = {}  # primeira palavra de cada parágrafo
for k, (i, _, _) in enumerate(pal):
    prim.setdefault(i, k)

# ---------- linha do tempo com pausas ----------
dur_audio = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(P / "narracao.wav")]))
cortes = []
for pi, nome in CAPS:
    k = prim[pi]
    cortes.append(max(fim[k - 1] + 0.02, ini[k] - 0.14))

def T(t):  # tempo do áudio original -> tempo do vídeo
    return t + LEAD + PAUSA * sum(1 for c in cortes if c <= t + 1e-6)

TOTAL = T(dur_audio) + CAUDA
pt = lambda i: T(ini[prim[i]])  # começo do parágrafo no vídeo

# áudio final
partes, ant = [], 0.0
filtro, n = [], 0
filtro.append(f"anullsrc=r=44100:cl=stereo,atrim=0:{LEAD}[s{n}]"); partes.append(f"[s{n}]"); n += 1
for c in cortes + [dur_audio]:
    filtro.append(f"[0:a]atrim={ant}:{c},asetpts=PTS-STARTPTS[s{n}]"); partes.append(f"[s{n}]"); n += 1
    if c != dur_audio:
        filtro.append(f"anullsrc=r=44100:cl=stereo,atrim=0:{PAUSA}[s{n}]"); partes.append(f"[s{n}]"); n += 1
    ant = c
filtro.append(f"anullsrc=r=44100:cl=stereo,atrim=0:{CAUDA}[s{n}]"); partes.append(f"[s{n}]"); n += 1
filtro.append("".join(partes) + f"concat=n={n}:v=0:a=1[a]")
subprocess.check_call(["ffmpeg", "-v", "error", "-y", "-i", str(P / "narracao.wav"), "-filter_complex", ";".join(filtro),
                       "-map", "[a]", "-c:a", "aac", "-b:a", "192k", str(P / "audio-final.m4a")])

# ---------- legendas ----------
legs, atual = [], []
for k, (i, w, _) in enumerate(pal):
    atual.append([round(T(ini[k]), 2), w])
    ultimo = k + 1 == len(pal) or pal[k + 1][0] != i
    if ultimo or w[-1] in ".?!" or (len(atual) >= 4 and w[-1] in ":,;") or len(atual) >= 8:
        legs.append([atual[0][0], atual]); atual = []
legs = [[a, ws, min(legs[j + 1][0] if j + 1 < len(legs) else a + 2.5, a + 4.2)] for j, (a, ws) in enumerate(legs)]

# ---------- deixas ----------
def deixa(spec, cena_ini, k_ini):
    """'p12' começo do parágrafo; 'w:frase' quando a frase é dita (a partir da cena); '|+0.3' soma segundos; número = segundos."""
    extra = 0.0
    if "|" in spec:
        spec, e = spec.split("|"); extra = float(e)
    if spec.startswith("p"):
        t = pt(int(spec[1:]))
    elif spec.startswith("w:"):
        alvo = [norm(x) for x in spec[2:].split() if norm(x)]
        t = None
        for k in range(k_ini, len(pal) - len(alvo) + 1):
            if [pal[k + j][2] for j in range(len(alvo))] == alvo:
                t = T(ini[k]); break
        assert t is not None, f"deixa não achada: {spec}"
    else:
        return round(float(spec) + extra, 2)
    return round(max(0.12, t - cena_ini + extra), 2)

# ---------- mapa ----------
mapa = json.loads((REPO / "termometro" / "mapa_mundo.json").read_text())
def centro(d):
    melhor, pts, x, y = [], [], 0.0, 0.0
    for cmd, args in re.findall(r"([MmLlHhVvZz])([^MmLlHhVvZz]*)", d):
        nums = [float(v) for v in re.findall(r"-?\d+\.?\d*", args)]
        if cmd in "Mm":
            if len(pts) > len(melhor): melhor = pts
            pts = []
        if cmd in "MmLl":
            for j in range(0, len(nums) - 1, 2):
                if cmd.islower() and not (cmd == "m" and j == 0 and not pts and x == 0 and y == 0): x, y = x + nums[j], y + nums[j + 1]
                else: x, y = nums[j], nums[j + 1]
                pts.append((x, y))
        elif cmd in "Hh":
            for v in nums: x = x + v if cmd == "h" else v; pts.append((x, y))
        elif cmd in "Vv":
            for v in nums: y = y + v if cmd == "v" else v; pts.append((x, y))
    if len(pts) > len(melhor): melhor = pts
    xs, ys = [p[0] for p in melhor], [p[1] for p in melhor]
    return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
C = {c["a2"]: centro(c["d"]) for c in mapa["paises"]}
MAPA_DEFS = '<g id="mapa">' + "".join(f'<path d="{c["d"]}"/>' for c in mapa["paises"]) + "</g>"
EUA_D = next(c["d"] for c in mapa["paises"] if c["a2"] == "US")
BR_D = next(c["d"] for c in mapa["paises"] if c["a2"] == "BR")

def arco(a, b, cor, d, dur=1.0, alt=0.28):
    (x1, y1), (x2, y2) = C[a], C[b]
    mx, my = (x1 + x2) / 2, (y1 + y2) / 2 - abs(x2 - x1) * alt - 14
    return (f'<path class="arc" d="M{x1:.1f},{y1:.1f} Q{mx:.1f},{my:.1f} {x2:.1f},{y2:.1f}" stroke="{cor}" data-draw="{d}:1" data-dur="{dur}"/>'
            f'<circle class="pt" cx="{x1:.1f}" cy="{y1:.1f}" r="3.2" fill="{cor}" data-d="{d}"/>')

def mapa_svg(extra, destaque_eua=None, destaque_br=False):
    eua = f'<path class="eua" d="{EUA_D}" data-d="{destaque_eua}"/>' if destaque_eua is not None else ""
    br = f'<path class="brd" d="{BR_D}" data-d="0.3"/>' if destaque_br else ""
    return f'<svg class="mapa" viewBox="60 20 900 420"><use href="#mapa" class="terra"/>{eua}{br}{extra}</svg>'

VERM, VERDE, AMAR, AZUL = "#E5554A", "#3FCF8E", "#F2C14E", "#7CC3E0"
ORIG = ["BR", "MX", "AR", "DE", "GB", "FR", "ZA", "NG", "IN", "CN", "JP", "AU", "ID", "SA", "TR", "RU"]
ORIG = [o for o in ORIG if o in C]

# ---------- cenas ----------
def R(tag, cls, d, inner, extra=""):
    return f'<{tag} class="{cls} r" data-d="{d}" {extra}>{inner}</{tag}>'
def cnt(de, ate, dec, d, dur=1.4, pre="", suf=""):
    return f'<span class="cnt" data-de="{de}" data-ate="{ate}" data-dec="{dec}" data-d="{d}" data-dur="{dur}" data-pre="{pre}" data-suf="{suf}">{pre}{suf}</span>'

CSS_EXTRA = """
.cards.c5{grid-template-columns:repeat(5,1fr);gap:20px;width:1740px}.cards.c5 .card{padding:30px 24px 26px;min-height:350px}.cards.c5 h3{font-size:35px}.cards.c5 p{font-size:29px}.cards.c5 .card i{font-size:56px;top:12px;right:16px}
.cards.c2{grid-template-columns:1fr 1fr;width:1560px}.cards.c2 .card{min-height:270px;padding:36px 40px}.cards.c2 h3{font-size:50px}.cards.c2 p{font-size:38px}
.card.vd{border-color:#3FCF8E}.card.vd h3{color:#8FF0C0}.card.vm{border-color:#E5554A}.card.vm h3{color:#F0776C}
.cards .big{font-size:76px;font-weight:900;color:#F2C14E;line-height:1.05;margin:6px 0 10px}
.fluxo{display:flex;align-items:center;gap:26px;margin-top:14px}.fluxo .st{font-size:90px;font-weight:900;color:#F2C14E}
.barras.lg{width:1560px}.barras.lg .rot{width:520px;font-size:40px;font-weight:700;color:#EEF2F5}.barras.lg .val{width:250px;font-size:46px}
.lista.pq li{font-size:44px}.lista.pq{gap:16px}
.pais{fill:#F2C14E;stroke:#0E141B;stroke-width:.25}.tx{font-size:3.1px;font-weight:700;fill:#C9D3DE;text-anchor:middle}.tx.g{font-size:3.6px;fill:#fff;font-weight:900}.tx.am{fill:#F2C14E;font-weight:900;font-size:3.4px}
.zoom .terra{stroke-width:.2}.zoom .arc{stroke-width:.7}.anel{fill:none;stroke:#E5554A;stroke-width:.5}
.an.p{font-size:29px}.pm.amf{fill:#F2C14E}.lgraf.tr{stroke:#6C8098;filter:none;stroke-width:6}
"""


CSS_EXTRA += """
#leg span{font-size:56px;padding:14px 38px;max-width:1640px}
.cards.c3{grid-template-columns:repeat(3,1fr);width:1620px}.cards.c3 .card{min-height:300px}.cards.c3 h3{font-size:46px}.cards.c3 p{font-size:34px}
.duo{display:grid;grid-template-columns:auto 1fr;gap:70px;align-items:center;width:1660px}.duo .tx{display:flex;flex-direction:column;gap:24px;align-items:flex-start;text-align:left}
.emo{font-size:260px;line-height:1}.emo.g{font-size:360px}.emo.m{font-size:170px}
.emj{display:flex;gap:34px;align-items:flex-end;justify-content:center;flex-wrap:wrap}.emj span{font-size:130px;line-height:1;display:flex;flex-direction:column;align-items:center;gap:8px}.emj small{font-size:30px;font-weight:700;color:#C9D3DE}
.nota{display:inline-flex;flex-direction:column;align-items:center;justify-content:center;width:520px;height:240px;border-radius:18px;background:linear-gradient(135deg,#1F8A5B,#2FB07A 55%,#1A7550);border:5px solid #8FF0C0;color:#EFFFF6;font-weight:900;box-shadow:0 18px 50px rgba(0,0,0,.45)}
.nota b{font-size:120px;line-height:.95;color:#fff}.nota i{font-style:normal;font-size:30px;letter-spacing:6px}
.nota.m{width:380px;height:176px}.nota.m b{font-size:86px}.nota.m i{font-size:22px}
.nota.p{width:250px;height:116px;border-width:3px;border-radius:12px}.nota.p b{font-size:56px}.nota.p i{font-size:15px;letter-spacing:3px}
.nota.pp{width:158px;height:76px;border-width:3px;border-radius:9px}.nota.pp b{font-size:38px}.nota.pp i{display:none}
.notas{display:flex;gap:16px;flex-wrap:wrap;justify-content:center;max-width:1640px;align-items:center}
.tv{width:1180px;border-radius:34px;border:14px solid #2A3A4D;background:#0B1118;box-shadow:0 30px 80px rgba(0,0,0,.6);overflow:hidden}
.tv .tvb{background:#C8322B;color:#fff;font-weight:900;font-size:34px;letter-spacing:5px;padding:14px 34px;text-align:left}
.tv .man{padding:60px 50px 70px;font-size:86px;font-weight:900;line-height:1.08;color:#fff;text-align:left}.tv .man b{color:#F2C14E}
.pac{display:inline-flex;flex-direction:column;align-items:center;justify-content:center;border-radius:20px;background:linear-gradient(160deg,#E2A63A,#B8791F);color:#2A1A05;font-weight:900;box-shadow:0 16px 40px rgba(0,0,0,.45);width:270px;height:320px;font-size:66px}.pac small{font-size:30px}
.pac.p{width:226px;height:268px;font-size:54px}
.etq{display:inline-block;background:#F2C14E;color:#0E141B;font-weight:900;font-size:44px;padding:10px 26px;border-radius:12px}
.vs{font-size:90px;font-weight:900;color:#8A98A8}
.bigt{font-size:150px;font-weight:900;color:#F2C14E;line-height:1;letter-spacing:-4px}
.conta{display:flex;gap:26px;align-items:center;justify-content:center;flex-wrap:wrap}.conta .op{font-size:90px;font-weight:900;color:#F2C14E}
.bar.vmb{background:linear-gradient(90deg,#B93B32,#F0776C)!important}.vmt{color:#F0776C!important}
.fx{display:flex;gap:22px;align-items:center;justify-content:center;flex-wrap:wrap;max-width:1700px}.fx .st{font-size:70px;font-weight:900;color:#F2C14E}
"""
NOTA = lambda c="": f'<span class="nota {c}"><b>100</b><i>REAIS</i></span>'

CSS_EXTRA += """
.jornal{width:1360px;background:#F4EFE4;color:#1B1B1B;border-radius:6px;padding:40px 56px 44px;box-shadow:0 24px 70px rgba(0,0,0,.55);text-align:left;font-family:Georgia,'Times New Roman',serif;transform:rotate(-1.2deg)}
.jornal.b{transform:rotate(1deg)}.jornal .mh{display:flex;justify-content:space-between;align-items:baseline;border-bottom:4px double #1B1B1B;padding-bottom:12px;margin-bottom:22px}
.jornal .mh b{font-size:46px;letter-spacing:1px;font-weight:900}.jornal .mh span{font-size:28px;color:#555;font-family:Inter,Arial,sans-serif;font-weight:700}
.jornal .man{font-size:68px;line-height:1.08;font-weight:900}.jornal .man em{font-style:normal;background:#F2C14E;padding:0 8px}
.jornal .ft{margin-top:20px;font-size:24px;color:#6A6A6A;font-family:Inter,Arial,sans-serif}
.jornal.p{width:1180px;padding:28px 44px 30px}.jornal.p .man{font-size:50px}.jornal.p .mh b{font-size:36px}.jornal.p .mh span{font-size:24px}
.pilha{display:flex;flex-direction:column;gap:22px;align-items:center}
.linha{display:flex;align-items:center;gap:0;width:1700px;position:relative;margin:10px 0}.linha:before{content:"";position:absolute;left:0;right:0;top:50%;height:6px;background:#2A3A4D}
.marco{flex:1;display:flex;flex-direction:column;align-items:center;gap:10px;position:relative;z-index:1}.marco i{width:30px;height:30px;border-radius:50%;background:#2A3A4D;border:6px solid #0E141B}
.marco.on i{background:#F2C14E}.marco b{font-size:44px;color:#F2C14E;font-weight:900}.marco span{font-size:27px;color:#C9D3DE;max-width:260px;text-align:center;line-height:1.2}
.foto{width:780px;height:520px;object-fit:cover;object-position:40% 30%;border-radius:22px;filter:grayscale(1) contrast(1.05);box-shadow:0 26px 70px rgba(0,0,0,.6);border:4px solid #2A3A4D}.foto.p{width:600px;height:400px}
.vela{font-size:220px;line-height:1}.anos{font-size:64px;font-weight:900;color:#EEF2F5;letter-spacing:4px}
"""

def jornal(veic, data, man, d, cls="", ft="Tradução livre da manchete"):
    return f'<div class="jornal {cls} r" data-d="{d}"><div class="mh"><b>{veic}</b><span>{data}</span></div><div class="man">{man}</div><div class="ft">{ft}</div></div>'

def marcos(itens, D):
    return '<div class="linha">' + "".join(f'<div class="marco r{" on" if on else ""}" data-d="{d}"><i></i><b>{a}</b><span>{t}</span></div>' for a, t, d, on in itens) + "</div>"

CENAS = []
def cena(p, corpo):
    CENAS.append([p, corpo])

FOOL = "Fonte: The Motley Fool (jan/2026), ações da Berkshire de 1965 a 2025"

cena(0, lambda D: f'''<div class="col c">{R("div","k","0.15","SE VOCÊ TIVESSE INVESTIDO COM ELE EM 1965")}
 <div class="conta">{R("span","nota m","0.4","<b>1.000</b><i>DÓLARES</i>")}{R("span","op","0.9","→")}
 {R("div","bigt",D("w:hoje teria|-0.1"),cnt(1000,48500000,0,D("w:hoje teria"),2.2,"US$ ",""))}</div>
 {R("p","s lgs",D("w:quarenta e oito"),"hoje teria <b>US$ 48,5 milhões</b>")}
 {R("div","src","1.0",FOOL)}</div>''')

cena(1, lambda D: f'''<div class="col c"><div class="duo"><img class="foto r" data-d="0.1" src="foto.jpg"><div class="tx">{R("h1","h xl","0.35","Warren <b>Buffett</b>")}
 {R("div","anos",D("w:aos noventa"),"🕯️ 1930 – 2026")}{R("p","s lgs",D("w:aos noventa|0.3"),"morreu aos <b>96 anos</b>")}</div></div></div>''')

cena(2, lambda D: f'''<div class="col e">{R("div","k","0.2","NESTE VÍDEO")}
 <ul class="lista">{R("li","",D("w:quem ele foi"),"👤 Quem ele foi")}{R("li","",D("w:como ele ficou"),"💰 Como ele ficou tão rico")}{R("li","",D("w:e as lições"),"📚 As lições que ele deixou")}</ul>
 {R("div","faixa",D("w:o contrário"),"O <b>contrário</b> de tudo que o guru de internet te vende")}</div>''')

cena(3, lambda D: f'''<div class="col c fim"><div class="lg2 r" data-d="0.15">{LOGO}</div>{R("h1","h lg","0.3","Termômetro de Crise")}
 <div class="fx">{R("span","chip gr",D("w:deixa o like"),"👍 Deixa o like")}{R("span","insc",D("w:se inscreve"),"🔔 INSCREVA-SE")}</div>
 {R("p","s lgs",D("w:pra que mais gente"),"pra mais gente ter acesso à <b>temperatura do Brasil</b>")}</div>''')

cena(5, lambda D: f'''<div class="col c"><div class="pilha">
 {jornal("Berkshire Hathaway · comunicado","1º de dezembro de 2026","Berkshire anuncia a morte de <em>Warren E. Buffett</em>, seu presidente emérito","0.2","p")}
 {jornal("CNBC","1º de dezembro de 2026","Warren Buffett, o sábio bilionário dos investimentos, <em>morre aos 96 anos</em>",D("w:a berkshire hathaway"),"p b")}
 </div>{R("span","chip",D("p7"),"Causa da morte não divulgada")}</div>''')

cena(8, lambda D: f'''<div class="col c"><div class="duo"><img class="foto r" data-d="0.1" src="foto2.jpg" style="filter:none;object-position:40% 25%"><div class="tx">{R("h2","h lg","0.35","🏆 O maior investidor<br><b>de todos os tempos</b>")}
 {R("p","s lgs",D("p9"),"Mas a história começa <b>bem pequena</b>")}</div></div></div>''')

cena(10, lambda D: f'''<div class="col c"><div class="duo">{R("div","emo g","0.15","🇺🇸")}
 <div class="tx">{R("div","k","0.25","1930")}{R("h2","h lg",D("w:omaha"),"Omaha, <b>Nebraska</b>")}
 {R("p","s lgs",D("w:uma cidade do interior"),"uma cidade do <b>interior dos Estados Unidos</b>")}</div></div></div>''')

cena(11, lambda D: f'''<div class="col c">{R("div","k","0.2","QUANDO CRIANÇA, DE PORTA EM PORTA")}
 <div class="emj">{R("span","",D("w:chiclete"),"🍬<small>chiclete</small>")}{R("span","",D("w:garrafa"),"🥤<small>refrigerante</small>")}{R("span","",D("w:de porta em porta"),"🚪<small>porta em porta</small>")}</div></div>''')

cena(12, lambda D: f'''<div class="col c"><div class="duo">{R("div","emo","0.15","📈")}
 <div class="tx">{R("div","bigt","0.3","11 anos")}{R("h2","h md","0.5","a <b>primeira ação</b> da vida")}
 {R("p","s lgs",D("p13"),"e se arrependeu: <b>vendeu cedo demais</b> 😬")}</div></div>
 {R("div","src","1.0","Fonte: Forbes Brasil (set/2026). Ações da Cities Service, empresa de energia.")}</div>''')

cena(14, lambda D: f'''<div class="col c">{R("div","k am","0.2","A PRIMEIRA LIÇÃO")}{R("h1","h xl","0.4","Paciência")}
 {R("div","faixa",D("w:e ele aprendeu"),"aprendida <b>perdendo</b>")}</div>''')

cena(15, lambda D: f'''<div class="col c"><div class="duo">{R("div","emo","0.15","🎓")}
 <div class="tx">{R("div","k","0.25","O PROFESSOR")}{R("h2","h lg","0.4","Benjamin <b>Graham</b>")}
 {R("p","s lgs",D("w:o professor que criou"),"criou a ideia de <b>investir em valor</b>")}</div></div></div>''')

cena(16, lambda D: f'''<div class="col c">{R("div","k","0.2","INVESTIR EM VALOR, EM UMA FRASE")}
 <div class="conta">{R("span","chip gr",D("w:uma empresa boa"),"🏢 Empresa boa")}{R("span","op",D("w:por um preço"),"+")}{R("span","chip gr",D("w:por um preço"),"🏷️ Preço menor do que vale")}{R("span","op",D("w:e esperar"),"+")}{R("span","chip am",D("w:e esperar"),"⏳ Esperar")}</div>
 <div class="cards c2">{R("div","card vm",D("p17"),"<h3>❌ Não é</h3><p>apostar no que vai subir amanhã</p>")}{R("div","card vd",D("p18"),"<h3>✅ É</h3><p>entender o negócio</p>")}</div></div>''')

cena(19, lambda D: f'''<div class="col c">{R("div","k","0.2","A LINHA DO TEMPO")}
 {marcos([("1930","nasce em Omaha","0.3",False),("1941","primeira ação, aos 11","0.5",False),("1956","sociedade com família e amigos",D("w:aos vinte e cinco"),True),("1965","assume a Berkshire",D("p20"),True)], D)}
 {R("div","faixa",D("w:fábrica de tecidos"),"🏭 Berkshire Hathaway: uma <b>fábrica de tecidos quebrando</b>")}
 {R("div","src","1.0","Fontes: B3 Bora Investir (set/2026) e Forbes Brasil (set/2026)")}</div>''')

cena(21, lambda D: f'''<div class="col c">{R("h2","h lg","0.2","A fábrica velha virou<br><b>uma das maiores empresas do mundo</b>")}
 <div class="emj">{R("span","",D("w:seguradora"),"🛡️<small>seguradora</small>")}{R("span","",D("w:ferrovia"),"🚂<small>ferrovia</small>")}{R("span","",D("w:empresa de energia"),"⚡<small>energia</small>")}{R("span","",D("w:fábrica de doces"),"🍫<small>doces</small>")}</div>
 <div class="chips">{R("span","chip",D("w:a coca-cola|-0.2"),"sócia da Coca-Cola")}{R("span","chip",D("w:a apple"),"da Apple")}{R("span","chip",D("w:o bank of"),"do Bank of America")}</div></div>''')

cena(23, lambda D: f'''<div class="col c">{R("h2","h md","0.2","Rendimento médio por ano, de <b>1965 a 2025</b>")}
 <div class="barras lg">
  <div class="lin r" data-d="{D("p24")}"><span class="rot">Ações da Berkshire</span><div class="tr"><div class="bar" data-w="100" data-d="{D("p24|0.3")}" data-dur="1.2"></div></div><span class="val">19,8%</span></div>
  <div class="lin r" data-d="{D("p25")}"><span class="rot">Bolsa americana (S&amp;P 500)</span><div class="tr"><div class="bar cz" data-w="53" data-d="{D("p25|0.3")}" data-dur="1.0"></div></div><span class="val">10,5%</span></div>
 </div>
 {R("div","src","1.0","Fonte: Morningstar, sobre a carta anual da Berkshire (fev/2026)")}</div>''')

cena(26, lambda D: f'''<div class="col c">{R("h1","h xl","0.2","Parece pouca <b>diferença</b>?")}
 {R("div","faixa",D("p27"),"É aí que entram os <b>juros compostos</b> 🔁")}
 <div class="conta">{R("span","nota p",D("p28"),"<b>1.000</b><i>DÓLARES</i>")}{R("span","op",D("w:sessenta anos"),"60 anos →")}{R("span","bigt",D("w:transformou mil"),"US$ 48,5 milhões")}</div>
 {R("div","src","1.0",FOOL)}</div>''')

cena(29, lambda D: f'''<div class="col c">{R("div","k","0.2","NO DIA EM QUE ELE MORREU, A BERKSHIRE VALIA")}
 {R("div","bigt",D("w:um vírgula"),"US$ 1,2 trilhão")}{R("div","src","1.0","Fonte: CNBC (1º/12/2026)")}</div>''')

cena(30, lambda D: f'''<div class="col c"><div class="emo m r" data-d="0.15">🙋</div>{R("h1","h xl","0.3","Ele também <b>errou</b>")}
 {R("div","faixa",D("w:coisa que guru"),"E falava dos erros <b>em público</b>. Guru nenhum faz isso.")}</div>''')

cena(31, lambda D: f'''<div class="col c"><div class="duo">{R("div","emo","0.15","🏭")}
 <div class="tx">{R("div","k vm","0.25","ERRO Nº 1, NAS PALAVRAS DELE")}{R("h2","h lg","0.4","Comprar a própria <b>Berkshire</b>")}
 {R("p","s lgs",D("w:o negócio de tecido"),"o negócio de tecido <b>estava morrendo</b>")}</div></div></div>''')

cena(32, lambda D: f'''<div class="col c"><div class="pilha">
 {jornal("Al Jazeera","15 de fevereiro de 2013","Buffett investe na <em>gigante do ketchup</em> Heinz, ao lado da <em>3G Capital</em>","0.2","p")}
 {jornal("Fortune","25 de fevereiro de 2019","Warren Buffett diz que <em>pagou caro demais</em> pela Kraft Heinz",D("p33"),"p b")}
 </div><div class="chips">{R("span","chip am","0.6","🇧🇷 3G Capital: empresários brasileiros · Heinz por US$ 23,3 bilhões")}</div></div>''')

cena(34, lambda D: f'''<div class="col c">{R("h1","h xl","0.2","O maior investidor do mundo<br><b>errou, e contou</b>")}</div>''')

cena(35, lambda D: f'''<div class="col c">{jornal("CNN Money","23 de setembro de 2008","A Berkshire de Buffett <em>investe US$ 5 bilhões</em> no Goldman Sachs","0.2")}
 <div class="chips">{R("span","chip vm",D("w:em pânico"),"😱 Mercado em pânico")}{R("span","chip gr",D("w:ele fez o contrário"),"🧘 Ele fez o contrário")}</div>
 {R("div","faixa",D("p36"),"Não comprou no topo. <b>Comprou no medo.</b>")}</div>''')

cena(37, lambda D: f'''<div class="col c">{R("div","k","0.2","UM DETALHE QUE POUCA GENTE SABE")}
 <div class="duo">{R("div","emo","0.3","⏳")}<div class="tx">{R("h2","h lg","0.5","A maior parte da fortuna veio<br><b>depois dos 60 anos</b>")}
 {R("p","s lgs",D("p38"),"o tempo trabalhando, <b>ano depois de ano</b>")}</div></div></div>''')

cena(39, lambda D: f'''<div class="col c"><div class="duo"><img class="foto p r" data-d="0.1" src="foto3.jpg" style="filter:none;object-position:45% 25%"><div class="tx">{R("div","k","0.2","FORTUNA ESTIMADA")}{R("div","bigt",D("w:cento e quarenta"),"+ US$ 140 bi")}
 {R("p","s lgs",D("p41"),"e viveu quase a vida inteira <b>de um jeito simples</b>")}</div></div>
 {R("div","src","1.0","Fonte: B3 Bora Investir (set/2026)")}</div>''')

cena(42, lambda D: f'''<div class="col c">{R("div","k","0.2","O BILIONÁRIO MAIS SIMPLES DO MUNDO")}
 <div class="emj">{R("span","","0.3","🏠<small>a mesma casa desde 1958</small>")}{R("span","",D("p43"),"🌾<small>longe de Wall Street</small>")}{R("span","",D("p44"),"🍔<small>hambúrguer</small>")}{R("span","",D("w:tomava refrigerante"),"🥤<small>refrigerante</small>")}</div></div>''')

cena(45, lambda D: f'''<div class="col c"><div class="duo">{R("div","emo","0.15","🤝")}
 <div class="tx">{R("h2","h lg","0.3","Prometeu doar <b>quase tudo</b>")}
 {R("p","s lgs",D("p46"),"desde 2006, <b>dezenas de bilhões</b> doados")}{R("p","s",D("w:e a maior parte"),"o resto vai para fundações da família")}</div></div>
 {R("div","src","1.0","Fontes: Diário de Notícias / Reuters (2025) e BP Money (nov/2026)")}</div>''')

cena(47, lambda D: f'''<div class="col c">{R("h2","h md","0.2","Agora compara")}
 <div class="cards c2">{R("div","card vm",D("p48"),"<h3>📱 O guru</h3><p>carro, viagem, print de lucro e “fica rico rápido”</p>")}
 {R("div","card vd",D("p49"),"<h3>🧓 O maior investidor da história</h3><p>o cara mais sem graça da sala. O segredo? <b>Paciência.</b></p>")}</div></div>''')

cena(50, lambda D: f'''<div class="col c">{jornal("Fortune","30 de dezembro de 2017","Warren Buffett acaba de <em>ganhar uma aposta</em> de US$ 1 milhão","0.2")}
 {R("p","s lgs",D("p51"),"Em 2007 ele apostou contra um <b>gestor profissional</b>")}</div>''')

cena(52, lambda D: f'''<div class="col c">{R("h2","h md","0.2","A aposta: <b>10 anos</b>, de 2008 a 2017")}
 <div class="cards c2">{R("div","card vd","0.4","<h3>💲 Buffett</h3><p>um fundo simples que só copia a bolsa americana, com taxa baixinha</p>")}
 {R("div","card vm",D("w:uma seleção de fundos"),"<h3>🎩 Os especialistas</h3><p>fundos caros, escolhidos a dedo</p>")}</div></div>''')

cena(53, lambda D: f'''<div class="col c">{R("h2","h md","0.2","Rendimento por ano, já com as taxas")}
 <div class="barras lg">
  <div class="lin r" data-d="{D("p53")}"><span class="rot">Fundo simples (Buffett)</span><div class="tr"><div class="bar" data-w="100" data-d="{D("p53|0.3")}" data-dur="1.0"></div></div><span class="val">7,1%</span></div>
  <div class="lin r" data-d="{D("p54")}"><span class="rot">Fundos dos especialistas</span><div class="tr"><div class="bar vmb" data-w="31" data-d="{D("p54|0.3")}" data-dur="1.0"></div></div><span class="val vmt">2,2%</span></div>
 </div>
 {R("div","faixa",D("p55"),"Buffett ganhou com folga e <b>doou o prêmio</b> 🎗️")}
 {R("div","src","1.0","Fonte: Long Now Foundation e Kiplinger, resultado da aposta (2008 a 2017)")}</div>''')

cena(56, lambda D: f'''<div class="col c">{R("div","k am","0.2","A LIÇÃO DA APOSTA")}{R("h2","h lg","0.4","Simples e barato <b>bate</b><br>complicado e caro")}
 {R("div","faixa",D("p57"),"Quem cobra caro pra prometer muito fica com <b>a maior parte do seu ganho</b>")}</div>''')

cena(58, lambda D: f'''<div class="col c">{R("h1","h lg","0.2","As lições do Buffett pra quem<br>ganha em <b>real</b> 🇧🇷")}</div>''')

cena(59, lambda D: f'''<div class="col c">{R("div","k am","0.2","LIÇÃO 1")}{R("h2","h lg","0.35","Regra nº 1: <b>não perder dinheiro</b>")}
 {R("p","s lgs",D("p60"),"Regra nº 2: não esquecer a regra nº 1")}
 {R("div","faixa",D("p61"),"Antes de quanto rende, pensa em <b>quanto você pode perder</b>")}</div>''')

cena(62, lambda D: f'''<div class="col c">{R("div","k am","0.2","LIÇÃO 2")}{R("h2","h lg","0.35","Só coloca dinheiro<br>no que você <b>entende</b>")}
 {R("div","faixa",D("p63"),"Não sabe explicar em uma frase? <b>É aposta, não investimento.</b>")}</div>''')

cena(64, lambda D: f'''<div class="col c">{R("div","k am","0.2","LIÇÃO 3")}{R("h1","h xl","0.35","Paciência ⏳")}
 {R("div","faixa",D("p65"),"A bolsa transfere dinheiro dos <b>impacientes</b> para os <b>pacientes</b>")}</div>''')

cena(67, lambda D: f'''<div class="col c">{R("div","k am","0.2","LIÇÃO 4")}{R("h2","h lg","0.35","Medo e ganância <b>andam ao contrário</b>")}
 <div class="cards c2">{R("div","card vm",D("p68"),"<h3>🤩 Todo mundo eufórico</h3><p>cuidado</p>")}{R("div","card vd",D("p69"),"<h3>😨 Todo mundo com medo</h3><p>hora de estudar com calma</p>")}</div></div>''')

cena(70, lambda D: f'''<div class="col c">{R("div","k am","0.2","LIÇÃO 5")}{R("h2","h lg","0.35","Custo <b>importa</b>")}
 {R("div","faixa",D("p71"),"Taxa alta, ano após ano, <b>come o seu rendimento</b>")}</div>''')

cena(72, lambda D: f'''<div class="col c"><ul class="lista">{R("li","",D("p72"),"🔓 Nenhuma é segredo")}{R("li","",D("p73"),"💸 Nenhuma custa R$ 2 mil num curso")}{R("li","",D("p74"),"🚫 Nenhuma promete ficar rico rápido")}</ul>
 {R("div","faixa",D("p75"),"Talvez por isso <b>tão pouca gente segue</b>")}</div>''')

cena(76, lambda D: f'''<div class="col c">{R("h1","h lg","0.25","Qual lição faz mais falta<br><b>pra você</b>?")}
 <div class="fx">{R("span","chip am","0.6","1")}{R("span","chip am","0.8","2")}{R("span","chip am","1.0","3")}{R("span","chip am","1.2","4")}{R("span","chip am","1.4","5")}</div>
 {R("p","s",D("p77"),"Comenta o número aqui embaixo 👇")}</div>''')

cena(78, lambda D: f'''<div class="col c"><img class="foto p r" data-d="0.1" src="foto.jpg">{R("h2","h lg","0.35","🕯️ Warren Buffett · <b>1930 – 2026</b>")}
 {R("div","faixa",D("w:tempo e paciência"),"Tempo e paciência valem mais do que <b>qualquer atalho</b>")}</div>''')

cena(79, lambda D: f"""<div class="col c fim"><div class="lg2 r" data-d="0.2">{LOGO}</div>{R("h1","h lg","0.5","Termômetro de Crise")}
 {R("div","insc","0.9","INSCREVA-SE")}{R("p","s pq",D("p79"),"Conteúdo educativo. Não é recomendação de investimento.")}
 {R("div","bordao",D("p81"),"Sem alarde. Eu sou só o termômetro!")}</div>""")

LOGO = '''<svg viewBox="24 44 152 100"><g fill="none" stroke-width="18"><path d="M 38.06 117.3 A 62 62 0 0 1 48.3 85.78" stroke="#3B82C4"/><path d="M 51.48 81.4 A 62 62 0 0 1 78.29 61.93" stroke="#7CC3E0"/><path d="M 83.43 60.25 A 62 62 0 0 1 116.57 60.25" stroke="#F2C14E"/><path d="M 121.71 61.93 A 62 62 0 0 1 148.52 81.4" stroke="#EE8A3C"/><path d="M 151.7 85.78 A 62 62 0 0 1 161.94 117.3" stroke="#E5554A"/></g><line x1="100" y1="120" x2="120.44" y2="76.57" stroke="#EEF2F5" stroke-width="9" stroke-linecap="round"/><circle cx="100" cy="120" r="12" fill="#EEF2F5"/></svg>'''

# monta as cenas com tempos
cenas = []
for j, (p, f) in enumerate(CENAS):
    a = pt(p) - 0.25 if j else 0.0
    b = pt(CENAS[j + 1][0]) - 0.25 if j + 1 < len(CENAS) else TOTAL
    k_ini = prim[p]
    corpo = f(lambda spec, a=a, k=k_ini: deixa(spec, a, k))
    cenas.append({"a": round(a, 2), "b": round(b, 2), "h": corpo})

# capítulos (cartão durante a pausa)
caps = []
for n, ((pi, nome), c) in enumerate(zip(CAPS, cortes), 1):
    ini_pausa = T(c) - PAUSA
    caps.append({"a": round(ini_pausa, 2), "b": round(ini_pausa + PAUSA, 2), "n": n, "nome": nome})
# cena não muda durante o cartão: a cena anterior termina no começo da pausa
for cn in cenas:
    for cp in caps:
        if abs(cn["b"] - (cp["b"] - 0.25)) < 0.6: cn["b"] = cp["a"]
        if abs(cn["a"] - (cp["b"] - 0.25)) < 0.6: cn["a"] = round(cp["b"] - 0.05, 2)

CTA = [(caps[2]["b"] + 3.0, "Tá entendendo? Então", "INSCREVA-SE", "v"), (caps[4]["b"] + 3.0, "Curtiu até aqui?", "👍 DEIXA O LIKE", "a"),
       (caps[6]["b"] + 3.0, "Não perde o próximo:", "🔔 INSCREVA-SE", "v")]
dados = {"cta": [{"a": round(t, 2), "b": round(t + 5.2, 2), "tx": tx, "bt": bt, "cor": cor} for t, tx, bt, cor in CTA], "T": round(TOTAL, 2), "cenas": [{"a": c["a"], "b": c["b"]} for c in cenas], "caps": caps, "legs": legs}
tpl = (P / "modelo.html").read_text().replace("</style>", CSS_EXTRA + "</style>", 1)
saida = tpl.replace("/*DADOS*/", json.dumps(dados, ensure_ascii=False)).replace("<!--MAPA-->", MAPA_DEFS).replace("<!--LOGO-->", LOGO)
saida = saida.replace("<!--CENAS-->", "\n".join(f'<section class="cena" id="c{j}">{c["h"]}</section>' for j, c in enumerate(cenas)))
(P / "video.html").write_text(saida)
(P / "tempos.json").write_text(json.dumps({"cta": [round(t, 2) for t, *_ in CTA], "T": TOTAL, "cenas": [(c["a"], c["b"]) for c in cenas], "caps": caps, "paragrafos": [round(pt(i), 2) for i in range(NP)]}, ensure_ascii=False, indent=1))
print(f"total {TOTAL:.1f}s = {int(TOTAL//60)}:{TOTAL%60:04.1f}; cenas {len(cenas)}; legendas {len(legs)}")



