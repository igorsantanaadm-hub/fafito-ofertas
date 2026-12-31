"""
telegram_fontes.py — Ofertas da Amazon, AliExpress, Shopee e Mercado Livre tiradas de canais PÚBLICOS do Telegram.

Lê a prévia pública do canal (https://t.me/s/<canal>), a mesma que abre no navegador: sem login,
sem API ID e sem número de telefone. Leitura de prévia, preço e cupom portada do pega-oferta
(github.com/matheusmongarde/pega-oferta, MIT, src/lib/telegram-publico.ts, preco.ts, parser.ts).

Do post só sai o FATO da oferta (qual produto, preço, cupom). Nada do texto ou da foto do outro
canal é copiado, e o link dele nunca é usado:
  - Amazon: o código do produto (ASIN) vira amazon.com.br/dp/<ASIN>?tag=fafito-20. Nada lê o site
    da Amazon: o link curto (amzn.to) só é desdobrado pelo endereço do redirecionamento. O post sai
    com "Preço de <hora do post original>", como pede o Associados.
  - AliExpress: o número do produto vai para a API oficial (productdetail.get) com o SEU tracking ID:
    nome, preço, foto e link vêm da API, como na busca normal.
  - Shopee: só com a Open API liberada (SHOPEE_APP_ID/SECRET): o link vira o seu, com sub-ID, e a API
    completa a foto e o preço cheio.
  - Mercado Livre: o link do produto ganha a SUA etiqueta (ml_fetch.link_afiliado_ml). O link curto
    meli.la abre a vitrine pública de quem divulgou: dela só saem o produto em destaque, a foto e os preços.
  - Outras lojas: ficam de fora.

config.yml do canal:
  fontes_telegram:     # canais públicos de ofertas do nicho: @nome, nome ou https://t.me/nome
    - nomedocanal
  telegram_horas: 3    # só posts das últimas N horas (padrão 3: preço velho não sai)

Reaproveitar oferta de canal de outra pessoa é responsabilidade de quem liga a fonte: confira as
regras do canal e prefira canais que não proíbem. Canal privado e grupo não têm prévia pública.
"""

import html as html_mod
import json
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

import requests

NOME_CANAL = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")
BRT = timezone(timedelta(hours=-3))
CABECALHO = {"User-Agent": "Mozilla/5.0 (FafitoOfertas; leitura da previa publica)"}
AMAZON_TAG = os.getenv("AMAZON_TAG") or "fafito-20"


# ---------------------------------------------------------------- prévia pública do canal

def canal_da_url(valor: str) -> str | None:
    """'https://t.me/canal', 't.me/s/canal', '@canal' ou 'canal' → 'canal'. None se não for canal público."""
    bruto = str(valor or "").strip()
    if bruto.startswith("@"):
        bruto = bruto[1:]
    if NOME_CANAL.match(bruto):
        return bruto
    m = re.match(r"^(?:https?://)?(?:www\.)?(?:t\.me|telegram\.me)/(?:s/)?([^/?#]+)", bruto, re.I)
    if not m or m.group(1) == "joinchat" or m.group(1).startswith("+"):
        return None  # convite de grupo/canal privado: não tem prévia pública
    return m.group(1) if NOME_CANAL.match(m.group(1)) else None


def html_para_texto(trecho: str) -> str:
    """HTML do texto do post → texto puro, com o endereço real de cada link."""
    def link(m):
        destino = html_mod.unescape(m.group(1)).strip()
        visivel = html_mod.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        if not re.match(r"^https?://", destino, re.I):
            return visivel
        sem = lambda u: re.sub(r"^https?://", "", u, flags=re.I).rstrip("…").removesuffix("...")  # noqa: E731
        if not visivel or sem(destino).startswith(sem(visivel)):
            return f" {destino} "
        return f"{visivel} {destino} "
    texto = re.sub(r'<a\b[^>]*?\bhref="([^"]*)"[^>]*>([\s\S]*?)</a>', link, trecho, flags=re.I)
    texto = re.sub(r"<br\s*/?>", "\n", texto, flags=re.I)
    texto = html_mod.unescape(re.sub(r"<[^>]+>", "", texto))
    linhas = [re.sub(r"[ \t]+", " ", linha).strip() for linha in texto.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(linhas)).strip()


