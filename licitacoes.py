"""Resumo diário de contratações públicas abertas que combinam com a Glautech (fonte: PNCP).

  python licitacoes.py            envia o resumo do que é novo
  python licitacoes.py simular    só mostra na tela
"""
import html, json, os, re, sys, time, urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import robo

CFG = json.loads((Path(__file__).resolve().parent / "licitacoes.json").read_text(encoding="utf-8"))
VISTOS = Path(__file__).resolve().parent / "estado-licitacoes" / "vistos.json"
API = "https://pncp.gov.br/api/consulta/v1/contratacoes/proposta?"
BRT = timezone(timedelta(hours=-3))


def tem(termos, texto):
    return any(re.search(r"\b(?:" + t + r")\b", texto) for t in termos)


def serve(objeto):
    # Só o começo: textos longos citam "software" ou "site" de passagem.
    t = robo.simples(re.sub(r"^\s*\[[^\]]*\]\s*-?", "", objeto))[:CFG["letras_do_inicio_do_objeto"]]
    if tem(CFG["excluir_sempre"], t):
        return False
    return tem(CFG["termos_fortes"], t) or (tem(CFG["termos_fracos"], t) and not tem(CFG["excluir_fracos"], t))


def pagina(modalidade, uf, n, agora):
    q = {"dataFinal": (agora + timedelta(days=CFG["dias_a_frente"])).strftime("%Y%m%d"),
         "codigoModalidadeContratacao": modalidade, "pagina": n, "tamanhoPagina": 50}
    if uf:
        q["uf"] = uf
    for tentativa in range(4):
        try:
            corpo = robo.baixar(API + urllib.parse.urlencode(q))
            return json.loads(corpo) if corpo.strip() else {"data": [], "totalPaginas": 0}
        except Exception as e:
            if tentativa == 3:
                raise RuntimeError(f"modalidade {modalidade}, página {n}: {type(e).__name__} {getattr(e, 'code', '')}") from None
            time.sleep(5 * (tentativa + 1))


def ler(agora):
    """Devolve (contratações, falhas). Uma falha não derruba o que já foi lido."""
    itens, falhas = {}, []
    for b in CFG["buscas"]:
        m, uf = b["modalidade"], b["uf"]
        n = total = 1
        while n <= total:
            try:
                d = pagina(m, uf, n, agora)
            except RuntimeError as e:
                falhas.append(str(e))
                break
            total = d.get("totalPaginas") or 0
            for c in d.get("data") or []:
                itens[c["numeroControlePNCP"]] = c
            n += 1
        print(f"Modalidade {m} em {uf or 'todo o Brasil'}: {n - 1} de {total} páginas", flush=True)
    return list(itens.values()), falhas


def prazo(c):
    try:
        return datetime.fromisoformat(c["dataEncerramentoProposta"]).replace(tzinfo=BRT)
    except (KeyError, TypeError, ValueError):
        return None


def escolher(itens, agora):
    limite = agora + timedelta(days=CFG["dias_minimos_para_o_prazo"])
    bons = [c for c in itens if c.get("situacaoCompraId") == 1 and prazo(c) and prazo(c) >= limite
            and (c.get("valorTotalEstimado") or 0) <= CFG["valor_maximo"] and serve(c.get("objetoCompra") or "")]
    return sorted(bons, key=lambda c: (not perto(c), (c.get("unidadeOrgao") or {}).get("ufSigla") != CFG["estado_prioritario"], prazo(c)))


def perto(c):
    cidade = robo.simples((c.get("unidadeOrgao") or {}).get("municipioNome") or "")
    return cidade in map(robo.simples, CFG["cidades_prioritarias"])


def texto_de(c):
    u, o = c.get("unidadeOrgao") or {}, c.get("orgaoEntidade") or {}
    objeto = " ".join((c.get("objetoCompra") or "").split())
    objeto = objeto if len(objeto) <= 220 else objeto[:217].rsplit(" ", 1)[0] + "..."
    valor = c.get("valorTotalEstimado") or 0
    link = f"https://pncp.gov.br/app/editais/{o.get('cnpj')}/{c.get('anoCompra')}/{c.get('sequencialCompra')}"
    e = lambda x: html.escape(str(x or ""))
    return (f"{'⭐ ' if perto(c) else ''}<b>{e(u.get('municipioNome'))}/{e(u.get('ufSigla'))}</b> · {e(c.get('modalidadeNome'))}\n"
            f"{e(objeto)}\n💰 {robo.reais(valor) if valor > 1 else 'valor não informado'} · "
            f"⏳ até {prazo(c):%d/%m às %H:%M}\n{e(link)}")


def main():
    simular = "simular" in sys.argv
    if not simular and not (os.getenv("TELEGRAM_TOKEN") and os.getenv("TELEGRAM_CHAT_ID")):
        sys.exit("Faltam TELEGRAM_TOKEN e TELEGRAM_CHAT_ID.")
    agora = datetime.now(BRT)
    vistos = json.loads(VISTOS.read_text()) if VISTOS.exists() else {}
    itens, falhas = ler(agora)
    bons = escolher(itens, agora)
    novos = [c for c in bons if c["numeroControlePNCP"] not in vistos]
    agora_vao = novos[:CFG["maximo_por_resumo"]]
    print(f"{len(itens)} lidas · {len(bons)} combinam · {len(novos)} novas · falhas: {falhas or 'nenhuma'}")
    if agora_vao:
        blocos = [f"🏛️ <b>{len(novos)} contratações públicas novas para a Glautech</b>"] + [texto_de(c) for c in agora_vao]
        if len(novos) > len(agora_vao):
            blocos.append(f"Mais {len(novos) - len(agora_vao)} vêm no próximo resumo.")
        blocos.append("Leia o edital: documentos exigidos, atestados e prazo.")
        partes = [""]
        for b in blocos:  # o Telegram aceita até 4096 caracteres por mensagem
            if len(partes[-1]) + len(b) > 3800:
                partes.append("")
            partes[-1] += ("\n\n" if partes[-1] else "") + b
        for p in partes:
            print("\n" + p) if simular else robo.enviar(p)
        if not simular:
            for c in agora_vao:
                vistos[c["numeroControlePNCP"]] = prazo(c).timestamp()
    if not simular:
        VISTOS.parent.mkdir(exist_ok=True)
        VISTOS.write_text(json.dumps({k: v for k, v in vistos.items() if v > agora.timestamp()}))
    if not itens:
        sys.exit("Nenhuma contratação lida: a consulta do PNCP falhou ou mudou.")


if __name__ == "__main__":
    main()
