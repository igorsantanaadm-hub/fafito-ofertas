"""
postar_manual.py — Posta uma oferta escolhida à mão (Amazon, Shopee ou link pronto).

Usado pelo workflow "Postar oferta manual" (aba Actions → Run workflow).
Os campos chegam por variáveis de ambiente:
    CANAL         tech, pet, beleza, casa, moda, fitness, livros, baby, relogios ou geral
    LINK          link do produto (Amazon) ou link de afiliado pronto (Shopee etc.)
    NOME          nome do produto como vai aparecer no post
    PRECO         preço atual ("199,90")
    PRECO_ANTIGO  preço "de" (opcional; sem ele o post sai sem desconto)

Amazon: o link vira https://www.amazon.com.br/dp/<ASIN>?tag=fafito-20.
Mercado Livre: o link do produto ganha ?matt_word=fafito&matt_tool=65165545.
Outras lojas: o link é postado como veio (gere antes no painel de afiliado).
"""

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
import yaml

sys.path.insert(0, str(Path(__file__).parent))
from curator import calcular_score, chave_produto
import redator
from ml_fetch import link_afiliado_ml
from publisher import formatar_mensagem, postar_oferta

PROJECT_ROOT = Path(__file__).parent.parent
AMAZON_TAG = os.getenv("AMAZON_TAG") or "fafito-20"
BRASILIA = timezone(timedelta(hours=-3))
CANAIS = ("tech", "pet", "beleza", "casa", "moda",
          "fitness", "livros", "baby", "relogios", "geral")


def preco_reais(texto: str) -> float:
    """'1.299,90' / '199,90' / '199.90' / 'R$ 99' → float. Vazio ou inválido → 0."""
    t = str(texto or "").replace("R$", "").replace(" ", "").strip()
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return 0.0


def _eh_amazon(url: str) -> bool:
    host = re.sub(r"^https?://", "", url.lower()).split("/")[0]
    return host in ("amzn.to", "a.co") or "amazon.com.br" in host


def _expandir(url: str) -> str:
    """amzn.to/a.co são links curtos: lê só o endereço para onde redirecionam."""
    try:
        resp = requests.head(url, allow_redirects=False, timeout=15)
        return resp.headers.get("Location", "") or url
    except Exception:
        return url


def _eh_mercadolivre(url: str) -> bool:
    host = re.sub(r"^https?://", "", url.lower()).split("/")[0]
    return host.endswith("mercadolivre.com.br") and host != "meli.la"


def link_amazon(url: str) -> str:
    """Link limpo do produto com a tag de afiliado: amazon.com.br/dp/<ASIN>?tag=..."""
    if re.match(r"^https?://(amzn\.to|a\.co)/", url, re.I):
        url = _expandir(url)
    asin = re.search(r"/(?:dp|gp/product|gp/aw/d|product)/([A-Z0-9]{10})", url, re.I)
    if not asin:
        raise ValueError(f"não achei o código do produto (ASIN) no link: {url[:120]}")
    return f"https://www.amazon.com.br/dp/{asin.group(1).upper()}?tag={AMAZON_TAG}"


def montar_produto(canal: str, link: str, nome: str, preco: float, preco_antigo: float) -> dict:
    if canal not in CANAIS:
        raise ValueError(f"canal inválido: {canal}")
    if not link.lower().startswith(("http://", "https://")):
        raise ValueError("o link precisa começar com https://")
    if not nome.strip():
        raise ValueError("falta o nome do produto")
    if preco <= 0:
        raise ValueError("falta o preço (ex.: 199,90)")
    if preco_antigo and preco_antigo < preco:
        raise ValueError("o preço antigo é menor que o preço atual")

    amazon = _eh_amazon(link)
    ml = not amazon and _eh_mercadolivre(link)
    # Amazon e Mercado Livre: a etiqueta de afiliado entra sozinha. Outras lojas
    # (e links meli.la já gerados no painel): o link é postado como veio.
    link_final = link_amazon(link) if amazon else link_afiliado_ml(link.strip()) if ml else link.strip()
    desconto = (preco_antigo - preco) / preco_antigo if preco_antigo > preco else 0.0
    ident = re.search(r"/dp/([A-Z0-9]{10})", link_final)
    item_id = (f"amz-{ident.group(1)}" if ident
               else "man-" + hashlib.sha1(link_final.encode()).hexdigest()[:12])
    p = {
        "itemId": item_id,
        "productName": nome.strip()[:100],
        "priceMin": round(preco * 100_000),
        "priceDiscountRate": round(desconto, 4),
        "ratingStar": None,
        "sales": None,
        "freeShipping": None,
        "offerLink": link_final,
        "productLink": link_final,
        "fonte": "amazon" if amazon else "mercadolivre" if ml else "manual",
        "_canal": canal if canal != "geral" else None,
    }
    p["_score"] = calcular_score(p)
    return p


def texto_post(p: dict, agora: datetime | None = None) -> str:
    # Preço digitado à mão: o post mostra quando foi conferido (também no repost do Geral)
    agora = (agora or datetime.now(timezone.utc)).astimezone(BRASILIA)
    p["_preco_em"] = f"{agora:%d/%m} às {agora:%H:%M}"
    return formatar_mensagem(p, botao=True)


def main():
    canal = os.getenv("CANAL", "").strip().lower()
    p = montar_produto(
        canal,
        os.getenv("LINK", "").strip(),
        os.getenv("NOME", ""),
        preco_reais(os.getenv("PRECO", "")),
        preco_reais(os.getenv("PRECO_ANTIGO", "")),
    )

    cfg = yaml.safe_load((PROJECT_ROOT / f"channels/{canal}/config.yml").read_text(encoding="utf-8"))
    log_path = PROJECT_ROOT / f"channels/{canal}/posts_log.json"
    log = json.loads(log_path.read_text(encoding="utf-8")) if log_path.exists() else []

    if any(str(e.get("itemId")) == p["itemId"] for e in log) or \
            chave_produto(p["productName"]) in {chave_produto(e.get("nome", "")) for e in log}:
        print(f"Já postado neste canal recentemente: {p['productName'][:60]} — nada a fazer")
        return

    # Foto opcional: link da imagem do produto (clique com o botão direito → copiar endereço da imagem)
    imagem = os.getenv("IMAGEM", "").strip()
    if imagem:
        p["imagem"] = imagem
    redator.aplicar(p, canal)
    texto = texto_post(p)
    print(f"Link: {p['offerLink']}\nFoto: {imagem or '(sem foto)'}\n--- post ---\n{texto}\n------------")
    postar_oferta(cfg["telegram_channel"], p)
    print(f"Postado em {cfg['channel_name']}: {p['productName'][:60]}")

    log.append({"itemId": p["itemId"], "nome": p["productName"][:60],
                "score": p["_score"], "produto_data": p})
    log_path.write_text(json.dumps(log[-200:], ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except ValueError as e:
        print(f"ERRO: {e}")
        sys.exit(1)