def ler_posts(pagina: str) -> list:
    """Posts da página de prévia, do mais antigo para o mais novo: [{id, texto, data}]."""
    posts, canal = [], ""
    for bloco in pagina.split('<div class="tgme_widget_message_wrap')[1:]:
        ref = re.search(r'data-post="([A-Za-z0-9_]+)/(\d+)"', bloco)
        if not ref:
            continue
        canal = canal or ref.group(1).lower()
        if ref.group(1).lower() != canal:
            continue
        m = re.search(r'<div class="tgme_widget_message_text js-message_text"[^>]*>([\s\S]*?)</div>', bloco)
        texto = html_para_texto(m.group(1)) if m else ""
        botoes = re.findall(r'tgme_widget_message_inline_button[^>]*href="([^"]+)"', bloco)
        if botoes:  # link que só está no botão do post
            texto += "\n" + " ".join(html_mod.unescape(b) for b in botoes)
        data = re.search(r'<time[^>]*datetime="([^"]+)"', bloco)
        if texto.strip():
            posts.append({"id": int(ref.group(2)), "texto": texto.strip(), "data": data.group(1) if data else ""})
    return sorted(posts, key=lambda p: p["id"])


def titulos_das_previas(pagina: str) -> dict:
    """{ASIN: título} do cartão que o Telegram mostra embaixo do post com link da Amazon. É o título da
    própria loja, lido na página pública do canal: a página da Amazon continua sem ser aberta."""
    titulos = {}
    for bloco in pagina.split('<div class="tgme_widget_message_wrap')[1:]:
        link = re.search(r'tgme_widget_message_link_preview"[^>]*href="([^"]+)"', bloco)
        titulo = re.search(r'class="link_preview_title"[^>]*>([\s\S]*?)</div>', bloco)
        asin = _asin(html_mod.unescape(link.group(1))) if link else ""
        texto = " ".join(html_mod.unescape(re.sub(r"<[^>]+>", "", titulo.group(1))).split()) if titulo else ""
        if asin and len(texto.split()) > 1 and not re.match(r"^(?:www\.)?amazon\b", texto, re.I):
            titulos[asin] = texto
    return titulos


def baixar_canal(canal: str) -> list:
    resp = requests.get(f"https://t.me/s/{canal}", timeout=20, headers=CABECALHO)
    resp.raise_for_status()
    return ler_posts(resp.text)


# ---------------------------------------------------------------- preço, cupom e nome

# Frete: o valor na MESMA linha, com até 12 palavras no meio ("frete para todo o Brasil R$ 15"). Vírgula,
# ponto, "!" e "|" fecham a frase ("Frete rápido, por R$ 99" é o preço).
_FRETE = re.compile(r"frete((?:(?:[ \t]*[:=–-][ \t]*|[ \t]+)[A-Za-zÀ-ÿ0-9/]+){0,12})[ \t]*[:=–-]?[ \t]*R\$\s*[\d.,]+",
                    re.I)
_FRETE_GRATIS = re.compile(r"^(?:gr[aá]tis|gratuito|free|incluso|inclu[ií]do)$", re.I)
_ANUNCIA_PRECO = re.compile(r"^(?:por|apenas|s[oó]|agora|hoje)$", re.I)
_VERBO_DO_FRETE = re.compile(r"^(?:sai|saindo|fica|ficando|custa|custando|[eé]|est[aá]|vai|vem)$", re.I)


def _fala_do_frete(meio: str) -> bool:
    """"frete por R$ 12" e "frete sai por R$ 12" são o frete; "frete Full por R$ 99" é o preço do produto."""
    palavras = re.findall(r"[A-Za-zÀ-ÿ0-9/]+", meio)
    if any(_FRETE_GRATIS.match(p) for p in palavras):
        return False
    return all(not _ANUNCIA_PRECO.match(p) or i == 0 or _VERBO_DO_FRETE.match(palavras[i - 1])
               or _ANUNCIA_PRECO.match(palavras[i - 1]) for i, p in enumerate(palavras))


def _tirar_frete(texto: str) -> str:
    def troca(m):
        # "frete Full de R$ 149,90 por R$ 99,90" é o "de... por" do produto
        de_por = (re.search(r"\bde$", m.group(1), re.I)
                  and re.match(r"[ \t]*~?[ \t]*\*?[ \t]*por\b", texto[m.end():], re.I))
        return " " if _fala_do_frete(m.group(1)) and not de_por else m.group(0)
    return _FRETE.sub(troca, texto)


