"""Avisa sobre editais de projetos (fomento, desafios, prêmios) que combinam com o portfólio da Glautech.

  python editais.py            envia os novos
  python editais.py simular    mostra todas as notas na tela, sem enviar
"""
import html, json, os, re, sys, time, urllib.parse
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

import robo

PASTA = Path(__file__).resolve().parent
CFG = json.loads((PASTA / "editais.json").read_text(encoding="utf-8"))
VISTOS = PASTA / "estado-editais" / "vistos.json"
ESTADOS = {"acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM", "bahia": "BA", "ceara": "CE", "distrito federal": "DF",
           "espirito santo": "ES", "goias": "GO", "maranhao": "MA", "mato grosso": "MT", "mato grosso do sul": "MS", "para": "PA",
           "paraiba": "PB", "parana": "PR", "pernambuco": "PE", "piaui": "PI", "rio de janeiro": "RJ", "rio grande do norte": "RN",
           "rio grande do sul": "RS", "rondonia": "RO", "roraima": "RR", "santa catarina": "SC", "sao paulo": "SP", "sergipe": "SE", "tocantins": "TO"}
VAZIAS = set("de da do das dos e em a o as os para com no na nos nas edital chamada publica publico programa edicao ciclo fase 2026 2027".split())


class Pagina(HTMLParser):
    """Texto visível, título (h1) e links com o texto de cada um."""
    def __init__(self):
        super().__init__()
        self.partes, self.links, self.titulos, self.titulo = [], [], [], ""
        self.pular, self.link, self.em = 0, None, set()

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "nav", "footer", "svg"):
            self.pular += 1
        elif tag == "a":
            self.link = [dict(attrs).get("href") or "", ""]
            self.links.append(self.link)
        elif tag in ("h1", "h2", "title"):
            self.em.add(tag)
            if tag != "title":
                self.titulos.append([tag, ""])
        self.partes.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "nav", "footer", "svg"):
            self.pular = max(0, self.pular - 1)
        elif tag == "a":
            self.link = None
        self.em.discard(tag)
        self.partes.append(" ")

    def handle_data(self, d):
        if "title" in self.em:
            self.titulo = self.titulo or d.strip()
            return
        if self.link is not None:
            self.link[1] += " " + d
        if self.pular:
            return
        self.partes.append(d)
        if self.em & {"h1", "h2"}:
            self.titulos[-1][1] += d


def abrir(url):
    p = Pagina()
    p.feed(robo.baixar(url))
    return p


def limpo(t):
    return " ".join(str(t).split())


def acha(termos, texto):
    return [t for t in termos if re.search(r"(?<![a-z0-9])(?:" + t + r")(?![a-z0-9])", texto)]


def listar(fonte):
    links = {}
    for href, texto in abrir(fonte["pagina"]).links:
        url = urllib.parse.urljoin(fonte["pagina"], href).split("?")[0].split("#")[0]
        if fonte.get("ignorar") and re.search(fonte["ignorar"], url):
            continue
        if re.search(fonte["links"], url) and url.rstrip("/") != fonte["pagina"].rstrip("/"):
            url = url.replace("http://", "https://").rstrip("/")
            links[url] = max(links.get(url, ""), limpo(texto), key=len)
    if not links:
        raise RuntimeError("nenhum edital na página (mudou de formato?)")
    return links


