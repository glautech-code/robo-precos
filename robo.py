"""Robô caçador de erro de preço: câmeras e violões. Só usa a biblioteca padrão do Python 3.10+.

  python robo.py             uma rodada
  python robo.py loop        roda sem parar, a cada 3 minutos
  python robo.py simular     mostra na tela, sem enviar nem marcar como visto
  python robo.py teste       manda uma mensagem de teste no Telegram
"""
import html, json, os, re, sys, time, unicodedata, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

PASTA = Path(__file__).resolve().parent
CFG = json.loads((PASTA / "config.json").read_text(encoding="utf-8"))
ESTADO = PASTA / "estado" / "vistos.json"
NUM = r"(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)"


def simples(t):
    t = unicodedata.normalize("NFD", str(t).lower())
    return " ".join("".join(c for c in t if unicodedata.category(c) != "Mn").split())


def contem(texto, termo):
    # Termo que termina em letra/número curto ("nikon d", "sony a7") aceita sufixo: "nikon d7500".
    fim = r"" if re.search(r" [a-z]{1,2}\d?$", termo) else r"(?![a-z0-9])"
    return re.search(r"(?<![a-z0-9])" + re.escape(termo) + fim, texto) is not None


def numero(v):
    if isinstance(v, (int, float)):
        return float(v)
    v = re.sub(r"[^\d.,]", "", str(v or ""))
    if "," in v:
        v = v.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", v):
        v = v.replace(".", "")
    try:
        return float(v)
    except ValueError:
        return None


def reais(v):
    return "R$ " + f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def precos(texto):
    """(preço, preço antigo). Ignora parcela, cupom, frete, cashback e 'R$ 50 OFF'."""
    m = re.search(r"\bde:?\s*R\$\s*" + NUM + r"\s*(?:,?\s*por|→|->)\s*:?\s*(?:apenas\s*)?R\$\s*" + NUM, texto, re.I)
    if m and numero(m[1]) > numero(m[2]):
        return numero(m[2]), numero(m[1])
    for m in re.finditer(r"R\$\s*" + NUM, texto):
        antes = simples(texto[max(0, m.start() - 22):m.start()])
        depois = simples(texto[m.end():m.end() + 14])
        if (re.search(r"\d+\s*x\s*(de)?$|(cupom|frete|economize|cashback|acima de|minim[ao]( de)?|desconto de|parcelas? de)[ :]*$", antes)
                or re.match(r"(off|de desconto|de cashback|de volta)", depois)):
            continue
        return numero(m[1]), None
    return None, None