# Valores que não são o preço do produto. Abatimento ("cupom de R$ 10", "R$ 50 OFF") fica de fora, mas
# "R$ 89,90 com cupom" e "desconto de R$ 199,90 por R$ 99,90" são preço.
_NAO_E_PRECO = (
    re.compile(r"R\$\s*\d[\d.,]*[ \t]*(?:(?:de|em|no)[ \t]+)?cashback\b", re.I),
    re.compile(r"R\$\s*\d[\d.,]*[ \t]*(?:(?:de|em)[ \t]+(?:desconto|cupom|cupons|frete)|off)\b", re.I),
    re.compile(r"\b(?:cupom|cupons|desconto|vale(?:-compras?)?|voucher)(?:[ \t]+[\w-]{3,20})?[ \t]*"
               r"(?:no[ \t]+valor[ \t]+)?(?:de|:)[ \t]*R\$\s*\d[\d.,]*(?![\d.,]|[ \t]*~?[ \t]*\*?[ \t]*por\b)", re.I),
    re.compile(r"(?:\d{1,2}\s*x\s*(?:de\s*)?|parcelas?\s+de\s*"
               r"|acima\s+de\s*|compras?\s+(?:a\s+partir\s+)?de\s*|m[ií]nimo\s+(?:de\s*)?|cashback\s+(?:de\s*)?"
               r"|economi[az]e?\s+(?:de\s*)?|limite\s+(?:de\s*)?)R\$\s*[\d.,]+", re.I),
)
_NUM = r"(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)"
_VALOR = r"R\$\s*" + _NUM
# "de 115,00 por 47,94" e "por 104,04 à vista": canais que escrevem o preço sem "R$"
_VALOR_SOLTO = r"(?:R\$\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d+,\d{2}|(?<=R\$)\s*\d+|(?<=R\$ )\d+)"


def _numero(texto: str) -> float:
    try:
        return float(texto.strip().replace(".", "").replace(",", "."))
    except ValueError:
        return 0.0


def extrair_precos(texto: str) -> tuple[float, float | None]:
    """(preço, preço antigo ou None). Parcela, frete, mínimo, limite, cashback e valor de
    cupom ou desconto não contam como preço."""
    limpo = _tirar_frete(texto)
    for padrao in _NAO_E_PRECO:
        limpo = padrao.sub(" ", limpo)
    de_por = re.search(r"\bde\s*:?\s*~?" + _VALOR_SOLTO + r"~?[\s\S]{0,40}?\bpor\s*:?\s*\*?" + _VALOR_SOLTO,
                       limpo, re.I)
    if de_por:
        antigo, preco = _numero(de_por.group(1)), _numero(de_por.group(2))
        if preco > 0:
            return preco, (antigo if antigo > preco else None)
    valores = [v for v in (_numero(m) for m in re.findall(_VALOR, limpo, re.I)) if v > 0]
    if not valores:
        por = re.search(r"\bpor\s*:?\s*" + _VALOR_SOLTO, limpo, re.I)
        return (_numero(por.group(1)), None) if por else (0.0, None)
    preco, antigo = min(valores), max(valores)
    # Diferença maior que 90% é outra coisa (valor de outro produto, por exemplo)
    antigo = antigo if antigo > preco >= antigo * 0.1 else None
    pct = re.search(r"\b(\d{1,2})\s*%\s*off\b", limpo, re.I)
    if antigo is None and pct and 5 <= int(pct.group(1)) <= 80:
        antigo = round(preco / (1 - int(pct.group(1)) / 100), 2)  # "19% OFF R$ 1.439,00"
    return preco, antigo


_NAO_E_CUPOM = {"ABAIXO", "EXCLUSIVO", "ATIVO", "APLICADO", "AUTOMATICO", "CARRINHO", "SITE", "APP",
                "PAGINA", "PRODUTO", "FRETE", "CUPOM", "DESCONTO", "LINK", "LOJA", "AQUI", "NA", "NO"}


def extrair_cupom(texto: str) -> str:
    """Código de cupom de verdade (maiúsculas ou com número, e com letra): 'use o cupom abaixo' não vira
    ABAIXO e 'Cupom: 631 moedas' não vira 631."""
    sem_url = re.sub(r"https?://\S+", " ", texto)
    for m in re.finditer(r"\b(?:cupo(?:m|ns)|c[oó]digo)\s*[:\-]?\s*[`\"'*]?([A-Za-z0-9_-]{4,22})", sem_url, re.I):
        c = m.group(1)
        if (c.upper() not in _NAO_E_CUPOM and re.search(r"[A-Za-z]", c)
                and (c.isupper() or re.search(r"\d", c))):
            return c.upper()
    return ""


def fala_de_cupom(texto: str) -> bool:
    return bool(re.search(r"\bcupo[mn]s?\b", re.sub(r"https?://\S+", " ", texto), re.I))


CUPOM_NA_PAGINA = "Ative o cupom na página do produto"
CUPONS_DA_LOJA = "Resgate antes os cupons na página de cupons da loja"


