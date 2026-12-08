"""
lomadee_fetch.py — Busca produtos na API nova da Lomadee (api.lomadee.com.br)

Docs: https://docs.lomadee.com.br/api-reference/introduction

Autenticação: header x-api-key (secret LOMADEE_SOURCE_ID ou LOMADEE_API_KEY).
A API antiga (api.lomadee.com/v3 + sourceId) foi desativada.

Fluxo:
  1. buscar_produtos_lomadee(canal)  → GET /affiliate/products (busca por palavra-chave)
  2. gerar_link_afiliado(produto)    → POST /affiliate/shortener/url (link rastreado)
     Chamado só para os produtos que serão postados, para poupar requisições
     (limite: 60 requisições por minuto).
"""

import os
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone

import requests

LOMADEE_API = "https://api.lomadee.com.br"
# Os workflows ainda passam o secret com o nome antigo (LOMADEE_SOURCE_ID);
# basta colocar a chave nova nele. LOMADEE_API_KEY também é aceito.
LOMADEE_API_KEY = os.getenv("LOMADEE_API_KEY") or os.getenv("LOMADEE_SOURCE_ID", "")

# Desconto acima disso costuma ser erro de cadastro ("de R$ 9.999 por R$ 99")
DESCONTO_MAXIMO_CONFIAVEL = 0.85

# Máximo de páginas por palavra-chave (5 palavras × 4 páginas = 20 requisições)
MAX_PAGINAS = 4

# Lojas que não dá para validar daqui e mandam link quebrado. Rovitex (18/11/2026):
# para o servidor do GitHub a página de produto abre, mas no navegador no Brasil
# boa parte dos produtos dá 404 "Oops! Página não encontrada".
# Cada canal pode bloquear outras em `lojas_bloqueadas` no config.yml.
DOMINIOS_BLOQUEADOS = {"rovitex.com.br"}

# Termos usados quando o config.yml do canal não tem a lista "termos"
CANAL_PARA_KEYWORDS = {
    "tech":   ["smartphone", "notebook", "headphone", "smart tv", "tablet"],
    "pet":    ["ração cachorro", "ração gato", "petisco pet", "brinquedo pet"],
    "beleza": ["perfume", "shampoo", "creme hidratante", "maquiagem", "protetor solar"],
    "casa":   ["panela", "organizador", "luminária", "tapete", "cama"],
    "moda":   ["tênis", "camiseta", "mochila", "calça jeans", "bolsa"],
}

# Quantos termos cada execução busca (5 termos × até 4 páginas = 20 requisições,
# dentro do limite de 60 por minuto da Lomadee)
TERMOS_POR_EXECUCAO = 5

BRASILIA = timezone(timedelta(hours=-3))


def escolher_termos(termos: list, n: int = TERMOS_POR_EXECUCAO, agora: datetime | None = None) -> list:
    """
    Rodízio de termos: cada execução pega os próximos `n` da lista, voltando ao
    começo quando acaba. A posição vem da data e do turno (manhã, almoço, noite),
    então não precisa guardar estado. Com 3 execuções por dia e 15 termos,
    todos os termos são usados uma vez por dia.
    """
    if len(termos) <= n:
        return list(termos)
    agora = (agora or datetime.now(timezone.utc)).astimezone(BRASILIA)
    turno = 0 if agora.hour < 11 else 1 if agora.hour < 17 else 2
    execucao = agora.date().toordinal() * 3 + turno
    inicio = (execucao * n) % len(termos)
    return [termos[(inicio + i) % len(termos)] for i in range(n)]


def _headers() -> dict:
    return {
        "x-api-key": LOMADEE_API_KEY,
        "Content-Type": "application/json",
        "User-Agent": "FafitoOfertas/1.0",
    }