def baixar(url, dados=None, cab=None):
    req = urllib.request.Request(url, data=dados, headers={
        "User-Agent": "Mozilla/5.0 (compatible; robo-precos-pessoal/1.0)", "Accept-Language": "pt-BR", **(cab or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


class Previa(HTMLParser):
    """Lê a página pública t.me/s/<canal>."""
    def __init__(self):
        super().__init__()
        self.posts, self.nivel, self.no_texto = [], 0, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if tag == "div":
            self.nivel += 1
            if a.get("data-post"):
                self.posts.append({"id": a["data-post"], "texto": "", "data": None})
            elif self.posts and "tgme_widget_message_text" in classes and self.no_texto is None:
                self.no_texto = self.nivel
        elif self.posts and tag == "br" and self.no_texto is not None:
            self.posts[-1]["texto"] += "\n"
        elif self.posts and tag == "time" and a.get("datetime"):
            self.posts[-1]["data"] = a["datetime"]

    def handle_endtag(self, tag):
        if tag == "div":
            if self.no_texto == self.nivel:
                self.no_texto = None
            self.nivel -= 1

    def handle_data(self, d):
        if self.no_texto is not None:
            self.posts[-1]["texto"] += d


def ler_telegram(canal):
    p = Previa()
    p.feed(baixar(f"https://t.me/s/{canal}"))
    if not p.posts:
        raise RuntimeError("nenhuma mensagem (canal fechado ou página mudou)")
    com_texto = sum(bool(post["texto"].strip()) for post in p.posts)
    if not com_texto:
        raise RuntimeError("mensagens sem texto (a página mudou)")
    print(f"@{canal}: {com_texto} mensagens com texto")
    for post in p.posts:
        linhas = [l.strip() for l in post["texto"].splitlines() if l.strip()]
        # Post com vários produtos: cada linha de produto vai até a próxima linha de produto.
        marcas = [i for i, l in enumerate(linhas) if categoria(l)]
        for n, i in enumerate(marcas):
            fim = marcas[n + 1] if n + 1 < len(marcas) else len(linhas)
            preco, antigo = precos("\n".join(linhas[i:fim]))
            if preco is None and i and len(marcas) == 1:
                preco, antigo = precos("\n".join(linhas[:i]))
            yield {"id": f"{post['id']}#{i}", "titulo": re.sub(r"^[^\w]+", "", linhas[i])[:160], "preco": preco, "antigo": antigo,
                   "url": f"https://t.me/{post['id']}", "fonte": f"Telegram @{canal}", "loja": "", "data": post["data"]}


def ler_promobit():
    """Endereço que o próprio site usa. Não é API oficial: pode mudar ou bloquear."""
    depois = ""
    for _ in range(CFG["promobit_paginas"]):
        d = json.loads(baixar("https://api.promobit.com.br/offers" + depois))
        for o in d.get("offers") or []:
            if re.search("FINISHED|EXPIRED|CLOSED|DISABLED", str(o.get("offer_status_name")), re.I):
                continue
            preco, antigo = numero(o.get("offer_price")), numero(o.get("offer_old_price"))
            yield {"id": f"promobit/{o.get('offer_id')}", "titulo": str(o.get("offer_title") or ""),
                   "preco": preco if preco and preco > 0.5 else None, "antigo": antigo,
                   "url": f"https://www.promobit.com.br/oferta/{o.get('offer_slug')}/",
                   "fonte": "Promobit", "loja": o.get("store_name") or "", "data": o.get("offer_published")}
        if not d.get("after"):
            return
        depois = "?after=" + urllib.parse.quote(str(d["after"]))


def categoria(titulo):
    t = simples(titulo)
    if any(contem(t, simples(p)) for p in CFG["ignorar"]):
        return None
    for c in CFG["categorias"]:
        for p in map(simples, c["palavras"]):
            if contem(t, p):
                # "capa para violão" é acessório; "violão com capa" é violão.
                antes = t[:t.index(p)]
                if not any(contem(antes, simples(x)) for x in CFG["acessorios"]):
                    return c
    return None


def velho(data):
    try:
        d = datetime.fromisoformat(str(data).replace("Z", "+00:00"))
    except ValueError:
        return False
    d = d if d.tzinfo else d.replace(tzinfo=timezone(timedelta(hours=-3)))
    return datetime.now(timezone.utc) - d > timedelta(hours=CFG["idade_maxima_horas"])


def avaliar(o):
    c = categoria(o["titulo"])
    if not c or not o["preco"] or velho(o["data"]):
        return None
    desc = round((1 - o["preco"] / o["antigo"]) * 100) if o["antigo"] and o["antigo"] > o["preco"] else None
    if o["preco"] < c["preco_suspeito"]:
        nivel = "🚨 PREÇO SUSPEITO DE ERRO"
    elif desc and desc >= CFG["desconto_minimo_pct"]:
        nivel = "🔥 DESCONTO FORTE"
    else:
        return None
    e = lambda x: html.escape(str(x))
    linhas = [f"<b>{nivel}</b>", f"{c['emoji']} {e(o['titulo'])}", f"<b>{reais(o['preco'])}</b>"
              + (f" (antes {reais(o['antigo'])}, -{desc}%)" if desc else ""),
              e(" · ".join(x for x in (o["loja"], o["fonte"]) if x)), e(o["url"]),
              "Confira vendedor, frete e preço no carrinho. Nada de Pix para pessoa física."]
    return "\n".join(linhas)


def telegram(metodo, **dados):
    token = os.environ["TELEGRAM_TOKEN"]
    try:
        return json.loads(baixar(f"https://api.telegram.org/bot{token}/{metodo}", json.dumps(dados).encode(),
                                 {"Content-Type": "application/json"}))
    except Exception as e:  # nunca mostra o endereço, que contém o token
        raise RuntimeError(f"Telegram falhou em {metodo}: {type(e).__name__} {getattr(e, 'code', '')}") from None


def enviar(texto):
    telegram("sendMessage", chat_id=os.environ["TELEGRAM_CHAT_ID"], text=texto, parse_mode="HTML")


def responder_id():
    """Sem TELEGRAM_CHAT_ID: responde a quem escreveu ao robô, com o número a cadastrar."""
    chats = {u["message"]["chat"]["id"] for u in telegram("getUpdates").get("result", []) if "message" in u}
    for c in chats:
        telegram("sendMessage", chat_id=c, text=f"Seu TELEGRAM_CHAT_ID é: {c}")
    print("Enviei o ID na conversa do Telegram." if chats else "Mande um 'oi' para o seu robô no Telegram e rode de novo.")


def rodada(simular=False):
    vistos = json.loads(ESTADO.read_text()) if ESTADO.exists() else {}
    fontes = [("Promobit", ler_promobit)] + [(f"@{c}", lambda c=c: ler_telegram(c)) for c in CFG["canais_telegram"]]
    ok = avisos = falhas_envio = 0
    for nome, ler in fontes:
        try:
            ofertas = list(ler())
            ok += 1
            print(f"{nome}: {len(ofertas)} ofertas" + (" lidas" if nome == "Promobit" else " de câmera ou violão"))
        except Exception as e:
            print(f"{nome}: falhou ({type(e).__name__}: {e})")
            continue
        for o in ofertas:
            texto = avaliar(o)
            igual = f"{simples(o['titulo'])[:60]}|{o['preco']}"
            if not texto or o["id"] in vistos or igual in vistos:
                continue
            if simular:
                print("\n" + texto + "\n")
            else:
                try:
                    enviar(texto)
                except RuntimeError as e:  # não marca como visto: tenta de novo na próxima
                    print(e)
                    falhas_envio += 1
                    continue
            vistos[o["id"]] = vistos[igual] = int(time.time())
            avisos += 1
    if not simular:
        limite = time.time() - 7 * 86400
        ESTADO.parent.mkdir(exist_ok=True)
        ESTADO.write_text(json.dumps({k: v for k, v in vistos.items() if v > limite}))
    print(f"Fontes ok: {ok}/{len(fontes)} · avisos: {avisos}")
    return ok > 0 and not falhas_envio


def main():
    modo = sys.argv[1] if len(sys.argv) > 1 else "rodar"
    if modo != "simular":
        if not os.getenv("TELEGRAM_TOKEN"):
            print("Falta o TELEGRAM_TOKEN: nada foi verificado (veja o README).")
            return
        if not os.getenv("TELEGRAM_CHAT_ID"):
            return responder_id()
    if modo == "teste":
        return enviar("✅ Robô funcionando! Vou avisar sobre câmeras e violões.")
    if modo == "loop":
        while True:
            rodada()
            time.sleep(180)
    if not rodada(modo == "simular"):
        sys.exit(1)


if __name__ == "__main__":
    main()