def condicoes(texto: str) -> list:
    """Condições do preço que o post avisa e o nosso post também precisa avisar."""
    t = re.sub(r"https?://\S+", " ", texto)
    saida = []
    if re.search(r"(resgat|ativ|aplic|cliqu|marqu)\w*\s+(?:o\s+)?cupo"
                 r"|cupo[mn]\w*\s+(?:de\s+\d+%?\s+)?(?:no|na)\s+(?:an[uú]ncio|p[aá]gina)", t, re.I):
        saida.append(CUPOM_NA_PAGINA)
    if re.search(r"resgat\w*\s+(?:todos\s+)?os\s+cupons\s+(?:dessa|desta|da|na)\s+p[aá]gina", t, re.I):
        saida.append(CUPONS_DA_LOJA)
    if re.search(r"programe\s+e\s+poupe", t, re.I):
        saida.append("Preço com Programe e Poupe")
    if re.search(r"\b(?:no|pelo)\s+app\b|exclusiv\w*\s+(?:no\s+)?app", t, re.I):
        saida.append("Preço no app")
    if re.search(r"\bprime\b", t, re.I):
        saida.append("Preço para assinantes Prime")
    return saida


def extrair_nome(texto: str) -> str:
    """A linha que descreve o produto, antes do preço e do link. Pula a frase de efeito em
    MAIÚSCULAS ("PELO MENOS ORGANIZE SUA GELADEIRA"), o subtítulo todo em minúsculas, as listas
    de vantagens (✨, ✖️, -) e as condições; tira o fim "por R$ 20,29 na Amazon" e "com 43% OFF"."""
    for bruta in texto.split("\n"):
        tem_preco_ou_link = bool(re.search(r"https?://|R\$|\d+,\d{2}", bruta))
        if re.match(r"^\s*(✨|✖|❌|✅|-|•|\*)", bruta):
            continue
        linha = re.sub(r"https?://\S+", "", bruta)
        linha = re.sub(r"\s+(?:por|de|a partir de)\s+R\$.*$|\s+com\s+\d+\s*%\s*off.*$|\s+-\s+oferta\s+\w+$"
                       r"|\s+na\s+(?:amazon|shopee|aliexpress)\s*$|\s+no\s+mercado\s+livre\s*$", "", linha, flags=re.I)
        linha = re.sub(r"[^\w\s.,;:!?%$/()+\-–'\"ºª°&]", " ", linha)
        linha = " ".join(linha.split()).strip(" -–:*")
        letras = re.findall(r"[A-Za-zÀ-ÿ]", linha)
        maiusculas = sum(c.isupper() for c in letras)
        ruim = (len(letras) < 6 or "R$" in linha or maiusculas > len(letras) * 0.8 or maiusculas == 0
                or re.match(r"^(de|por|cupo[mn]s?|c[oó]digo|link|compre|use|frete|aproveite|corre|oferta|promo"
                            r"|resgat|selecione|ative|aplique|direto|an[uú]ncio|a partir|\d+% off)\b", linha, re.I)
                or re.search(r"\b(à|a) vista\b|\bno pix\b", linha, re.I))
        if not ruim:
            return linha[:100]
        if tem_preco_ou_link:
            break  # o nome vem antes do preço e do link; depois disso é descrição
    return ""


# ---------------------------------------------------------------- links das lojas

_LOJAS_CURTAS = {"amzn.to", "a.co", "amzn.eu", "link.amazon", "meli.la"}
_IGNORAR = ("t.me", "telegram.me", "instagram.com", "youtube.com",
            "chat.whatsapp.com", "wa.me")


# Domínios das lojas: o desdobrador nunca pede uma página deles (lê só o endereço do redirecionamento)
_LOJA = ("amazon.com.br", "aliexpress.com", "aliexpress.us", "shopee.com.br", "mercadolivre.com.br")


def _proximo(url: str) -> str:
    """Para onde o link curto manda: cabeçalho Location ou Refresh. GET sem ler o corpo (alguns
    encurtadores, como o link.amazon, respondem 404 ao HEAD)."""
    try:
        with requests.get(url, allow_redirects=False, timeout=15, headers=CABECALHO, stream=True) as resp:
            destino = resp.headers.get("Location", "")
            if not destino:
                m = re.search(r"url\s*=\s*(\S+)", resp.headers.get("Refresh", ""), re.I)
                destino = m.group(1).strip("'\"") if m else ""
    except requests.RequestException:
        return ""
    return requests.compat.urljoin(url, destino) if destino else ""


def _redirecionamentos(url: str, voltas: int = 5, achar=None) -> list:
    """Endereços por onde o link curto passa. Para assim que `achar` reconhece um, e nunca pede
    a página de uma loja (amazon.com.br etc.): só lê os endereços dos redirecionamentos."""
    vistos = [url]
    for _ in range(voltas):
        host = _host(url)
        loja = any(d in host for d in _LOJA) and not host.startswith(("s.click.", "s.shopee."))
        if loja or (achar and achar(url)):
            break
        url = _proximo(url)
        if not url or url in vistos:
            break
        vistos.append(url)
    return vistos