def buscar_produtos_lomadee(canal: str, limit: int = 100, termos: list | None = None) -> list:
    """Busca produtos por palavra-chave (em rodízio) e devolve no formato padrão do bot."""
    if not LOMADEE_API_KEY:
        print("[Lomadee] Chave da API não configurada (secret LOMADEE_SOURCE_ID), pulando...")
        return []

    todos_termos = termos or CANAL_PARA_KEYWORDS.get(canal, [])
    if not todos_termos:
        return []
    keywords = escolher_termos(todos_termos)
    print(f"[Lomadee] Termos desta execução ({len(keywords)} de {len(todos_termos)}): {', '.join(keywords)}")

    listar_canais()

    todos = []
    for keyword in keywords:
        try:
            itens = _buscar_keyword(keyword, limit)
        except _ChaveRecusada as e:
            print(f"[Lomadee] Chave recusada: {e}")
            break  # não adianta tentar as outras palavras
        except Exception as e:
            print(f"[Lomadee] Erro ao buscar '{keyword}': {e}")
            continue
        normalizados = [n for item in itens if (n := _normalizar_produto(item))]
        print(f"[Lomadee] '{keyword}': {len(itens)} encontrados, {len(normalizados)} com desconto")
        todos.extend(normalizados)

    # Remove duplicatas por ID
    vistos = set()
    resultado = []
    for p in todos:
        if p["itemId"] not in vistos:
            vistos.add(p["itemId"])
            resultado.append(p)

    return resultado


class _ChaveRecusada(Exception):
    pass


def _buscar_keyword(keyword: str, limit: int) -> list:
    """
    Busca até `limit` produtos de uma palavra-chave, página por página.
    A API pode devolver menos itens por página do que o pedido, então
    continua pedindo a próxima até juntar `limit`, acabar o resultado
    ou bater MAX_PAGINAS (para respeitar o limite de 60 requisições/min).
    """
    itens = []
    for pagina in range(1, MAX_PAGINAS + 1):
        resp = requests.get(
            f"{LOMADEE_API}/affiliate/products",
            params={
                "search": keyword,
                "isAvailable": "true",
                "limit": max(1, min(limit, 100)),
                "page": pagina,
            },
            timeout=20,
            headers=_headers(),
        )
        if resp.status_code in (401, 403):
            raise _ChaveRecusada(f"{resp.status_code} {resp.text[:200]}")
        if resp.status_code >= 400 and itens:
            break  # falhou no meio: aproveita o que já veio
        resp.raise_for_status()
        corpo = resp.json()
        pagina_itens = corpo.get("data") or []
        itens.extend(pagina_itens)
        total = corpo.get("count") or 0
        if not pagina_itens or len(itens) >= limit or len(itens) >= total:
            break
    return itens[:limit]


# Avisos de diagnóstico que só precisam aparecer uma vez por execução
_avisos = {"preco_texto": False, "link": 0}


def _num(valor) -> float:
    """
    Converte o preço para número. A API às vezes manda texto ("19990",
    "199.90" ou "199,90") em vez de número; valor inválido vira 0.
    """
    if isinstance(valor, (int, float)):
        return float(valor)
    if isinstance(valor, str):
        # tira símbolo de moeda e espaços ("R$ 36,00", "$ 36,00")
        texto = re.sub(r"[^\d,.\-]", "", valor)
        if "," in texto:  # formato brasileiro: 1.299,90
            texto = texto.replace(".", "").replace(",", ".")
        try:
            return float(texto)
        except ValueError:
            return 0.0
    return 0.0


def _melhor_preco(item: dict):
    """Entre as variações disponíveis do produto, devolve (preço, preço original) da mais barata, em reais."""
    melhor = None
    for opcao in item.get("options") or []:
        if opcao.get("available") is False:
            continue
        for pr in opcao.get("pricing") or []:
            if isinstance(pr.get("price"), str) and not _avisos["preco_texto"]:
                # Mostra uma vez no log para conferir a unidade (centavos ou reais)
                print(f"[Lomadee] Preço veio como texto: {pr}")
                _avisos["preco_texto"] = True
            preco = _num(pr.get("price"))
            original = _num(pr.get("listPrice")) or preco
            if preco > 0 and (melhor is None or preco < melhor[0]):
                melhor = (preco, original)
    return melhor


