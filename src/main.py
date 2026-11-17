"""
main.py — Orquestrador do Canal de Ofertas

Uso:
    python src/main.py tech          # roda canal tech com API real
    python src/main.py tech --mock   # roda com dados mockados
    python src/main.py geral         # reposta os melhores dos filiais
"""

import os
import sys
import json
import yaml
from pathlib import Path

# Garante que o diretório src está no path para imports relativos
sys.path.insert(0, str(Path(__file__).parent))

from shopee_fetch import fetch_products, fetch_products_mock
from ml_fetch import buscar_produtos_ml
from lomadee_fetch import buscar_produtos_lomadee, gerar_link_afiliado
from curator import selecionar_top
from publisher import formatar_mensagem, postar

# Raiz do projeto (um nível acima de src/)
PROJECT_ROOT = Path(__file__).parent.parent


def run(canal: str, mock: bool = False):
    cfg_path = PROJECT_ROOT / f"channels/{canal}/config.yml"
    log_path = PROJECT_ROOT / f"channels/{canal}/posts_log.json"

    if not cfg_path.exists():
        raise FileNotFoundError(f"Config nao encontrado: {cfg_path}")

    with open(cfg_path) as f:
        cfg = yaml.safe_load(f)

    # Canal geral: repost dos filiais
    if canal == "geral":
        run_geral(cfg, log_path)
        return

    # Carrega historico para evitar repetir produtos
    log = json.loads(log_path.read_text()) if log_path.exists() else []
    postados_ids = {str(p["itemId"]) for p in log}

    print(f"[{cfg['channel_name']}] Buscando produtos (mock={mock})...")

    if mock:
        produtos = fetch_products_mock(cfg["shopee_category_id"])
    else:
        # Tenta Shopee primeiro; se não tiver credenciais, usa Mercado Livre
        shopee_id = os.getenv("SHOPEE_APP_ID", "")
        if shopee_id:
            produtos = fetch_products(cfg["shopee_category_id"])
        else:
            print(f"[{cfg['channel_name']}] Shopee sem credenciais — buscando Lomadee")
            # Mercado Livre desligado: a busca pública da API passou a responder 403.
            # Para religar, defina a variável de ambiente ML_ENABLED=1.
            produtos_ml = buscar_produtos_ml(canal) if os.getenv("ML_ENABLED") == "1" else []
            produtos_lmd = buscar_produtos_lomadee(canal)
            produtos = produtos_ml + produtos_lmd
            print(f"[{cfg['channel_name']}] ML: {len(produtos_ml)} | Lomadee: {len(produtos_lmd)}")

    # Filtra ja postados
    produtos = [p for p in produtos if str(p["itemId"]) not in postados_ids]
    print(f"[{cfg['channel_name']}] {len(produtos)} produtos novos para avaliar")

    # Pega todos os candidatos acima do score: produto da Lomadee pode ficar sem
    # link de afiliado (loja sem canal liberado). O laço abaixo para quando
    # completar max_posts_per_run; lojas sem link e o limite de chamadas ao
    # encurtador são controlados em lomadee_fetch.gerar_link_afiliado.
    candidatos = selecionar_top(
        produtos,
        min_score=cfg["min_score"],
        top_n=len(produtos),
    )

    if not candidatos:
        print(f"[{cfg['channel_name']}] Nenhum produto atingiu o score minimo ({cfg['min_score']})")
        # Mostra os que chegaram mais perto, para ajudar a calibrar o min_score
        for p in selecionar_top(produtos, min_score=0, top_n=5):
            desc = int(p.get("priceDiscountRate", 0) * 100)
            print(f"  - score {p['_score']} | {desc}% OFF | {p['productName'][:50]}")
        return

    selecionados = []
    sem_link = 0
    for p in candidatos:
        if len(selecionados) >= cfg["max_posts_per_run"]:
            break

        # Lomadee: o link rastreado é gerado só para o que vai ser postado
        if p.get("fonte") == "lomadee" and not p.get("offerLink"):
            p["offerLink"] = gerar_link_afiliado(p)
            if not p["offerLink"]:
                sem_link += 1
                continue

        p["_canal"] = canal  # define as hashtags (e vale também no repost do canal geral)
        selecionados.append(p)
        texto = formatar_mensagem(p)

        if mock:
            print(f"\n--- PREVIEW (mock) ---\n{texto}\n---")
        else:
            postar(cfg["telegram_channel"], texto)
            print(f"Postado: {p['productName'][:50]}")

        log.append({
            "itemId": str(p["itemId"]),
            "nome": p["productName"][:60],
            "score": p.get("_score", 0),
            "produto_data": p,  # salva dados completos para repost no canal geral
        })

    if sem_link:
        print(f"[{cfg['channel_name']}] {sem_link} candidato(s) pulado(s) por falta de link de afiliado")

    # Mantém só os últimos 200 registros no log
    log_path.write_text(json.dumps(log[-200:], ensure_ascii=False, indent=2))
    print(f"\n[{cfg['channel_name']}] Concluido: {len(selecionados)} produto(s) postado(s)")


def run_geral(cfg: dict, log_path: Path):
    """
    Canal geral: agrega os melhores produtos dos logs dos canais filiais
    e reposta os que ainda não foram publicados no canal geral.
    """
    canal_geral = cfg["telegram_channel"]
    min_score = cfg.get("min_score_repost", 85)
    max_posts = cfg.get("max_posts_per_run", 5)
    filiais = cfg.get("canais_filiais", [])

    # Carrega log do canal geral para evitar repetições
    log_geral = json.loads(log_path.read_text()) if log_path.exists() else []
    ja_postados_geral = {str(p["itemId"]) for p in log_geral}

    candidatos = []

    for filial in filiais:
        log_filial_path = PROJECT_ROOT / f"channels/{filial}/posts_log.json"
        if not log_filial_path.exists():
            print(f"[Geral] Log do filial '{filial}' não encontrado, pulando...")
            continue

        log_filial = json.loads(log_filial_path.read_text())

        for entry in log_filial:
            item_id = str(entry.get("itemId", ""))
            score = entry.get("score", 0)

            if item_id in ja_postados_geral:
                continue
            if score < min_score:
                continue

            candidatos.append(entry)

    if not candidatos:
        print("[Geral] Nenhum produto dos filiais atingiu o score minimo para repost")
        return

    # Ordena por score decrescente, pega os top N
    candidatos.sort(key=lambda x: x.get("score", 0), reverse=True)
    selecionados = candidatos[:max_posts]

    print(f"[Geral] {len(selecionados)} produto(s) selecionados para repost")

    for entry in selecionados:
        # Reconstrói a mensagem a partir dos dados salvos no log
        p = entry.get("produto_data")
        if p:
            from publisher import formatar_mensagem
            texto = formatar_mensagem(p)
            postar(canal_geral, texto)
            print(f"[Geral] Repostado: {entry.get('nome', '')[:50]}")
        else:
            print(f"[Geral] Produto sem dados completos no log, pulando: {entry.get('nome', '')}")
            continue

        log_geral.append({
            "itemId": str(entry.get("itemId", "")),
            "nome": entry.get("nome", ""),
            "score": entry.get("score", 0),
        })

    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(json.dumps(log_geral[-200:], ensure_ascii=False, indent=2))
    print(f"[Geral] Concluido: {len(selecionados)} produto(s) repostado(s)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python src/main.py <canal> [--mock]")
        sys.exit(1)

    canal = sys.argv[1]
    usar_mock = "--mock" in sys.argv
    run(canal, mock=usar_mock)