def _host(url: str) -> str:
    return re.sub(r"^https?://", "", url.lower()).split("/")[0].split("?")[0]


def _asin(u: str) -> str:
    m = re.search(r"/(?:dp|gp/product|gp/aw/d|product)/([A-Z0-9]{10})", unquote(u), re.I)
    return m.group(1).upper() if m and "amazon.com.br" in _host(u) else ""


def _ali(u: str) -> str:
    m = re.search(r"/item/(\d{8,20})\.html|productIds?=(\d{8,20})", unquote(unquote(u)))
    return (m.group(1) or m.group(2)) if m and "aliexpress" in _host(u) else ""


def _shopee(u: str) -> str:
    # /product/<loja>/<item>, /opaanlp/<loja>/<item> (para onde o link do app manda) e /nome-i.<loja>.<item>
    m = re.search(r"shopee\.com\.br/(?:[a-z_-]+/(\d+)/(\d+)|[^?\s]*-i\.(\d+)\.(\d+))", unquote(u))
    if not m:
        return ""
    loja, item = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
    return f"https://shopee.com.br/product/{loja}/{item}"


def _ml(u: str) -> str:
    """Endereço limpo do produto (catálogo /p/MLB1, família /up/MLBU1, anúncio MLB-1-nome) ou da vitrine
    de afiliado (/social/<perfil>?...), que buscar_produtos_telegram abre para achar o produto."""
    host = _host(u)
    if not host.endswith("mercadolivre.com.br"):
        return ""
    if re.search(r"/social/[^/?#]+", u):
        return u.split("#")[0]
    m = re.search(r"/(p/MLB\d+|up/MLBU\d+)", u)
    if m:
        return f"https://www.mercadolivre.com.br/{m.group(1)}"
    m = re.search(r"/(MLB-\d+[^/?#]*)", u)
    return f"https://produto.mercadolivre.com.br/{m.group(1)}" if m else ""


def _reais_ml(trecho: str, campo: str) -> float:
    m = re.search(r'"%s":\{[^{}]*?"value":([\d.]+)' % campo, trecho)
    return float(m.group(1)) if m else 0.0


def produto_da_vitrine(html: str) -> dict | None:
    """Produto em destaque da vitrine do Mercado Livre: {url, nome, preco, antigo, imagem}. Só o PRIMEIRO
    card conta (os outros são recomendados e mudam a cada acesso). None se não der para saber.
    Ideia do pega-oferta (MIT, src/lib/vitrine-ml.ts)."""
    t = html.replace("\\u002F", "/").replace("\\/", "/")
    inicio = t.find('"id":"card-featured"')
    cards = t.find('"polycards":[', inicio) if inicio >= 0 else -1
    if cards < 0 or t.startswith('"polycards":[]', cards):
        return None
    meta = '"metadata":{'
    segundo = t.find(meta, t.find(meta, cards) + 1)
    card = t[cards:segundo if segundo > 0 else cards + 10000]
    m = re.search(r'"url":"([^"]*)"', card)
    endereco = m.group(1) if m else ""
    url = _ml(endereco if endereco.startswith("http") else "https://" + endereco) if endereco else ""
    if not url or "/social/" in url:
        return None
    og = {k: html_mod.unescape(v) for k, v in
          re.findall(r'<meta[^>]*property="og:(title|image)"[^>]*content="([^"]*)"', t)}
    titulo = re.match(r"(.+?)\s+-\s+R\$\s*([\d.,]+)\s*$", og.get("title", ""))
    imagem = og.get("image", "")
    return {"url": url, "nome": titulo.group(1)[:100] if titulo else "",
            "preco": _reais_ml(card, "current_price") or (_numero(titulo.group(2)) if titulo else 0.0),
            "antigo": _reais_ml(card, "previous_price") or None,
            "imagem": imagem if re.match(r"https://[\w.-]*mlstatic\.com/", imagem) else ""}


_ACHAR = ((_asin, "amazon"), (_ali, "aliexpress"), (_shopee, "shopee"), (_ml, "mercadolivre"))


def identificar(url: str, resolver: bool = True) -> tuple:
    """(loja, chave) do link: ('amazon', ASIN), ('aliexpress', id), ('shopee', link limpo) ou ('', '').
    Link de produto resolve direto. Link curto (amzn.to, link.amazon, s.click, s.shopee e os
    encurtadores próprios dos canais) passa pelos redirecionamentos, sem abrir a página da loja."""
    for achar, loja in _ACHAR:
        if chave := achar(url):
            return loja, chave
    if not resolver or _host(url).endswith(_IGNORAR):
        return "", ""
    reconhece = lambda u: any(achar(u) for achar, _ in _ACHAR)  # noqa: E731
    for u in _redirecionamentos(url, achar=reconhece)[1:]:
        for achar, loja in _ACHAR:
            if chave := achar(u):
                return loja, chave
    return "", ""