def eh_livraria(url: str) -> bool:
    """True se o link é de livraria (ex.: livrariascuritiba.com.br). Livro com
    título de nicho ("Cama De Gato", "Os Sete Relógios") só serve no canal Livros."""
    dominio = re.sub(r"^https?://(www\.)?", "", str(url or "").lower()).split("/")[0]
    return "livraria" in dominio


def loja_bloqueada(url: str, extras: list | None = None) -> bool:
    """True se o domínio do link está na lista de lojas bloqueadas."""
    dominio = re.sub(r"^https?://(www\.)?", "", str(url or "").lower()).split("/")[0]
    bloqueadas = DOMINIOS_BLOQUEADOS | {d.lower().removeprefix("www.") for d in extras or []}
    return any(dominio == d or dominio.endswith("." + d) for d in bloqueadas)


def _normalizar_produto(item: dict) -> dict | None:
    if item.get("available") is False or not item.get("url"):
        return None
    if loja_bloqueada(item["url"]):
        return None

    precos = _melhor_preco(item)
    if not precos:
        return None
    preco, preco_original = precos

    desconto = 0.0
    if preco_original > preco:
        desconto = (preco_original - preco) / preco_original

    if desconto < 0.10 or desconto > DESCONTO_MAXIMO_CONFIAVEL:
        return None

    imagens = item.get("images") or []
    imagem = imagens[0].get("url", "") if imagens else ""

    return {
        "itemId": f"lmd-{item.get('_id') or item.get('id', '')}",
        "productName": (item.get("name") or "")[:100],
        # A Lomadee manda o preço em reais (ex.: 69.9). Conferido em 18/11/2026:
        # tratar como centavos fazia os posts saírem 100x mais baratos (R$ 0,70).
        "priceMin": round(preco * 100_000),   # reais → formato da Shopee (reais × 100000)
        "priceDiscountRate": round(desconto, 4),
        # A Lomadee não informa nota, vendas nem frete: None = "sem informação".
        # O curator ignora esses critérios em vez de dar nota baixa.
        "ratingStar": None,
        "sales": None,
        "freeShipping": None,
        "offerLink": "",            # preenchido por gerar_link_afiliado()
        "productLink": item["url"],
        "imagem": imagem,
        "fonte": "lomadee",
        "_lomadee_org": item.get("organizationId", ""),
    }


def listar_canais() -> list:
    """
    Mostra no log os canais de divulgação que a Lomadee enxerga na conta.
    O encurtador gera um link por canal: sem canal ativo, nenhum link sai.
    """
    try:
        resp = requests.get(f"{LOMADEE_API}/affiliate/channels", timeout=20, headers=_headers())
        if resp.status_code >= 400:
            print(f"[Lomadee] Não foi possível listar os canais ({resp.status_code}): {resp.text[:200]}")
            return []
        canais = resp.json().get("data") or []
    except Exception as e:
        print(f"[Lomadee] Erro ao listar canais: {e}")
        return []

    if not canais:
        print("[Lomadee] ATENÇÃO: a conta não tem nenhum canal de divulgação cadastrado — "
              "cadastre um no painel da Lomadee, senão nenhum link de afiliado é gerado")
    else:
        resumo = ", ".join(f"{c.get('name')} ({'ativo' if c.get('active') else 'inativo'})" for c in canais)
        print(f"[Lomadee] Canais da conta: {resumo}")
    return canais


# Lojas (organizationId) que já devolveram lista vazia nesta execução:
# os outros produtos delas são pulados sem gastar requisição
_orgs_sem_link = set()

# Limite de produtos testados por execução (cada um pode gerar uma chamada ao
# encurtador, que permite 60 por minuto). Muitos produtos do catálogo estão
# fora do ar, então o limite é folgado.
MAX_TENTATIVAS_LINK = 40
_tentativas_link = {"n": 0}

# Cupons/ofertas têm limite próprio: não podem ficar sem vez porque os
# produtos gastaram as tentativas
MAX_TENTATIVAS_CAMPANHA = 10
_tentativas_campanha = {"n": 0}

