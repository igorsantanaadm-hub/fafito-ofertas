"""
main.py — Orquestrador do Canal de Ofertas

Uso:
    python main.py tech          # roda com API real da Shopee
    python main.py tech --mock   # roda com dados mockados (para testar)
"""

import sys
import json
import yaml
from pathlib import Path

# Garante que o diretório src está no path para imports relativos
sys.path.insert(0, str(Path(__file__).parent))

from shopee_fetch import fetch_products, fetch_products_mock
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

    # Carrega historico para evitar repetir produtos
    log = json.loads(log_path.read_text()) if log_path.exists() else []
    postados_ids = {str(p["itemId"]) for p in log}

    print(f"[{cfg['channel_name']}] Buscando produtos (mock={mock})...")

    if mock:
        produtos = fetch_products_mock(cfg["shopee_category_id"])
    else:
        produtos = fetch_products(cfg["shopee_category_id"])

    # Filtra ja postados
    produtos = [p for p in produtos if str(p["itemId"]) not in postados_ids]
    print(f"[{cfg['channel_name']}] {len(produtos)} produtos novos para avaliar")

    selecionados = selecionar_top(
        produtos,
        min_score=cfg["min_score"],
        top_n=cfg["max_posts_per_run"],
    )

    if not selecionados:
        print(f"[{cfg['channel_name']}] Nenhum produto atingiu o score minimo ({cfg['min_score']})")
        return

    for p in selecionados:
        texto = formatar_mensagem(p)

        if mock:
            print(f"\n--- PREVIEW (mock) ---\n{texto}\n---")
        else:
            postar(cfg["telegram_channel"], texto)
            print(f"Postado: {p['productName'][:50]}")

        log.append({"itemId": str(p["itemId"]), "nome": p["productName"][:60]})

    # Mantém só os últimos 200 registros no log
    log_path.write_text(json.dumps(log[-200:], ensure_ascii=False, indent=2))
    print(f"\n[{cfg['channel_name']}] Concluido: {len(selecionados)} produto(s) postado(s)")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python main.py <canal> [--mock]")
        sys.exit(1)

    canal = sys.argv[1]
    usar_mock = "--mock" in sys.argv
    run(canal, mock=usar_mock)