def _conhecida(url: str) -> bool:
    host = _host(url)
    return host in _LOJAS_CURTAS or any(x in host for x in ("amazon.com.br", "aliexpress", "shopee", "shope.ee", "mercadolivre"))


def asin_amazon(url: str) -> str:
    loja, chave = identificar(url, resolver=_conhecida(url))
    return chave if loja == "amazon" else ""


def id_aliexpress(url: str) -> str:
    loja, chave = identificar(url, resolver=_conhecida(url))
    return chave if loja == "aliexpress" else ""


def produto_shopee(url: str) -> str:
    loja, chave = identificar(url, resolver=_conhecida(url))
    return chave if loja == "shopee" else ""


# ---------------------------------------------------------------- posts → produtos do bot

def _data(texto: str):
    try:
        d = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def oferta_do_post(post: dict, canal_origem: str, orcamento: dict | None = None) -> dict | None:
    """Fatos da oferta: {loja, chave, nome, preco, antigo, cupom, condicoes, quando, origem}. None se não servir.
    orcamento: {"resolver": N} limita quantos encurtadores desconhecidos (tecno.click...) são desdobrados."""
    texto = post["texto"]
    orcamento = orcamento if orcamento is not None else {"resolver": 30}
    loja = chave = ""
    for url in re.findall(r"https?://[^\s<>\"']+", texto):
        url = url.rstrip(").,;!*_")
        pode = _conhecida(url)
        if not pode and orcamento["resolver"] > 0 and not _host(url).endswith(_IGNORAR):
            orcamento["resolver"] -= 1
            pode = True
        loja, chave = identificar(url, resolver=pode)
        if loja:
            break
    if not loja:
        return None
    # AliExpress: preço, nome e foto vêm da API; cupom e moedas do outro canal não valem aqui
    if loja == "aliexpress":
        return {"loja": loja, "chave": chave, "nome": "", "preco": 0.0, "antigo": None, "cupom": "",
                "condicoes": [], "quando": post.get("data", ""), "origem": f"{canal_origem}/{post['id']}"}
    cupom = extrair_cupom(texto)
    conds = condicoes(texto)
    if fala_de_cupom(texto) and not cupom and not {CUPOM_NA_PAGINA, CUPONS_DA_LOJA} & set(conds):
        return None  # o preço depende de um cupom que não dá para mostrar
    preco, antigo = extrair_precos(texto)
    return {"loja": loja, "chave": chave, "nome": extrair_nome(texto), "preco": preco, "antigo": antigo,
            "cupom": cupom, "condicoes": conds, "quando": post.get("data", ""),
            "origem": f"{canal_origem}/{post['id']}"}


def _produto_texto(o: dict, fonte: str, item_id: str, link: str) -> dict | None:
    """Produto montado com o nome e o preço do post (Amazon, Shopee e Mercado Livre)."""
    if not o["nome"] or o["preco"] <= 0:
        return None
    desconto = (o["antigo"] - o["preco"]) / o["antigo"] if o["antigo"] else 0.0
    quando = (_data(o["quando"]) or datetime.now(timezone.utc)).astimezone(BRT)
    return {"itemId": item_id, "productName": o["nome"], "priceMin": round(o["preco"] * 100_000),
            "priceDiscountRate": round(desconto, 4), "ratingStar": None, "sales": None, "freeShipping": None,
            "offerLink": link, "productLink": link, "fonte": fonte, "_cupom": o["cupom"],
            "_condicoes": o.get("condicoes") or [],
            "_preco_em": f"{quando:%d/%m} às {quando:%H:%M}", "_origem_tg": o["origem"],
            # como a loja chama o produto (API da Shopee, vitrine do Mercado Livre): conferir.py compara com o nome
            **({"_titulo_loja": o["titulo"]} if o.get("titulo") else {})}


def _aliexpress_por_ids(ofertas: list, cfg: dict) -> list:
    """Produtos do AliExpress pela API oficial (o mesmo formato da busca normal)."""
    import aliexpress_fetch as ali
    if not ali.configurado() or not ofertas:
        return []
    tracking = str(cfg.get("aliexpress_tracking_id") or "").strip() or ali.TRACKING_ID
    por_id = {o["chave"]: o for o in ofertas}
    try:
        itens = ali.detalhar(list(por_id), tracking)
    except Exception as e:  # noqa: BLE001
        print(f"[Telegram] AliExpress não respondeu o detalhe dos produtos: {e}")
        return []
    produtos = []
    for item in itens:
        p = ali._normalizar(item, float(cfg.get("aliexpress_preco_minimo", ali.PRECO_MINIMO_PADRAO)))
        o = por_id.get(str(item.get("product_id")))
        if p and o:
            p.update({"_sub_id": tracking, "_origem_tg": o["origem"]})
            produtos.append(p)
    return produtos


