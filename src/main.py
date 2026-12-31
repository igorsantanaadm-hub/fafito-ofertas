"""
main.py — Orquestrador do Canal de Ofertas

Uso:
    python src/main.py tech          # roda canal tech com API real
    python src/main.py tech --mock   # roda com dados mockados
    python src/main.py geral         # reposta os melhores dos filiais (1 por rodada, ritmo.py)
    python src/main.py geral --simular   # a mesma seleção, postada só no TESTE_CHAT_ID; não salva nada
"""

import os
import sys
import json
import time
import yaml
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Garante que o diretório src está no path para imports relativos
sys.path.insert(0, str(Path(__file__).parent))

from shopee_fetch import buscar_produtos_shopee, fetch_products_mock
from ml_fetch import buscar_produtos_ml
from lomadee_fetch import (buscar_produtos_lomadee, gerar_link_afiliado,
                           buscar_campanhas, gerar_link_campanha, loja_bloqueada,
                           eh_livraria)
from aliexpress_fetch import buscar_produtos_aliexpress
from amazon_fetch import buscar_produtos_amazon
from telegram_fontes import buscar_produtos_telegram
from curator import (selecionar_top, sem_preco_antigo, termo_recusado, chave_produto, palavras_produto, parecido,
                     explicar_score)
from classificador import classificar, SEM_NICHO
import redator
from publisher import (formatar_mensagem, formatar_campanha, postar, postar_oferta,
                       imagem_oferta, ErroDoCanal, convite_nicho, postar_com_arte,
                       formatar_lembrete, _validade)
import cupom_arte
import historico
from conferir import conferir, idade_do_preco, tem_consulta, HORAS_SEM_CONFERIR
import ritmo
import vip
import bio
from rastreio import sub_id, link_com_origem

BRT = timezone(timedelta(hours=-3))

# Raiz do projeto (um nível acima de src/)
PROJECT_ROOT = Path(__file__).parent.parent

# Quantos candidatos (os de maior score) vão para a IA numa única consulta
MAX_CLASSIFICAR = 40


def filtrar_nicho(canal: str, nome_canal: str, candidatos: list, nomes_postados: set) -> list:
    """
    Pergunta à IA (classificador.py) quais dos melhores candidatos são do nicho e
    remove os votados 0. Uma consulta por execução. Os já postados (mesmo nome)
    não entram na consulta. Se a IA não responder, segue só com os filtros de palavras.
    """
    lote = [p for p in candidatos
            if chave_produto(p.get("productName", "")) not in nomes_postados][:MAX_CLASSIFICAR]
    if not lote:
        return candidatos
    votos, provedor = classificar(canal, [p.get("productName", "") for p in lote])
    if votos is None:
        print(f"[{nome_canal}] Classificador de nicho indisponível — seguindo só com os filtros de palavras")
        return candidatos
    barrados = {id(p) for p, ok in zip(lote, votos) if not ok}
    print(f"[{nome_canal}] Classificador ({provedor}): {len(lote)} avaliados, {len(barrados)} fora do nicho")
    for p, ok in zip(lote, votos):
        if not ok:
            print(f"  - fora do nicho: {p.get('productName', '')[:70]}")
    return [p for p in candidatos if id(p) not in barrados]


def agora_utc() -> datetime:
    """A hora real. Os testes trocam esta função para simular outro horário."""
    return datetime.now(timezone.utc)


def _agora() -> str:
    """Hora do post no log (UTC, ISO), para regras por tempo como a dos cupons."""
    return agora_utc().isoformat(timespec="seconds")


def intercalar_fontes(candidatos: list) -> list:
    """
    Alterna as fontes (AliExpress, Lomadee...) mantendo a ordem de score dentro
    de cada uma; começa pela fonte com o melhor candidato. O AliExpress anuncia
    sempre 50%+ de desconto e informa nota e vendas, então ganhava todas as
    vagas e as lojas brasileiras da Lomadee sumiam dos canais.
    """
    grupos = {}
    for p in candidatos:
        grupos.setdefault(p.get("fonte") or "?", []).append(p)
    filas = sorted(grupos.values(), key=lambda g: -g[0].get("_score", 0))
    saida = []
    for i in range(max((len(g) for g in filas), default=0)):
        for g in filas:
            if i < len(g):
                saida.append(g[i])
    return saida


def _eh_produto_teste(entry: dict) -> bool:
    """Produtos mockados (links shope.ee/mock) que foram postados no primeiro dia."""
    dados = entry.get("produto_data") or {}
    return "shope.ee/mock" in str(dados.get("offerLink", ""))


def carregar_log(log_path: Path) -> list:
    """Lê o posts_log.json descartando os produtos de teste (somem na próxima gravação)."""
    if not log_path.exists():
        return []
    log = json.loads(log_path.read_text(encoding="utf-8"))
    limpo = [e for e in log if not _eh_produto_teste(e)]
    if len(limpo) < len(log):
        print(f"[Log] {len(log) - len(limpo)} produto(s) de teste removido(s) de {log_path.parent.name}")
    return limpo