def prazo_de(texto, hoje):
    """(data, encerrado). Usa 'em N dias' ou datas perto de 'até/prazo/inscrições'."""
    t = robo.simples(texto)
    if m := re.search(r"em (\d{1,3}) dias?", t[:900]):
        return hoje + timedelta(days=int(m[1])), False
    for n, mes in enumerate("janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split(), 1):
        t = re.sub(rf"\b(\d{{1,2}})o? de {mes} de (20\d\d)", rf"\1/{n}/\2", t)
    datas = []
    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b", t):
        try:
            d = date(int(m[3]), int(m[2]), int(m[1]))
        except ValueError:
            continue
        antes = t[max(0, m.start() - 70):m.start()]
        datas.append((d, bool(re.search(r"ate|prazo|inscric|submiss|encerr", antes))))
    fortes = [d for d, f in datas if f and d >= hoje]
    if fortes:
        return min(fortes), False
    return None, bool(datas) and all(d < hoje for d, _ in datas)


def local(cabeca, fonte):
    """'minas', 'nacional' ou o nome de outro estado."""
    t = robo.simples(cabeca)
    if m := re.search(r"· ([A-Z]{2})\b", cabeca[:70]):
        return "minas" if m[1] == "MG" else next((n for n, uf in ESTADOS.items() if uf == m[1]), "nacional")
    if "minas gerais" in t or "juiz de fora" in t or re.search(r"\bMG\b", cabeca):
        return "minas"
    if fonte.get("local"):
        return "minas" if "minas" in fonte["local"] else "nacional"
    if re.search(r"\bnacional\b|todo o (brasil|pais)", t):
        return "nacional"
    for nome, uf in ESTADOS.items():
        if re.search(rf"\b{uf}\b", cabeca) or (nome != "para" and re.search(rf"\b{nome}\b", t)):
            return nome
    return "nacional"


def avaliar(url, texto_link, fonte, hoje):
    p = abrir(url)
    texto = limpo("".join(p.partes))
    if fonte["cortar_apos"] and fonte["cortar_apos"] in texto:
        texto = texto[:texto.index(fonte["cortar_apos"])]
    tem_h1 = any(tag == "h1" and limpo(x) for tag, x in p.titulos)
    h = next((limpo(x) for tag, x in sorted(p.titulos, key=lambda t: t[0])
              if limpo(x) and (tag == "h1" or tem_h1) and not re.match(r"(?i)portal enap", limpo(x))), "")
    titulo = h or (texto_link if len(texto_link) > 15 else "") or re.split(r" [|·-] ", p.titulo)[0]
    onde = texto.find(titulo) if titulo else -1
    corpo = texto[max(0, onde):][:5000]
    t_titulo, t_corpo = robo.simples(titulo), robo.simples(corpo)
    nota, combina = 0, []
    for area in CFG["portfolio"]:
        no_titulo, no_corpo = acha(area["termos"], t_titulo), acha(area["termos"], t_corpo)
        if no_titulo or no_corpo:
            nota += (3 if no_titulo else 0) + min(2, len(no_corpo))
            combina.append((len(no_titulo) * 3 + len(no_corpo), area["nome"]))
    if acha(["startups?", "inovacao aberta", "subvencao", "empresas de tecnologia"], t_corpo):
        nota += 1
    fora = acha(CFG["fora_do_perfil"], t_titulo)
    nota += fonte.get("bonus", 0) - 5 * len(fora)
    previsto = bool(re.search(r"\bprevisto$", robo.simples(texto[max(0, onde - 12):max(0, onde)])))
    prazo, encerrado = prazo_de(texto[max(0, onde - 60):][:6000], hoje)
    if re.search(r"inscricoes encerradas|status:? encerrad|\bfinalizado\b", t_corpo[:1500]):
        encerrado = True
    so_universidade = bool(re.search(r"(?<!,) ICT ?Ver mais$", texto_link))
    return {"previsto": previsto, "so_universidade": so_universidade, "sem_prazo": bool(fonte.get("exigir_prazo")) and not prazo, "titulo": titulo[:170], "url": url, "fonte": fonte["nome"], "nota": nota, "prazo": prazo and prazo.isoformat(),
            "encerrado": encerrado, "local": local(texto_link + " " + corpo[:450], fonte),
            "combina": [n for _, n in sorted(combina, reverse=True)[:3]]}


def serve(e):
    if e["encerrado"] or e["so_universidade"] or e["sem_prazo"] or e["local"] not in ("minas", "nacional"):
        return False
    return e["nota"] >= (CFG["nota_minima_minas"] if e["local"] == "minas" else CFG["nota_minima"])


def palavras(titulo):
    return {p for p in re.findall(r"[a-z0-9]+", robo.simples(titulo)) if p not in VAZIAS and len(p) > 1}


def marcas(titulo):
    """Nomes próprios com maiúscula no meio, como InovaCAR: se coincidem, é o mesmo edital."""
    return set(re.findall(r"\b[A-Z][a-z]+[A-Z]\w*", titulo))


def repetido(titulo, outros):
    if any(marcas(titulo) & marcas(o) for o in outros):
        return True
    a = palavras(titulo)
    return any(a and b and len(a & b) / min(len(a), len(b)) >= 0.7 and len(a & b) >= min(2, len(a), len(b))
               for b in map(palavras, outros))


def texto_de(e):
    x = html.escape
    prazo = "🔜 previsto, ainda não abriu" if e["previsto"] else f"⏳ até {date.fromisoformat(e['prazo']):%d/%m/%Y}" if e["prazo"] else "⏳ prazo: confira no edital"
    return (f"{'⭐ ' if e['local'] == 'minas' else ''}<b>{x(e['titulo'])}</b>\n{prazo} · "
            f"{'Minas Gerais' if e['local'] == 'minas' else 'Nacional'}\n"
            f"🧩 {x('; '.join(e['combina']) or 'inovação em geral')}\n{x(e['url'])}")


def main():
    simular = "simular" in sys.argv
    if not simular and not (os.getenv("TELEGRAM_TOKEN") and os.getenv("TELEGRAM_CHAT_ID")):
        sys.exit("Faltam TELEGRAM_TOKEN e TELEGRAM_CHAT_ID.")
    hoje = datetime.now(timezone(timedelta(hours=-3))).date()
    est = json.loads(VISTOS.read_text()) if VISTOS.exists() else {"urls": {}, "titulos": [], "previstos": []}
    bons, falhas = [], []
    for fonte in CFG["fontes"]:
        try:
            links = listar(fonte)
        except Exception as e:
            falhas.append(f"{fonte['nome']}: {type(e).__name__} {e}")
            continue
        novos = {u: t for u, t in links.items() if u not in est["urls"] or u in est["previstos"]}
        print(f"\n{fonte['nome']}: {len(links)} editais, {len(novos)} ainda não avaliados", flush=True)
        for url, t in novos.items():
            try:
                e = avaliar(url, t, fonte, hoje)
            except Exception as erro:  # tenta de novo amanhã
                print(f"   ?  {url}: {type(erro).__name__}")
                continue
            ok = serve(e)
            print(f"  {'✔' if ok else ' '} {e['nota']:3} {e['local'][:9]:9} {e['prazo'] or '-':10} {'encerrado ' if e['encerrado'] else ''}{'previsto ' if e['previsto'] else ''}{'só ICT ' if e['so_universidade'] else ''}{e['titulo'][:95]}")
            est["urls"][url] = hoje.isoformat()
            era_previsto = url in est["previstos"]
            if e["previsto"]:
                if era_previsto:
                    continue
                est["previstos"].append(url)
                ok = ok and e["local"] == "minas"
            elif era_previsto:
                est["previstos"].remove(url)
                est["titulos"] = [t for t in est["titulos"] if not repetido(e["titulo"], [t])]
            if ok:
                bons.append(e)
            time.sleep(1)
    unicos = []
    for e in bons:
        if not repetido(e["titulo"], est["titulos"] + [u["titulo"] for u in unicos]):
            unicos.append(e)
    unicos.sort(key=lambda e: (e["previsto"], e["local"] != "minas", -e["nota"]))
    vao, ficam = unicos[:CFG["maximo_por_resumo"]], unicos[CFG["maximo_por_resumo"]:]
    for e in ficam:  # voltam amanhã
        est["urls"].pop(e["url"], None)
        est["previstos"] = [u for u in est["previstos"] if u != e["url"]]
    print(f"\nCombinam: {len(unicos)} · falhas: {falhas or 'nenhuma'}")
    if vao:
        blocos = [f"🚀 <b>{len(unicos)} editais de projetos que combinam com a Glautech</b>"] + [texto_de(e) for e in vao]
        if ficam:
            blocos.append(f"Mais {len(ficam)} vêm no próximo aviso.")
        blocos.append("Confira prazo e regras na página oficial antes de se inscrever.")
        partes = [""]
        for b in blocos:
            if len(partes[-1]) + len(b) > 3800:
                partes.append("")
            partes[-1] += ("\n\n" if partes[-1] else "") + b
        for p in partes:
            print("\n" + p) if simular else robo.enviar(p)
    if not simular:
        est["titulos"] = (est["titulos"] + [e["titulo"] for e in vao])[-400:]
        VISTOS.parent.mkdir(exist_ok=True)
        VISTOS.write_text(json.dumps(est, ensure_ascii=False))
    if falhas:
        sys.exit("Fontes com problema: " + "; ".join(falhas))


if __name__ == "__main__":
    main()