def _completar_shopee(o: dict) -> str:
    """Foto do produto pela API oficial; sem preço "De" no post, usa o preço de agora na loja (é o que a
    pessoa pagaria sem o cupom). Falhou: fica como o post. Devolve o endereço da foto."""
    import shopee_fetch as shp
    if not (shp.APP_ID and shp.SECRET):
        return ""
    try:
        item = shp.detalhar(*o["chave"].rstrip("/").split("/")[-2:])
    except Exception as e:  # noqa: BLE001 — a foto é extra
        print(f"[Telegram] Shopee não respondeu o detalhe do produto: {e}")
        return ""
    if not item:
        return ""
    o["titulo"] = item.get("productName") or ""
    atual = shp._normalizar(dict(item, offerLink="-"))
    preco = atual["priceMin"] / 100_000
    cheio = preco / (1 - atual["priceDiscountRate"]) if 0 < atual["priceDiscountRate"] < 1 else preco
    # Longe demais do preço do post é outra variação do anúncio: não serve de comparação
    if not o["antigo"] and o["preco"] > 0 and o["preco"] * 0.98 <= preco <= o["preco"] * 2 and cheio > o["preco"]:
        o["antigo"] = round(cheio, 2)
    return item.get("imageUrl") or ""


def _completar_ml(o: dict) -> str:
    """Vitrine (meli.la) → produto em destaque. Preenche chave, nome e preço "De"; devolve a foto.
    A chave fica vazia quando não dá para saber qual é o produto."""
    if "/social/" not in o["chave"]:
        return ""
    vitrine, o["chave"] = o["chave"], ""
    try:
        # sem seguir redirecionamento: se o Mercado Livre pedir verificação, a oferta fica de fora
        r = requests.get(vitrine, headers=CABECALHO, timeout=20, allow_redirects=False)
        achado = produto_da_vitrine(r.text) if r.status_code == 200 else None
    except requests.RequestException as e:
        print(f"[Telegram] Vitrine do Mercado Livre não abriu: {type(e).__name__}")
        return ""
    if not achado:
        return ""
    o["titulo"] = achado["nome"]
    o["chave"], o["nome"] = achado["url"], o["nome"] or achado["nome"]
    cheio = achado["antigo"] or achado["preco"]
    if not o["antigo"] and 0 < o["preco"] < cheio <= o["preco"] * 3:
        o["antigo"] = cheio
    return achado["imagem"]


def _link_shopee(url_produto: str, canal: str) -> str:
    """Link de afiliado da Shopee com sub-ID (Open API generateShortLink). '' sem credenciais ou em erro."""
    app_id, segredo = os.getenv("SHOPEE_APP_ID", ""), os.getenv("SHOPEE_APP_SECRET", "")
    if not (app_id and segredo):
        return ""
    from utils import sign_request
    sub = re.sub(r"[^a-z0-9]", "", canal.lower())[:20] or "geral"
    # Valores direto na consulta (a API recusa variável com tipo diferente do que espera)
    corpo = json.dumps({"query": "mutation { generateShortLink(input: {originUrl: %s, subIds: %s}) "
                                 "{ shortLink } }" % (json.dumps(url_produto), json.dumps(["tg", sub]))})
    try:
        r = requests.post("https://open-api.affiliate.shopee.com.br/graphql", data=corpo, timeout=20,
                          headers=sign_request(app_id, segredo, "/graphql", corpo))
        return (((r.json().get("data") or {}).get("generateShortLink") or {}).get("shortLink")) or ""
    except Exception as e:  # noqa: BLE001
        print(f"[Telegram] Shopee não gerou o link: {e}")
        return ""


RAIZ = __import__("pathlib").Path(__file__).resolve().parent.parent