# Páginas de produto recusadas por loja. Loja que bloqueia o robô (403, como a
# Vestis) ou cujas páginas vêm vazias é pulada depois de poucas falhas, para não
# gastar as tentativas da execução inteira com ela.
MAX_FALHAS_PAGINA_POR_LOJA = 3
_falhas_pagina = {}


def _registrar_falha_pagina(org: str, bloqueio: bool = False):
    _falhas_pagina[org] = _falhas_pagina.get(org, 0) + 1
    if bloqueio or _falhas_pagina[org] >= MAX_FALHAS_PAGINA_POR_LOJA:
        _orgs_sem_link.add(org)
        motivo = "bloqueia o acesso do robô" if bloqueio else f"{_falhas_pagina[org]} páginas recusadas"
        print(f"[Lomadee] Loja {_nomes_lojas.get(org) or org}: {motivo} — pulando os outros produtos dela")


def _avisar_limite(tipo: str, limite: int):
    if not _avisos.get(f"limite_{tipo}"):
        _avisos[f"limite_{tipo}"] = True
        print(f"[Lomadee] Limite de {limite} tentativas de {tipo} atingido nesta execução")


# Resultado da checagem de cada loja: True (ativa), False (desativada), None (não deu para saber)
_lojas_ativas = {}
_nomes_lojas = {}  # organizationId → nome da loja (usado no post de cupom)


def _loja_ativa(org: str):
    """
    Consulta a loja na Lomadee. A busca de produtos também traz lojas que estão
    desativadas para o afiliado; o link delas é gerado, mas abre a página
    "brand is disabled". Devolve False para essas, para não postar.
    """
    if org in _lojas_ativas:
        return _lojas_ativas[org]
    ativa = None
    try:
        resp = requests.get(f"{LOMADEE_API}/affiliate/brands/{org}", timeout=20, headers=_headers())
        if resp.status_code == 404:
            ativa = False
            print(f"[Lomadee] Loja {org} não encontrada para a conta — pulando")
        elif resp.status_code < 400:
            loja = resp.json()
            if isinstance(loja, dict) and isinstance(loja.get("data"), dict):
                loja = loja["data"]
            if (loja or {}).get("name"):
                _nomes_lojas[org] = loja["name"]
            rede = (loja or {}).get("network") or {}
            if rede.get("active") is False:
                ativa = False
                print(f"[Lomadee] Loja {loja.get('name') or org} está desativada — pulando")
            elif rede.get("active") is True:
                ativa = True
        else:
            print(f"[Lomadee] Não foi possível consultar a loja {org} ({resp.status_code})")
    except Exception as e:
        print(f"[Lomadee] Erro ao consultar a loja {org}: {e}")
    _lojas_ativas[org] = ativa
    return ativa


_HEADERS_NAVEGADOR = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9",
}

# Títulos de página de erro (já sem acento e em minúsculas)
_TITULOS_NAO_ENCONTRADO = (
    "nao encontrad", "not found", "oops", "pagina inexistente", "produto indisponivel",
)


_MARCADOR_PRODUTO = re.compile(
    r'"@type"\s*:\s*"Product"'
    r'|property=["\']og:type["\']\s+content=["\']product'
    r'|content=["\']product["\']\s+property=["\']og:type'
    r'|itemtype=["\']https?://schema\.org/Product',
    re.I,
)


def _pagina_existe(url: str) -> bool:
    """
    Abre a página do produto na loja (seguindo redirecionamentos). O catálogo
    da Lomadee traz produtos que já saíram do site: o link de afiliado funciona,
    mas cai numa página "Não encontrado" (HTTP 404).
    """
    return _checar_pagina(url) == "ok"