def postar_campanhas(cfg: dict, canal: str, log: list, postados_ids: set) -> int:
    """Posta cupons/ofertas da Lomadee que combinam com o canal e ainda não saíram."""
    limite = cfg.get("max_campanhas_per_run", 1)
    campanhas = buscar_campanhas(
        cfg.get("categorias_campanha", []),
        cfg.get("termos") or [],
        postados_ids,
    )
    # A Lomadee repete a mesma campanha com IDs diferentes (ex.: "NOVIDADES com
    # 10%OFF" da Iodice): também pula pelo nome já postado no canal
    nomes_postados = {str(e.get("nome", "")).strip().lower()
                      for e in log if str(e.get("itemId", "")).startswith("cmp-")}
    # E a mesma loja manda o mesmo cupom com outro título ("Black Friday: 10% OFF..."
    # e "Cupom 10% OFF..." da Lauri Esporte): um cupom por loja a cada N dias
    lojas_recentes = lojas_com_cupom_recente(log, cfg.get("dias_entre_cupons_loja", 3))
    postadas = 0
    for c in campanhas:
        if postadas >= limite:
            break
        nome = str(c.get("name", ""))[:60].strip().lower()
        if nome in nomes_postados:
            continue
        # Radar: a Lomadee lista como "no prazo" campanha que já acabou (fuso, atraso)
        fim = (c.get("period") or {}).get("endAt") or ""
        if _ja_acabou(fim):
            print(f"[Campanhas] Pulando '{str(c.get('name', ''))[:40]}': venceu em {fim}")
            continue
        loja = str(c.get("_loja", "")).strip().lower()
        if loja and loja in lojas_recentes:
            print(f"[Campanhas] Pulando '{str(c.get('name', ''))[:40]}': {c.get('_loja')} já teve cupom nos últimos dias")
            continue
        link = gerar_link_campanha(c, mdasc=sub_id("tg", canal))
        if not link:
            continue
        texto = formatar_campanha(c, link, canal)
        png = cupom_arte.gerar(c, _validade(fim), _assinatura(cfg)) if cfg.get("arte_cupom", True) else None
        postar_com_arte(cfg["telegram_channel"], texto, png)
        print(f"Postado (campanha{', com arte' if png else ''}): {str(c.get('name', ''))[:50]}")
        postadas += 1
        nomes_postados.add(nome)
        if loja:
            lojas_recentes.add(loja)
        log.append({
            "itemId": f"cmp-{c.get('id')}",
            "nome": str(c.get("name", ""))[:60],
            "loja": c.get("_loja", ""),
            "link": link,  # para conferir depois se o link abre
            "score": 0,  # campanhas não entram no repost do canal geral
            "postado_em": _agora(),
            # radar de cupons: aviso no último dia
            "tipo": c.get("type", ""),
            "codigo": str(c.get("code") or "") if c.get("type") == "GenericCoupon" else "",
            "fim": fim,
        })
    return postadas


def _data(texto: str):
    """ISO da Lomadee ('2026-11-30T23:59:59Z' ou com fuso) → datetime com fuso; None se vazio/torto."""
    try:
        d = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=BRT)


def _ja_acabou(fim: str) -> bool:
    d = _data(fim) if fim else None
    return bool(d and d <= datetime.now(timezone.utc))


# @ da marca nas redes (Instagram, TikTok, X): a arte circula fora do Telegram
ARROBA_MARCA = "@fafitoofertas"


def _assinatura(cfg: dict) -> str:
    """Rodapé da arte: 'Fafito Ofertas · @fafitoofertas' (config arroba_arte troca o @)."""
    arroba = str(cfg.get("arroba_arte") or ARROBA_MARCA).strip()
    return f"Fafito Ofertas · {arroba}" if arroba.startswith("@") else "Fafito Ofertas"


def lembrar_ultimo_dia(cfg: dict, canal: str, log: list) -> int:
    """
    Radar de cupons: no último dia de um cupom já postado no canal (postado antes
    de hoje), posta um aviso curto "⏰ ÚLTIMO DIA". Um aviso por execução e por cupom.
    """
    agora = datetime.now(BRT)
    for e in reversed(log):
        if (not str(e.get("itemId", "")).startswith("cmp-") or not e.get("codigo")
                or not e.get("link") or e.get("lembrete_em")):
            continue
        fim, postado = _data(e.get("fim") or ""), _data(e.get("postado_em") or "")
        if not fim or not postado:
            continue
        fim = fim.astimezone(BRT)
        if fim.date() != agora.date() or fim <= agora or postado.astimezone(BRT).date() == agora.date():
            continue
        hora = "23h59" if (fim.hour, fim.minute) >= (23, 58) else f"{fim:%Hh%M}"
        postar(cfg["telegram_channel"], formatar_lembrete(e, canal, hora))
        e["lembrete_em"] = _agora()
        print(f"Postado (último dia do cupom): {e.get('nome', '')[:50]}")
        return 1
    return 0