def fontes_comuns() -> dict:
    """channels/fontes_telegram.yml: canais públicos lidos por TODOS os nichos (a IA de nicho separa)."""
    import yaml
    caminho = RAIZ / "channels" / "fontes_telegram.yml"
    try:
        return yaml.safe_load(caminho.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def postados_em_outros(canal: str, agora: datetime, horas: int = 48) -> set:
    """itemIds postados nas últimas `horas` nos outros canais do Fafito (menos o Geral, que só reposta)."""
    limite = agora - timedelta(hours=horas)
    ids = set()
    for log in (RAIZ / "channels").glob("*/posts_log.json"):
        if log.parent.name in (canal, "geral"):
            continue
        try:
            for e in json.loads(log.read_text(encoding="utf-8")):
                quando = _data(e.get("postado_em") or "")
                if quando and quando >= limite:
                    ids.add(str(e.get("itemId")))
        except (OSError, ValueError):
            continue
    return ids


def buscar_produtos_telegram(canal: str, cfg: dict, agora: datetime | None = None) -> list:
    """Produtos dos canais públicos em fontes_telegram, no formato padrão do bot."""
    comum = fontes_comuns() if cfg.get("fontes_telegram_comuns", True) else {}
    fontes = list(dict.fromkeys(c for c in (canal_da_url(f) for f in
                                            (cfg.get("fontes_telegram") or []) + (comum.get("canais") or [])) if c))
    if not fontes:
        return []
    agora = agora or datetime.now(timezone.utc)
    limite = agora - timedelta(hours=float(cfg.get("telegram_horas") or comum.get("horas") or 3))
    ofertas, vistos, vitrines = [], set(), int(comum.get("max_vitrines_ml") or 10)
    orcamento = {"resolver": int(comum.get("max_links_curtos") or 30)}  # encurtadores desconhecidos por execução
    for fonte in fontes:
        try:
            posts = baixar_canal(fonte)
        except Exception as e:  # noqa: BLE001
            print(f"[Telegram] @{fonte}: não deu para ler a prévia pública ({e})")
            continue
        recentes = [p for p in posts if (_data(p["data"]) or agora) >= limite]
        achadas = [o for o in (oferta_do_post(p, fonte, orcamento) for p in recentes) if o]
        novas = [o for o in achadas if (o["loja"], o["chave"]) not in vistos]
        vistos.update((o["loja"], o["chave"]) for o in novas)
        ofertas += novas
        print(f"[Telegram] @{fonte}: {len(recentes)} post(s) recentes, {len(novas)} oferta(s) de loja aceita")

    produtos = _aliexpress_por_ids([o for o in ofertas if o["loja"] == "aliexpress"], cfg)
    tag = str(cfg.get("amazon_tag") or "").strip() or AMAZON_TAG
    for o in ofertas:
        if o["loja"] == "amazon":
            p = _produto_texto(o, "amazon", f"amz-{o['chave']}", f"https://www.amazon.com.br/dp/{o['chave']}?tag={tag}")
            if p:
                p["_sub_id"] = tag
        elif o["loja"] == "shopee":
            link = _link_shopee(o["chave"], canal)
            item = o["chave"].rstrip("/").split("/")[-1]
            foto = _completar_shopee(o) if link else ""
            p = _produto_texto(o, "shopee", f"shp-{item}", link) if link else None
            if p:
                # productLink limpo: é por ele que o repost confere o preço (conferir.py)
                p.update({"_sub_id": f"tg-{canal}", "imageUrl": foto, "productLink": o["chave"]})
        elif o["loja"] == "mercadolivre":
            if "/social/" in o["chave"]:
                if vitrines <= 0:
                    continue
                vitrines -= 1
            foto = _completar_ml(o)
            if not o["chave"]:
                continue
            from ml_fetch import link_afiliado_ml
            codigo = re.search(r"MLBU?-?\d+", o["chave"]).group(0).replace("-", "")
            p = _produto_texto(o, "mercadolivre", f"ml-{codigo}", link_afiliado_ml(o["chave"]))
            if p:
                p["imagem"] = foto
        else:
            continue
        if p:
            produtos.append(p)
    shopee_fora = sum(o["loja"] == "shopee" for o in ofertas) - sum(p["fonte"] == "shopee" for p in produtos)
    if shopee_fora and not os.getenv("SHOPEE_APP_ID"):
        print(f"[Telegram] {shopee_fora} oferta(s) da Shopee de fora: falta a Open API (SHOPEE_APP_ID/SECRET)")
    # A lista comum vale para todos os nichos: a mesma oferta não sai em dois canais
    outros = postados_em_outros(canal, agora)
    repetidos = [p for p in produtos if p["itemId"] in outros]
    if repetidos:
        print(f"[Telegram] {len(repetidos)} oferta(s) já postada(s) em outro canal do Fafito nas últimas 48 h")
    produtos = [p for p in produtos if p["itemId"] not in outros]
    produtos = list({p["itemId"]: p for p in reversed(produtos)}.values())[::-1]  # dois links do mesmo produto
    for p in produtos:
        p["_termo"] = f"telegram:{p['_origem_tg'].split('/')[0]}"  # variedade: max_por_termo vale por canal de origem
    print(f"[Telegram] {len(produtos)} produto(s) prontos com o seu link")
    return produtos