def _checar_pagina(url: str) -> str:
    """Devolve "ok", "bloqueio" (403/429: a loja recusa o robô) ou "falha"."""
    if not url:
        return "falha"
    try:
        # Cabeçalhos de navegador: algumas lojas (VTEX) respondem 200 para robôs
        # numa página que, no navegador, é 404 "Oops! Página não encontrada".
        resp = requests.get(url, timeout=20, allow_redirects=True, headers=_HEADERS_NAVEGADOR)
    except Exception as e:
        print(f"[Lomadee] Não foi possível abrir a página do produto ({e}) — pulando")
        return "falha"
    titulo = re.search(r"<title[^>]*>([^<]*)", resp.text or "", re.I)
    titulo = _sem_acento(titulo.group(1)) if titulo else ""
    if resp.status_code in (403, 429):
        print(f"[Lomadee] Loja recusou o acesso ({resp.status_code}, "
              f"título {titulo[:50]!r}) — pulando: {url[:90]}")
        return "bloqueio"
    if resp.status_code >= 400 or any(t in titulo for t in _TITULOS_NAO_ENCONTRADO):
        print(f"[Lomadee] Página do produto fora do ar ({resp.status_code}, "
              f"título {titulo[:50]!r}) — pulando: {url[:90]}")
        return "falha"
    # Exige sinal de página de produto. Algumas lojas (Rovitex/VTEX) respondem
    # 200 para o servidor do GitHub numa página que no navegador é 404; a página
    # de produto de verdade traz os dados estruturados (JSON-LD Product / og:type).
    if not _MARCADOR_PRODUTO.search(resp.text or ""):
        print(f"[Lomadee] Página sem dados de produto (título {titulo[:50]!r}) — pulando: {url[:90]}")
        return "falha"
    print(f"[Lomadee] Página ok ({resp.status_code}): {titulo[:60]!r}")
    return "ok"


def _link_funciona(url: str) -> bool:
    """
    Abre o link curto sem seguir o redirecionamento. Link bom redireciona (3xx)
    para a loja; link de loja desativada responde com a página "brand is disabled".
    """
    try:
        resp = requests.get(url, timeout=15, allow_redirects=False,
                            headers={"User-Agent": "FafitoOfertas/1.0"})
    except Exception as e:
        print(f"[Lomadee] Não foi possível testar o link {url}: {e}")
        return False
    destino = resp.headers.get("Location", "") if hasattr(resp, "headers") else ""
    texto = (resp.text or "")[:3000].lower()
    if resp.status_code >= 400 or "disabled" in texto or "disabled" in destino.lower():
        print(f"[Lomadee] Link {url} não abre a loja ({resp.status_code}): {texto[:120]!r}")
        return False
    if not 300 <= resp.status_code < 400 and not _avisos.get("link_200"):
        # Não redirecionou: registra uma vez para conferir se é página válida
        _avisos["link_200"] = True
        print(f"[Lomadee] Link {url} respondeu {resp.status_code} sem redirecionar: {texto[:200]!r}")
    return True


def gerar_link_afiliado(produto: dict, mdasc: str = "") -> str:
    """
    Gera o link rastreado (encurtado) do produto na Lomadee.
    Devolve "" se não conseguir; nesse caso o produto não deve ser postado,
    porque o link comum da loja não gera comissão.
    Antes de devolver, confere se a loja está ativa e se o link abre.
    mdasc: sub-ID do clique (rastreio.sub_id), que volta nos pedidos da Lomadee.
    """
    org = produto.get("_lomadee_org", "")
    if org in _orgs_sem_link:
        return ""
    if _tentativas_link["n"] >= MAX_TENTATIVAS_LINK:
        _avisar_limite("produto", MAX_TENTATIVAS_LINK)
        return ""
    _tentativas_link["n"] += 1
    if _loja_ativa(org) is False:
        _orgs_sem_link.add(org)
        return ""
    pagina = _checar_pagina(produto.get("productLink", ""))
    if pagina != "ok":
        # Produto saiu do site da loja (continua no catálogo da Lomadee)
        # ou a loja recusa o robô: depois de poucas falhas, pula a loja inteira
        _registrar_falha_pagina(org, bloqueio=(pagina == "bloqueio"))
        return ""
    link = _pedir_link(produto, org, mdasc=mdasc)
    if link and not _link_funciona(link):
        _orgs_sem_link.add(org)
        return ""
    return link