# Cupons antigos no log não têm data: conta como recente se estiver entre os
# últimos N registros (cerca de 3 dias de posts de um canal)
REGISTROS_SEM_DATA_RECENTES = 30


def lojas_com_cupom_recente(log: list, dias: float) -> set:
    """Lojas (minúsculas) que tiveram cupom postado no canal nos últimos `dias`."""
    limite = datetime.now(timezone.utc) - timedelta(days=dias)
    lojas = set()
    for pos, e in enumerate(log):
        if not str(e.get("itemId", "")).startswith("cmp-") or not e.get("loja"):
            continue
        quando = e.get("postado_em")
        if quando:
            try:
                recente = datetime.fromisoformat(quando) >= limite
            except ValueError:
                recente = False
        else:
            recente = pos >= len(log) - REGISTROS_SEM_DATA_RECENTES
        if recente:
            lojas.add(str(e["loja"]).strip().lower())
    return lojas


def run(canal: str, mock: bool = False, simular: bool = False):
    if simular and canal != "geral":
        raise ValueError("--simular só existe no canal geral")
    cfg_path = PROJECT_ROOT / f"channels/{canal}/config.yml"
    log_path = PROJECT_ROOT / f"channels/{canal}/posts_log.json"

    if not cfg_path.exists():
        raise FileNotFoundError(f"Config nao encontrado: {cfg_path}")

    with open(cfg_path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    # Canal geral: repost dos filiais
    if canal == "geral":
        run_geral(cfg, log_path, simular)
        return

    # Carrega historico para evitar repetir produtos
    # (sem os produtos de teste que entraram no primeiro dia)
    log = carregar_log(log_path)
    postados_ids = {str(p["itemId"]) for p in log}

    print(f"[{cfg['channel_name']}] Buscando produtos (mock={mock})...")

    if mock:
        produtos = fetch_products_mock(cfg.get("shopee_category_id", 0))
    else:
        # Busca nas duas fontes e junta: se uma falhar, a outra ainda posta
        produtos_shopee = []
        # Shopee: busca pelos termos do canal (termos_shopee, senão os mesmos); shopee: false desliga no canal
        if os.getenv("SHOPEE_APP_ID", "") and cfg.get("shopee", True):
            try:
                produtos_shopee = buscar_produtos_shopee(cfg.get("termos_shopee") or cfg.get("termos") or [], cfg)
            except Exception as e:  # noqa: BLE001
                print(f"[Shopee] Erro na busca, seguindo com as outras fontes: {e}")
        else:
            print(f"[{cfg['channel_name']}] Shopee sem credenciais ou desligada no canal")
        # Mercado Livre desligado: a busca pública da API passou a responder 403.
        # Para religar, defina a variável de ambiente ML_ENABLED=1.
        produtos_ml = buscar_produtos_ml(canal) if os.getenv("ML_ENABLED") == "1" else []
        produtos_lmd = buscar_produtos_lomadee(canal, termos=cfg.get("termos"))
        # AliExpress: o canal pode ter termos próprios (termos_aliexpress), senão usa os mesmos
        # aliexpress: false no config.yml desliga a fonte no canal (ex.: Livros)
        produtos_ali = (buscar_produtos_aliexpress(cfg.get("termos_aliexpress") or cfg.get("termos") or [], cfg)
                        if cfg.get("aliexpress", True) else [])
        # Amazon (Creators API): só roda com AMAZON_CLIENT_ID/SECRET
        produtos_amz = buscar_produtos_amazon(cfg.get("termos") or [], cfg)
        # Canais públicos do Telegram (fontes_telegram no config.yml): Amazon, AliExpress e Shopee
        # com o SEU link; texto e foto do outro canal não são copiados (telegram_fontes.py)
        try:
            produtos_tg = buscar_produtos_telegram(canal, cfg)
        except Exception as e:  # fonte extra: um erro aqui não para o canal
            print(f"[Telegram] Erro na leitura dos canais públicos: {e}")
            produtos_tg = []
        produtos = produtos_shopee + produtos_ml + produtos_lmd + produtos_ali + produtos_amz + produtos_tg
        print(f"[{cfg['channel_name']}] Shopee: {len(produtos_shopee)} | ML: {len(produtos_ml)} | "
              f"Lomadee: {len(produtos_lmd)} | AliExpress: {len(produtos_ali)} | Amazon: {len(produtos_amz)} | "
              f"Telegram: {len(produtos_tg)}")

    # Filtra ja postados e lojas bloqueadas no config.yml do canal
    extras = cfg.get("lojas_bloqueadas") or []
    produtos = [p for p in produtos if str(p["itemId"]) not in postados_ids
                and not loja_bloqueada(p.get("productLink", ""), extras)]
    # Livraria só no canal Livros: o título do livro engana a busca e os filtros
    # ("Os Sete Relógios" em Relógios, "A Carteira" em Moda, "Café" em Bebidas)
    if canal != "livros":
        livros = [p for p in produtos if eh_livraria(p.get("productLink", ""))]
        if livros:
            produtos = [p for p in produtos if not eh_livraria(p.get("productLink", ""))]
            print(f"[{cfg['channel_name']}] Livraria fora do canal Livros ({len(livros)}): "
                  f"{'; '.join(p.get('productName', '')[:30] for p in livros[:4])}")
    # Termos recusados do canal (config.yml → recusados): produto fora do nicho
    # que a busca da Lomadee devolve por ser solta (ex.: "Porta Perfume com
    # Boneca" em Beleza, "Aquecedor de Água a Gás" em Bebidas)
    recusados = cfg.get("recusados") or []
    if recusados:
        aceitos, barrados = [], {}
        for p in produtos:
            termo = termo_recusado(p.get("productName", ""), recusados)
            if termo:
                barrados.setdefault(termo, []).append(p.get("productName", ""))
            else:
                aceitos.append(p)
        produtos = aceitos
        for termo, nomes in sorted(barrados.items(), key=lambda x: -len(x[1])):
            print(f"[{cfg['channel_name']}] Recusado por '{termo}' ({len(nomes)}): "
                  f"{'; '.join(n[:45] for n in nomes[:3])}")

    # Palavras exigidas (config.yml → exigidos): o nome precisa ter pelo menos uma.
    # Nos nichos em que a Lomadee tem pouco produto, a busca devolve qualquer coisa
    # com uma palavra parecida ("relógio automático" → "Fogão Automático").
    exigidos = cfg.get("exigidos") or []
    if exigidos:
        def tem_nicho(p):
            # No canal Livros, o que vem de livraria é livro mesmo sem "livro" no título
            return bool(termo_recusado(p.get("productName", ""), exigidos)) or \
                (canal == "livros" and eh_livraria(p.get("productLink", "")))
        fora = [p.get("productName", "") for p in produtos if not tem_nicho(p)]
        produtos = [p for p in produtos if tem_nicho(p)]
        if fora:
            print(f"[{cfg['channel_name']}] Sem palavra do nicho ({len(fora)}): "
                  f"{'; '.join(n[:40] for n in fora[:4])}")

    print(f"[{cfg['channel_name']}] {len(produtos)} produtos novos para avaliar")

    # Histórico de preço: tira o desconto de enfeite e marca o menor preço (historico.py)
    if not mock:
        produtos = historico.aplicar(produtos, PROJECT_ROOT / f"channels/{canal}/precos.json",
                                     cfg.get("min_discount_pct", 0))

    # Regras do canal: desconto mínimo, avaliação mínima e score (ver curator.passa_regras).
    # Pega todos os candidatos que passam: produto da Lomadee pode ficar sem
    # link de afiliado. O laço abaixo para quando completar max_posts_per_run.
    regras = dict(
        min_score=cfg.get("min_score", 70),
        min_desconto=cfg.get("min_discount_pct", 0),
        min_rating=cfg.get("min_rating"),
    )
    candidatos = selecionar_top(produtos, top_n=len(produtos), **regras)

    if not candidatos:
        print(f"[{cfg['channel_name']}] Nenhum produto passou nas regras "
              f"(desconto >= {regras['min_desconto']}%, score >= {regras['min_score']})")
        # Mostra os que chegaram mais perto, para ajudar a calibrar o min_score
        for p in selecionar_top(produtos, min_score=0, top_n=5):
            desc = int(p.get("priceDiscountRate", 0) * 100)
            print(f"  - score {p['_score']} | {desc}% OFF | {p['productName'][:50]}")
        # segue mesmo assim: ainda pode postar um cupom/oferta

    # O mesmo produto vendido por lojas diferentes tem códigos diferentes:
    # também pula pelo nome, contra os últimos 200 posts do canal e os desta execução
    nomes_postados = {chave_produto(e.get("nome", "")) for e in log
                      if not str(e.get("itemId", "")).startswith("cmp-")}
    # ...e por palavras em comum, sem depender da ordem (curator.parecido)
    palavras_postadas = [palavras_produto(e.get("nome", "")) for e in log
                         if not str(e.get("itemId", "")).startswith("cmp-")]

    # Uma fonte de cada vez (AliExpress, Lomadee, AliExpress...), cada uma do melhor para o pior.
    # Antes da IA: ela avalia os primeiros da lista, que precisam ser os que vão sair
    # (em 23/11 a Lomadee entrou sem passar pela IA e postou livros "Cama De Gato" no Pet).
    candidatos = intercalar_fontes(candidatos)

    # IA de nicho: pega o que as palavras não pegam ("Rejunte Marrom Café" em Bebidas).
    # Não roda no --mock (produtos falsos e gasto de cota à toa).
    if candidatos and not mock:
        candidatos = filtrar_nicho(canal, cfg["channel_name"], candidatos, nomes_postados)

    selecionados = []
    falhas = []
    canal_bloqueado = False
    sem_link = 0
    repetidos = 0
    # Variedade: no máximo max_por_termo produtos da mesma busca por execução
    # (evita três acessórios de Apple Watch seguidos)
    max_por_termo = cfg.get("max_por_termo", 1)
    por_termo = {}
    mesma_busca = 0
    # Oferta de canal público sem preço "De": no máximo max_sem_desconto por execução
    sem_desconto = 0
    for p in candidatos:
        if len(selecionados) >= cfg["max_posts_per_run"]:
            break
        chave = chave_produto(p.get("productName", ""))
        palavras = palavras_produto(p.get("productName", ""))
        if chave in nomes_postados or parecido(palavras, palavras_postadas):
            repetidos += 1
            continue
        if sem_preco_antigo(p):
            if sem_desconto >= cfg.get("max_sem_desconto", 1):
                continue
        termo = p.get("_termo")
        if termo and por_termo.get(termo, 0) >= max_por_termo:
            mesma_busca += 1
            continue

        # Lomadee: o link rastreado é gerado só para o que vai ser postado
        # com o sub-ID do canal (mdasc), que volta nos pedidos: comissão por canal na métrica
        if p.get("fonte") == "lomadee" and not p.get("offerLink"):
            p["offerLink"] = gerar_link_afiliado(p, mdasc=sub_id("tg", canal))
            if not p["offerLink"]:
                sem_link += 1
                continue
            p["_sub_id"] = sub_id("tg", canal)
        # Shopee: link com os sub-IDs do canal; se a API falhar, fica o link da busca (também comissiona)
        if p.get("fonte") == "shopee" and not p.get("_sub_id"):
            p["offerLink"] = link_com_origem(p, "tg", canal)
            if sub_id("tg", canal) in p.get("_links", {}):
                p["_sub_id"] = sub_id("tg", canal)

        p["_canal"] = canal  # define as hashtags (e vale também no repost do canal geral)
        if p.get("fonte") == "amazon" and not p.get("_preco_em"):
            # Política da Amazon: preço mostrado com data e hora em que foi conferido
            # (oferta tirada de canal do Telegram já vem com a hora do post original)
            agora = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=-3)))
            p["_preco_em"] = f"{agora:%d/%m} às {agora:%H:%M}"
        # Chamada (e sinopse no Livros) do redator: fica no produto_data e o geral reaproveita
        redator.aplicar(p, canal)

        try:
            if mock:
                texto = formatar_mensagem(p, botao=True)
                print(f"\n--- PREVIEW (mock) ---\nfoto: {imagem_oferta(p) or '(sem foto)'}\n"
                      f"{texto}\n[🛒 PEGAR OFERTA] → {p.get('offerLink') or p.get('productLink', '')}\n---")
            else:
                postar_oferta(cfg["telegram_channel"], p)
                print(f"Postado: {p['productName'][:50]}")
        except ErroDoCanal as e:
            # O canal não aceita posts do bot: os próximos também falhariam
            falhas.append(str(e))
            print(f"[{cfg['channel_name']}] ERRO: {e} — parando esta execução")
            canal_bloqueado = True
            break
        except Exception as e:
            # Pula só este produto: o histórico dos que já saíram ainda é salvo
            falhas.append(f"{p.get('productName', '')[:50]}: {e}")
            print(f"[{cfg['channel_name']}] ERRO ao postar {p.get('productName', '')[:50]}: {e}")
            continue

        selecionados.append(p)
        sem_desconto += sem_preco_antigo(p)
        nomes_postados.add(chave)
        palavras_postadas.append(palavras)
        if termo:
            por_termo[termo] = por_termo.get(termo, 0) + 1
        log.append({
            "itemId": str(p["itemId"]),
            "nome": p["productName"][:60],
            "score": p.get("_score", 0),
            "score_partes": explicar_score(p),  # de onde veio cada ponto da nota
            "postado_em": _agora(),
            "produto_data": p,  # salva dados completos para repost no canal geral
        })

    if repetidos:
        print(f"[{cfg['channel_name']}] {repetidos} candidato(s) pulado(s): mesmo produto ou "
              f"quase igual já postado (outra loja, cor, voltagem ou execução anterior)")
    if sem_link:
        print(f"[{cfg['channel_name']}] {sem_link} candidato(s) pulado(s) por falta de link de afiliado")
    if mesma_busca:
        print(f"[{cfg['channel_name']}] {mesma_busca} candidato(s) pulado(s) para variar "
              f"(máximo {max_por_termo} por termo de busca)")

    # Pedidos VIP: o @fafitobuscabot avisa no privado quem pediu um destes produtos
    if not mock and selecionados:
        vip.avisar(selecionados, cfg)

    # Página "link na bio" (Worker): as ofertas recentes do canal, com o sub-ID da bio
    if not mock:
        bio.atualizar(canal, cfg, log, novos=selecionados)

    # Cupons e ofertas das lojas (Lomadee): até max_campanhas_per_run por execução
    if not mock and not canal_bloqueado and cfg.get("max_campanhas_per_run", 1) > 0:
        try:
            postar_campanhas(cfg, canal, log, postados_ids)
        except Exception as e:
            # cupom é extra: um erro aqui não pode impedir de salvar os produtos postados
            print(f"[Campanhas] Erro, seguindo sem cupons: {e}")
        if cfg.get("lembrete_ultimo_dia", True):
            try:
                lembrar_ultimo_dia(cfg, canal, log)
            except Exception as e:
                print(f"[Radar] Erro no aviso de último dia: {e}")

    # Mantém só os últimos 200 registros no log
    log_path.write_text(json.dumps(log[-200:], ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[{cfg['channel_name']}] Concluido: {len(selecionados)} produto(s) postado(s)")
    _encerrar_com_falhas(falhas)


def _encerrar_com_falhas(falhas: list):
    """
    Depois de salvar o histórico, termina com erro se algum post foi recusado:
    o workflow salva o log mesmo assim (if: always()) e manda o alerta.
    """
    # vigia de riscos (10/12/2026): a Central conta as rodadas seguidas que falharam (dados/cotas.json)
    if "--mock" not in sys.argv and "--simular" not in sys.argv:
        import cotas
        canal = sys.argv[1] if len(sys.argv) > 1 else "?"
        cotas.producao(not falhas, f"{canal}: " + "; ".join(str(f) for f in falhas))
    if falhas:
        print(f"\n{len(falhas)} post(s) recusado(s):")
        for f in falhas:
            print(f"  - {f}")
        # o alerta do Telegram (passo "Avisar erro") manda este motivo junto, sem precisar abrir o log
        motivo = "\n".join(f"- {f}" for f in falhas)[:1500]
        (PROJECT_ROOT / "falhas.txt").write_text(motivo, encoding="utf-8")
        sys.exit(1)


def ofertas_sem_nicho(cfg: dict, log_geral: list, antes_da_ia=lambda: None) -> list:
    """Ofertas dos canais públicos que não cabem em nenhum canal de nicho (café, chocolate, limpeza...):
    antes se perdiam, agora saem direto no Geral. Devolve da melhor para a pior; quem posta para na
    primeira que passar na conferência (max_sem_nicho: 0 desliga). Sem a resposta da IA não sai nada:
    não dá para saber se a oferta é de um nicho. antes_da_ia: chamada logo antes de gastar a cota."""
    if int(cfg.get("max_sem_nicho", 1)) <= 0:
        return []
    try:
        produtos = buscar_produtos_telegram("geral", cfg)
    except Exception as e:  # noqa: BLE001 — extra: um erro aqui não para o repost
        print(f"[Geral] Ofertas sem nicho: erro na leitura dos canais públicos: {e}")
        return []
    ids = {str(e.get("itemId")) for e in log_geral}
    nomes = [palavras_produto(e.get("nome", "")) for e in log_geral]
    produtos = [p for p in produtos if str(p["itemId"]) not in ids
                and not termo_recusado(p["productName"], cfg.get("recusados") or [])
                and not loja_bloqueada(p.get("productLink", ""))
                and not parecido(palavras_produto(p["productName"]), nomes)]
    # O preço que não dá para perguntar à loja e já está velho não vai sair: nem gasta a IA com ele
    horas_max = float(cfg.get("horas_sem_conferir", HORAS_SEM_CONFERIR))
    produtos = [p for p in produtos if tem_consulta(p) or not p.get("_preco_em")
                or idade_do_preco(p, agora=agora_utc()) <= horas_max][:MAX_CLASSIFICAR]
    if not produtos:
        return []
    antes_da_ia()
    votos, provedor = classificar(SEM_NICHO, [p["productName"] for p in produtos])
    if votos is None:
        print("[Geral] Ofertas sem nicho: a IA não respondeu, nada sai nesta rodada")
        return []
    livres = selecionar_top([p for p, ok in zip(produtos, votos) if ok], min_score=0, top_n=len(produtos),
                            min_desconto=cfg.get("min_desconto_sem_nicho", 15))
    print(f"[Geral] Ofertas sem nicho ({provedor}): {len(produtos)} avaliadas, {sum(votos)} sem nicho, "
          f"{len(livres)} com o desconto mínimo")
    for p in livres:
        p["_canal"] = "geral"
    return livres


def candidatos_dos_filiais(cfg: dict, log_geral: list) -> list:
    """Posts dos canais de nicho que podem sair no Geral, na ordem do rodízio: [(entry, filial, cfg_filial)]."""
    min_score = cfg.get("min_score_repost", 85)
    filiais = cfg.get("canais_filiais", [])
    # Variedade: só dos janela_filial posts mais recentes de cada um (o resto já saiu há dias e o
    # preço pode ter mudado). Antes saíam 3 itens de Apple Watch numa rodada e
    # ventiladores de ontem, porque o empate em score 100 favorecia os mais antigos.
    janela = cfg.get("janela_filial", 12)

    ja_postados_geral = {str(p["itemId"]) for p in log_geral}

    candidatos = []

    for filial in filiais:
        log_filial_path = PROJECT_ROOT / f"channels/{filial}/posts_log.json"
        if not log_filial_path.exists():
            print(f"[Geral] Log do filial '{filial}' não encontrado, pulando...")
            continue

        log_filial = carregar_log(log_filial_path)

        # Termos recusados do canal de origem: o histórico tem posts de antes
        # da lista existir (ex.: "Panela de Pressão" na Tech)
        # e as palavras exigidas ("Creme Hidratante" que saiu no Óculos antes da lista)
        cfg_filial = {}
        cfg_filial_path = PROJECT_ROOT / f"channels/{filial}/config.yml"
        if cfg_filial_path.exists():
            with open(cfg_filial_path, encoding="utf-8") as f:
                cfg_filial = yaml.safe_load(f) or {}
        recusados = cfg_filial.get("recusados") or []
        exigidos = cfg_filial.get("exigidos") or []

        recentes = [e for e in log_filial if not str(e.get("itemId", "")).startswith("cmp-")][-janela:]
        for recencia, entry in enumerate(reversed(recentes)):  # 0 = post mais novo do canal
            item_id = str(entry.get("itemId", ""))
            score = entry.get("score", 0)

            if item_id in ja_postados_geral:
                continue
            if score < min_score:
                continue
            nome = (entry.get("produto_data") or {}).get("productName") or entry.get("nome", "")
            termo = termo_recusado(nome, recusados)
            if termo:
                print(f"[Geral] Recusado por '{termo}' ({filial}): {nome[:50]}")
                continue
            link = (entry.get("produto_data") or {}).get("productLink", "")
            if filial != "livros" and eh_livraria(link):
                print(f"[Geral] Livraria fora do canal Livros ({filial}): {nome[:50]}")
                continue
            if exigidos and not termo_recusado(nome, exigidos) and \
                    not (filial == "livros" and eh_livraria(link)):
                print(f"[Geral] Sem palavra do nicho ({filial}): {nome[:50]}")
                continue

            candidatos.append((entry, filial, recencia, cfg_filial))

    if not candidatos:
        print("[Geral] Nenhum produto dos filiais atingiu o score minimo para repost")

    # Rodízio, que vale de uma rodada para a outra: primeiro os canais que apareceram menos nos últimos
    # posts do Geral e, no empate, o que está há mais tempo sem aparecer; depois score e o mais recente.
    uso, ultima = {}, {}
    for pos, e in enumerate(log_geral[-15:]):
        if e.get("canal"):
            uso[e["canal"]] = uso.get(e["canal"], 0) + 1
            ultima[e["canal"]] = pos
    candidatos.sort(key=lambda c: (uso.get(c[1], 0), ultima.get(c[1], -1), -c[0].get("score", 0), c[2]))
    return [(entry, filial, cfg_filial) for entry, filial, _, cfg_filial in candidatos]


def fila_do_geral(cfg: dict, log_geral: list, estado_path: Path, simular: bool):
    """Entrega uma oferta por vez, na ordem em que devem ser tentadas. Quem posta para quando conseguir,
    então a IA e as lojas só são consultadas até a primeira que servir."""
    # Até 3 vezes por dia a vaga é das ofertas sem nicho (chamam a IA). Se nenhuma servir, segue o rodízio
    if ritmo.vez_do_sem_nicho(cfg, ritmo.ler_estado(estado_path), agora_utc()):
        anotar = (lambda: None) if simular else (lambda: ritmo.anotar_sem_nicho(estado_path, agora_utc()))
        for p in ofertas_sem_nicho(cfg, log_geral, anotar):
            yield ({"itemId": p["itemId"], "nome": p["productName"][:60], "score": p.get("_score", 0),
                    "produto_data": p, "_novo": True}, "", {})
    yield from candidatos_dos_filiais(cfg, log_geral)


def run_geral(cfg: dict, log_path: Path, simular: bool = False):
    """
    Canal geral: posta a melhor oferta que ainda não saiu nele, dos canais filiais ou sem nicho.
    Uma por rodada, na janela e no intervalo do config.yml (ritmo.py). Preço e produto são
    conferidos imediatamente antes do envio (conferir.py).
    simular: ignora o ritmo (só mostra se postaria agora), posta no TESTE_CHAT_ID e não salva nada.
    """
    destino = cfg["telegram_channel"]
    if simular:
        destino = os.getenv("TESTE_CHAT_ID", "").strip()
        if not destino or destino == str(cfg["telegram_channel"]):
            raise ValueError("--simular precisa de TESTE_CHAT_ID com um chat de teste, diferente do canal")

    log_geral = json.loads(log_path.read_text(encoding="utf-8")) if log_path.exists() else []
    espera = ritmo.motivo_para_esperar(cfg, log_geral, agora_utc())
    falta = ritmo.segundos_que_faltam(cfg, log_geral, agora_utc())
    if falta and not simular and not ritmo.motivo_para_esperar(cfg, log_geral, agora_utc() + timedelta(seconds=falta)):
        print(f"[Geral] Faltam {falta:.0f} s para o intervalo mínimo: esperando")
        time.sleep(falta)
        espera = ritmo.motivo_para_esperar(cfg, log_geral, agora_utc())
    if simular:
        print(f"[Simulação] A rodada real postaria agora? {'NÃO: ' + espera if espera else 'SIM'}")
    elif espera:
        print(f"[Geral] Nada a postar agora: {espera}")
        return

    max_posts = cfg.get("max_posts_per_run", 1)
    limites = {"": cfg.get("max_sem_nicho", 1)}  # filial → máximo por rodada ("" = sem nicho)
    horas_max = float(cfg.get("horas_sem_conferir", HORAS_SEM_CONFERIR))
    # Sem repetir o mesmo produto ou um quase igual (outra loja, outro canal, 127V/220V)
    nomes_geral = {chave_produto(e.get("nome", "")) for e in log_geral}
    palavras_geral = [palavras_produto(e.get("nome", "")) for e in log_geral]
    falhas, novos, por_filial = [], [], {}
    postados = 0

    for entry, filial, cfg_filial in fila_do_geral(cfg, log_geral, log_path.parent / "estado.json", simular):
        if postados >= max_posts:
            break
        if por_filial.get(filial, 0) >= limites.get(filial, cfg.get("max_por_filial", 1)):
            continue
        p = entry.get("produto_data")
        nome = (p or {}).get("productName") or entry.get("nome", "")
        chave, palavras = chave_produto(entry.get("nome", "")), palavras_produto(nome)
        if chave in nomes_geral or parecido(palavras, palavras_geral):
            continue
        if not p:
            print(f"[Geral] Produto sem dados completos no log, pulando: {nome}")
            continue

        def confere(produto):
            return conferir(produto, entry.get("postado_em") or "", horas_max, agora_utc(),
                            cfg_filial.get("link_publico") or "")
        origem = filial or "sem nicho"
        p, motivo = confere(p)
        if p and entry.get("_novo"):
            # A chamada da IA pode demorar minutos: escreve só para a que vai sair e confere de novo depois
            redator.aplicar(p, "geral")
            p, motivo = confere(p)
        # Lomadee e Shopee: link com o sub-ID do Geral, para a métrica separar o repost do post no nicho
        if p and p.get("fonte") in ("lomadee", "shopee"):
            p = dict(p)
            p["offerLink"] = link_com_origem(p, "tg", "geral")
        print(f"[Conferência] {'ok' if p else 'NÃO SAI'} ({origem}) {nome[:60]}: {motivo}")
        if not p:
            continue  # não serve mais: tenta a próxima
        # A hora real de novo, colada no envio: as consultas acima podem ter atravessado as 22h
        espera = "" if simular else ritmo.motivo_para_esperar(cfg, log_geral, agora_utc())
        if espera:
            print(f"[Geral] Parando antes do envio: {espera}")
            break
        try:
            postar_oferta(destino, p, extra=convite_nicho(cfg_filial.get("link_publico") or "",
                                                          cfg_filial.get("channel_name") or filial))
        except ErroDoCanal as e:
            falhas.append(str(e))
            print(f"[Geral] ERRO: {e} — parando esta execução")
            break
        except Exception as e:
            falhas.append(f"{nome[:50]}: {e}")
            print(f"[Geral] ERRO ao postar {nome[:50]}: {e}")
            continue
        print(f"{'[Simulação] Enviado ao chat de teste' if simular else '[Geral] Postado'} ({origem}): {nome[:60]}")
        postados += 1
        por_filial[filial] = por_filial.get(filial, 0) + 1
        nomes_geral.add(chave)
        palavras_geral.append(palavras)
        if entry.get("_novo"):
            novos.append(p)
        log_geral.append({
            "itemId": str(entry.get("itemId", "")),
            "nome": entry.get("nome", ""),
            "score": entry.get("score", 0),
            "canal": filial,
            "postado_em": _agora(),
            # só as que nasceram no Geral: a página da bio e os avisos leem daqui
            **({"produto_data": p} if entry.get("_novo") else {}),
        })

    if simular:
        print(f"[Simulação] Concluída: {postados} oferta(s) no chat de teste; histórico, bio e avisos VIP não mudaram")
        _encerrar_com_falhas(falhas)
        return
    if novos:
        vip.avisar(novos, cfg)
    if postados:
        bio.atualizar("geral", dict(cfg, channel_name="Outros achados"), log_geral, novos=novos)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(json.dumps(log_geral[-200:], ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Geral] Concluido: {postados} oferta(s) postada(s)")
    _encerrar_com_falhas(falhas)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uso: python src/main.py <canal> [--mock]")
        sys.exit(1)

    canal = sys.argv[1]
    usar_mock, simular = "--mock" in sys.argv, "--simular" in sys.argv
    try:
        run(canal, mock=usar_mock, simular=simular)
    except Exception as e:
        # erro inesperado também conta como rodada que falhou (vigia de riscos, 10/12/2026)
        if not usar_mock and not simular:
            import cotas
            cotas.producao(False, f"{canal}: {e}")
        raise
