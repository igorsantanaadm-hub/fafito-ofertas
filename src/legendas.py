"""
legendas.py — legenda em 3 partes (Instagram, Facebook, TikTok, YouTube) e o número do post
("POST 123") do "Comenta QUERO".

  1ª linha   chamada: no Instagram/Facebook 'Comenta "QUERO" que te mando o link no direct 🧡';
             no TikTok/YouTube "link na bio" (lá não há resposta automática no direct)
  2 a 3 linhas sobre o produto e o benefício (Gemini, com reserva por regras: narracao.py)
  1 linha    palavras-chave de busca ("achadinhos, shopee, presente, casa")
  fim        "POST 123" (Instagram/Facebook) e "#publi · link de afiliado"

O número vem do Worker (POST /posts), que guarda número → links de afiliado no D1; o webhook
da Meta no Worker responde quem comenta QUERO (workers/busca/src/quero.js). Sem Worker, a
legenda do Instagram/Facebook cai no "link na bio" (não promete um direct que não vai chegar).
"""

from __future__ import annotations

import requests

CTA_QUERO = 'Comenta "QUERO" que te mando o link no direct 🧡'
CTA_BIO = "🔗 Link na bio"
CTA_QUERO_VARIOS = 'Comenta "QUERO" que te mando todos os links no direct 🧡'
RODAPE = "#publi · link de afiliado"


def montar(descricao: str, palavras: list, rede: str = "meta", numero: int | None = None,
           varios: bool = False) -> str:
    """rede: "meta" (Instagram/Facebook) ou "bio" (TikTok/YouTube)."""
    quero = rede == "meta" and numero
    linhas = [(CTA_QUERO_VARIOS if varios else CTA_QUERO) if quero else CTA_BIO, ""]
    linhas += [x.strip() for x in (descricao or "").strip().splitlines() if x.strip()][:3]
    if palavras:
        linhas += ["", ", ".join(palavras)]
    linhas.append("")
    if quero:
        linhas.append(f"📌 POST {numero}")
    linhas.append(RODAPE)
    return "\n".join(linhas)


def registrar_post(tipo: str, titulo: str, links: list) -> int | None:
    """Pede ao Worker o número do post e guarda os links dele. links: [(nome, url)].
    None se o Worker não estiver configurado ou falhar."""
    import vip
    if not links:
        return None
    try:
        w = vip.worker()
        if not w:
            return None
        resp = requests.post(f"{w[0]}/posts", timeout=30, headers={"X-Fafito-Secret": w[1]},
                             json={"tipo": tipo, "titulo": titulo[:120],
                                   "links": [{"nome": n[:80], "link": u} for n, u in links if u]})
        if resp.status_code >= 400:
            print(f"[Legendas] Worker recusou o post ({resp.status_code}): {resp.text[:200]}")
            return None
        return int(resp.json()["numero"])
    except Exception as e:  # noqa: BLE001
        print(f"[Legendas] Sem número do post ({e}): a legenda usa o link na bio")
        return None


def ligar_midia(numero: int | None, ids: dict) -> None:
    """Depois de publicar: número do post → ids do Instagram/Facebook (o webhook acha mais rápido)."""
    import vip
    if not numero or not ids:
        return
    try:
        w = vip.worker()
        if not w:
            return
        requests.post(f"{w[0]}/posts/{numero}/midia", timeout=30, headers={"X-Fafito-Secret": w[1]},
                      json={"ig": ids.get("instagram"), "fb": ids.get("facebook")})
    except Exception as e:  # noqa: BLE001
        print(f"[Legendas] Não ligou o POST {numero} aos ids ({e}); o webhook acha pela legenda")


def uma_vez(funcao):
    """Embrulha a função dos textos para rodar uma vez só (o número do post não pode ser
    pedido duas vezes quando Buffer e Meta chamam os textos)."""
    guardado = []

    def chamar():
        if not guardado:
            guardado.append(funcao())
        return guardado[0]
    return chamar