def link_com_mdasc(produto: dict, mdasc: str) -> str:
    """Outro link curto do produto JÁ postado (loja e página conferidas antes), com outro sub-ID:
    o mesmo produto no canal Geral, na página da bio ou no vídeo. "" se não der."""
    org = produto.get("_lomadee_org", "")
    if not org or not produto.get("productLink") or org in _orgs_sem_link:
        return ""
    return _pedir_link(produto, org, mdasc=mdasc)


def _pedir_link(produto: dict, org: str, corpo: dict | None = None, mdasc: str = "") -> str:
    """
    Chama o encurtador da Lomadee e devolve o primeiro link curto.
    `corpo` troca o pedido padrão (produto, type=Custom) pelo de uma campanha
    (type=Coupon/Offer com featureId).
    mdasc: sub-ID do clique ("?mdasc=" no link); os pedidos voltam com ele (docs.lomadee.com.br,
    "Click sub-ID"). Só letras, números, - e _, e nunca dado pessoal.
    """
    corpo = dict(corpo or {
        "organizationId": produto.get("_lomadee_org", ""),
        "type": "Custom",
        "url": produto.get("productLink", ""),
    })
    if mdasc:
        corpo["mdasc"] = mdasc
    try:
        resp = requests.post(
            f"{LOMADEE_API}/affiliate/shortener/url",
            json=corpo,
            timeout=20,
            headers=_headers(),
        )
        if resp.status_code >= 400:
            print(f"[Lomadee] Encurtador respondeu {resp.status_code}: {resp.text[:300]}")
            return ""
        canais = resp.json()
        if isinstance(canais, dict):
            canais = canais.get("data", [canais])
        if isinstance(canais, dict):
            canais = [canais]
        if not canais:
            # Nenhum canal da conta pode gerar link para esta loja
            _orgs_sem_link.add(org)
            print(f"[Lomadee] Loja {org} sem canal liberado para link — pulando os produtos dela")
            return ""
        mensagens = []
        for canal in canais:
            if not isinstance(canal, dict):
                continue
            urls = canal.get("shortUrls") or []
            if urls:
                return urls[0]
            if canal.get("message"):
                mensagens.append(canal["message"])
        if mensagens:
            # A loja recusou todos os canais (tipo de canal não aceito ou
            # afiliação pendente): os outros produtos dela também seriam recusados
            _orgs_sem_link.add(org)
            print(f"[Lomadee] Loja {org} bloqueou o link: {'; '.join(sorted(set(mensagens)))}")
            return ""
        # Sem link e sem mensagem: mostra a resposta (só as 2 primeiras vezes)
        # para descobrir o formato que a API está devolvendo
        if _avisos["link"] < 2:
            _avisos["link"] += 1
            print(
                f"[Lomadee] Encurtador sem link ({resp.status_code}) "
                f"org={produto.get('_lomadee_org', '')!r}: {resp.text[:400]}"
            )
    except Exception as e:
        print(f"[Lomadee] Erro ao gerar link de afiliado: {e}")
    return ""


# ---------------------------------------------------------------------------
# Campanhas: cupons genéricos e ofertas das lojas (GET /affiliate/campaigns)
# Cupom pessoal (PersonalCoupon) fica de fora: é individual, não serve para canal.
# ---------------------------------------------------------------------------

MAX_PAGINAS_CAMPANHAS = 3  # 20 campanhas por página


def _sem_acento(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


def _listar_campanhas() -> list:
    campanhas = []
    for pagina in range(1, MAX_PAGINAS_CAMPANHAS + 1):
        resp = None
        for tentativa in range(2):  # a API às vezes responde 500; tenta de novo uma vez
            resp = requests.get(
                f"{LOMADEE_API}/affiliate/campaigns",
                params={"types": "GenericCoupon,Offer", "status": "onTime",
                        "limit": 20, "page": pagina},
                timeout=20,
                headers=_headers(),
            )
            if resp.status_code < 500:
                break
            time.sleep(2)
        if resp.status_code in (401, 403):
            print(f"[Campanhas] Chave sem acesso às campanhas ({resp.status_code}) — "
                  f"gere uma chave com o escopo campaigns:read: {resp.text[:150]}")
            return []
        if resp.status_code >= 400:
            print(f"[Campanhas] Página {pagina} falhou ({resp.status_code}): {resp.text[:150]}")
            break  # fica com as páginas que já vieram

        corpo = resp.json()
        dados = corpo.get("data") or []
        if isinstance(dados, dict):
            dados = [dados]
        campanhas.extend(dados)
        total_paginas = (corpo.get("meta") or {}).get("totalPages") or 1
        if not dados or pagina >= total_paginas:
            break
    return campanhas


def buscar_campanhas(categorias: list, termos: list, ja_postados: set) -> list:
    """
    Campanhas ativas que combinam com o canal: alguma categoria da campanha
    contém um item de `categorias`, ou o nome/descrição cita um dos `termos`.
    Devolve as ainda não postadas, cupons e destaques primeiro.
    """
    if not LOMADEE_API_KEY:
        return []
    try:
        campanhas = _listar_campanhas()
    except Exception as e:
        print(f"[Campanhas] Erro ao buscar: {e}")
        return []

    # Resumo das categorias disponíveis: serve para calibrar o config.yml
    contagem = {}
    for c in campanhas:
        for cat in c.get("categories") or []:
            contagem[cat] = contagem.get(cat, 0) + 1
    resumo = ", ".join(f"{k} ({v})" for k, v in sorted(contagem.items(), key=lambda x: -x[1])[:15])
    print(f"[Campanhas] {len(campanhas)} ativas. Categorias: {resumo or 'nenhuma informada'}")

    cats = [_sem_acento(c) for c in categorias or []]
    palavras = [_sem_acento(t) for t in termos or []]
    escolhidas = []
    for c in campanhas:
        cid = str(c.get("id") or "")
        if not cid or f"cmp-{cid}" in ja_postados or not c.get("organizationId"):
            continue
        if c.get("type") == "GenericCoupon" and not c.get("code"):
            continue  # cupom sem código não tem o que divulgar
        cats_c = [_sem_acento(x) for x in c.get("categories") or []]
        texto = _sem_acento(f"{c.get('name', '')} {c.get('description', '')}")
        cita_termo = any(re.search(rf"\b{re.escape(p)}\b", texto) for p in palavras)
        if any(k in cc for k in cats for cc in cats_c) or cita_termo:
            escolhidas.append(c)

    escolhidas.sort(key=lambda c: (
        c.get("type") != "GenericCoupon",          # cupons primeiro
        not c.get("isHighlight"),                  # depois os destaques
        ((c.get("period") or {}).get("endAt") or "9999"),  # e os que acabam antes
    ))
    print(f"[Campanhas] {len(escolhidas)} combinam com o canal e ainda não foram postadas")
    return escolhidas


def gerar_link_campanha(campanha: dict, mdasc: str = "") -> str:
    """Link rastreado da campanha (type Coupon/Offer + featureId), conferindo loja e link."""
    org = campanha.get("organizationId", "")
    nome = str(campanha.get("name", ""))[:50]
    if org in _orgs_sem_link:
        print(f"[Campanhas] '{nome}': loja já recusada nesta execução — pulando")
        return ""
    if _tentativas_campanha["n"] >= MAX_TENTATIVAS_CAMPANHA:
        _avisar_limite("campanha", MAX_TENTATIVAS_CAMPANHA)
        return ""
    _tentativas_campanha["n"] += 1
    if _loja_ativa(org) is False:
        _orgs_sem_link.add(org)
        return ""
    corpo = {
        "organizationId": org,
        "type": "Coupon" if campanha.get("type") == "GenericCoupon" else "Offer",
        "featureId": str(campanha.get("id")),
    }
    link = _pedir_link({"_lomadee_org": org}, org, corpo, mdasc=mdasc)
    if link and not _link_funciona(link):
        return ""
    if link:
        campanha["_loja"] = _nomes_lojas.get(org, "")
    else:
        print(f"[Campanhas] '{nome}': sem link de afiliado — pulando")
    return link
