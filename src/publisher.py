import io
import json
import os
import time
import requests

from curator import envio_nacional
from nomes import cortar, nome_exibicao

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"


# Hashtags de cada canal (o canal de origem fica salvo no produto, em "_canal")
HASHTAGS = {
    "tech":   ["tech", "tecnologia", "oferta"],
    "pet":    ["pet", "petshop", "oferta"],
    "beleza": ["beleza", "cuidados", "oferta"],
    "casa":   ["casa", "cozinha", "oferta"],
    "moda":   ["moda", "acessorios", "oferta"],
    "bebidas": ["bebidas", "vinho", "oferta"],
    "fitness": ["fitness", "academia", "oferta"],
    "livros": ["livros", "leitura", "oferta"],
    "baby": ["bebe", "maternidade", "oferta"],
    "automotivo": ["automotivo", "carro", "oferta"],
    "oculos": ["oculos", "estilo", "oferta"],
    "relogios": ["relogios", "estilo", "oferta"],
    "jardim": ["jardim", "jardinagem", "oferta"],
}

# Rodapé obrigatório por canal (ex.: bebida alcoólica — CONAR exige aviso)
RODAPES = {
    "bebidas": "🔞 Venda proibida para menores de 18 anos. Beba com moderação.",
}


def _rodape(canal: str) -> str:
    texto = RODAPES.get(canal)
    return f"\n\n_{_esc(texto)}_" if texto else ""


def convite_nicho(link_publico: str, nome_canal: str = "") -> str:
    """Rodapé do repost no canal geral: chama para o canal de nicho de origem.
    Aceita '@canal', 'https://t.me/canal' ou o convite de canal privado
    'https://t.me/+XXXX' (vira link clicável com o nome do canal). Vazio → sem convite."""
    link = (link_publico or "").strip().rstrip("/")
    if not link:
        return ""
    fim = link.rsplit("/", 1)[-1]
    if fim.startswith("+"):  # canal privado: não tem @, só o link de convite
        url = "https://t.me/" + fim
        texto = _esc(nome_canal or "nosso canal")
        return f"\n\n{_esc('Mais ofertas assim no 👉 ')}[{texto}]({url})"
    return f"\n\n{_esc('Mais ofertas assim no 👉 @' + fim.lstrip('@'))}"


def _esc(text: str) -> str:
    """Escapa caracteres especiais do MarkdownV2 do Telegram."""
    for ch in r"\_*[]()~`>#+-=|{}.!":
        text = text.replace(ch, f"\\{ch}")
    return text


def link_oferta(p: dict) -> str:
    return p.get("offerLink") or p.get("productLink", "")


def imagem_oferta(p: dict) -> str:
    """URL da foto do produto (Lomadee/AliExpress/ML: "imagem"; Shopee: "imageUrl")."""
    url = (p.get("imagem") or p.get("imageUrl") or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    return url if url.startswith(("http://", "https://")) and "example.com" not in url else ""


def formatar_mensagem(p: dict, botao: bool = False) -> str:
    """Formata a mensagem de oferta para o Telegram com Markdown.
    botao=True: sem o link no texto (ele vai no botão "PEGAR OFERTA" abaixo do post)."""
    # Nome reescrito pelo redator (títulos do AliExpress vêm traduzidos por máquina)
    nome = _esc(nome_exibicao(p.get("_nome") or p["productName"]))
    preco = p["priceMin"] / 100_000
    # Desconto só vale entre 0 e 100%: a loja às vezes manda 100% (ou mais) por engano,
    # e aí a conta do preço "De" dividiria por zero. Nesse caso o post mostra só o preço.
    taxa = p.get("priceDiscountRate") or 0
    if not 0 < taxa < 1:
        taxa = 0
    desconto = int(taxa * 100)
    preco_original = preco / (1 - taxa)
    frete = "Frete grátis ✅" if p.get("freeShipping") else "Ver frete"
    rating = p.get("ratingStar")
    link = link_oferta(p)

    # padrão brasileiro: R$ 1.197,14 (nunca 1197.14)
    from identidade import reais
    preco_str = _esc(reais(preco))
    original_str = _esc(reais(preco_original))
    # De onde sai (nacional chega rápido e sem taxa de importação) e a nota,
    # só quando a fonte informa (a Lomadee não informa)
    envio = {True: "🇧🇷 Envio nacional", False: "📦✈️ Envio internacional"}.get(envio_nacional(p))
    partes = [envio, frete] + ([f"⭐ {_esc(str(rating))}/5"] if rating is not None else [])
    info = " \\| ".join(x for x in partes if x)

    tags = HASHTAGS.get(p.get("_canal"), ["oferta"])
    hashtags = " ".join(f"\\#{t}" for t in tags)
    # Oferta postada à mão (postar_manual.py): preço digitado, com a hora em que foi conferido
    if p.get("_preco_em"):
        hashtags += f"\n\n_{_esc('Preço de ' + p['_preco_em'] + ', sujeito a alteração.')}_"

    # Sem desconto (oferta manual sem preço antigo): mostra só o preço
    precos = (f"De: ~{original_str}~\nPor: *{preco_str}* \\({desconto}% OFF\\)"
              if desconto > 0 else f"Por: *{preco_str}*")
    # Visto pelo próprio robô, não pelo desconto que a loja anuncia (historico.py)
    if p.get("_menor_preco_dias"):
        precos += f"\n📉 *Menor preço que vimos em {p['_menor_preco_dias']} dias*"
    # Cupom que o preço exige (ofertas tiradas de canais do Telegram, telegram_fontes.py)
    if p.get("_cupom"):
        precos += f"\n🏷️ Cupom: `{_esc(p['_cupom'])}`"
    # Condição do preço avisada no post de origem (Programe e Poupe, cupom no anúncio, app...)
    for cond in p.get("_condicoes") or []:
        precos += f"\n⚠️ _{_esc(cond)}_"

    # Chamada e sinopse escritas pelo redator (redator.py), quando houver
    chamada = f"*{_esc(p['_chamada'])}*\n\n" if p.get("_chamada") else ""
    sinopse = f"📖 {_esc(p['_sinopse'])}\n\n" if p.get("_sinopse") else ""

    return (
        f"{chamada}"
        f"🔥 *{nome}*\n\n"
        f"{sinopse}"
        f"{precos}\n\n"
        f"{info}\n\n"
        + ("" if botao else f"[COMPRAR AGORA]({link})\n\n")
        + f"{hashtags}"
        f"{_rodape(p.get('_canal'))}"
    )


def _validade(fim: str) -> str:
    """'2026-11-30T23:59:59Z' → '30/11'."""
    if not fim or len(fim) < 10:
        return ""
    ano, mes, dia = fim[:10].split("-")
    return f"{dia}/{mes}"


def formatar_campanha(c: dict, link: str, canal: str) -> str:
    """Post de cupom (código) ou oferta (promoção da loja) da Lomadee."""
    eh_cupom = c.get("type") == "GenericCoupon"
    titulo = _esc(cortar(c.get("name") or "Oferta especial", 80))
    descricao = _esc(cortar(c.get("description") or "", 200))
    validade = _validade((c.get("period") or {}).get("endAt") or "")
    tags = " ".join(f"\\#{t}" for t in HASHTAGS.get(canal, ["oferta"]))

    loja = _esc(c.get("_loja") or "")
    rotulo = "🎟️ CUPOM" if eh_cupom else "🏷️ OFERTA"
    linhas = [f"{rotulo}{' ' + loja if loja else ''}: *{titulo}*"]
    if descricao:
        linhas.append(descricao)
    if eh_cupom:
        codigo = str(c.get("code", "")).replace("\\", "").replace("`", "")
        linhas.append(f"Código: `{codigo}`")
    if validade:
        linhas.append(_esc(f"Válido até {validade}"))
    botao = "USAR CUPOM" if eh_cupom else "VER OFERTA"
    return "\n\n".join(linhas) + f"\n\n[{botao}]({link})\n\n{tags}{_rodape(canal)}"


def formatar_lembrete(e: dict, canal: str, hora: str) -> str:
    """Aviso de último dia de um cupom já postado (radar de cupons). e = registro do log."""
    loja = _esc(e.get("loja") or "")
    titulo = _esc(cortar(e.get("nome") or "", 80))
    codigo = str(e.get("codigo", "")).replace("\\", "").replace("`", "")
    tags = " ".join(f"\\#{t}" for t in HASHTAGS.get(canal, ["oferta"]))
    linhas = [f"⏰ *ÚLTIMO DIA* do cupom{' ' + loja if loja else ''}",
              f"*{titulo}*",
              f"Código: `{codigo}`",
              _esc(f"Vale só até hoje às {hora}.")]
    return "\n\n".join(linhas) + f"\n\n[USAR CUPOM]({e.get('link', '')})\n\n{tags}{_rodape(canal)}"


class ErroDoCanal(RuntimeError):
    """O Telegram recusou por causa do canal (bot fora dele, sem permissão, ID errado):
    nenhum outro post desta execução vai passar, então não adianta continuar."""


_ERROS_DO_CANAL = ("chat not found", "not a member", "not enough rights", "kicked",
                   "chat_write_forbidden", "have no rights", "need administrator")


def _motivo(resp) -> str:
    """Texto que o Telegram devolve explicando o erro (ex.: "chat not found")."""
    try:
        return str(resp.json().get("description", ""))[:300]
    except ValueError:
        return (resp.text or "")[:300]


BOTAO_OFERTA = "🛒 PEGAR OFERTA"
LIMITE_LEGENDA = 1024  # o Telegram não aceita legenda de foto maior que isso


def postar(channel_id: str, texto: str, botao_url: str = "", previa_url: str = "") -> dict:
    """
    Posta uma mensagem de texto no canal Telegram via Bot API.
    botao_url: põe o botão "🛒 PEGAR OFERTA" abaixo da mensagem.
    """
    payload = {
        "chat_id": channel_id,
        "text": texto,
        "parse_mode": "MarkdownV2",
        "disable_web_page_preview": False,
    }
    if botao_url:
        payload["reply_markup"] = _teclado(botao_url)
    if previa_url:
        # prévia grande do link (o próprio Telegram busca a página da loja e mostra a foto)
        payload["link_preview_options"] = {"url": previa_url, "prefer_large_media": True}
        payload.pop("disable_web_page_preview")  # o campo antigo junto do novo é recusado
    return _enviar("sendMessage", channel_id, payload)


def postar_oferta(channel_id: str, p: dict, extra: str = "") -> dict:
    """
    Posta a oferta com a foto do produto, o texto como legenda e o botão
    "🛒 PEGAR OFERTA". Sem foto, legenda longa demais ou foto recusada pelo
    Telegram (link quebrado, formato inválido): posta só o texto, com o botão.
    extra: texto já escapado acrescentado ao final (ex.: convite do canal geral).
    """
    link = link_oferta(p)
    texto = formatar_mensagem(p, botao=bool(link)) + extra
    foto = imagem_oferta(p)
    if foto and len(texto) <= LIMITE_LEGENDA:
        payload = {"chat_id": channel_id, "photo": foto, "caption": texto,
                   "parse_mode": "MarkdownV2"}
        if link:
            payload["reply_markup"] = _teclado(link)
        try:
            return _enviar("sendPhoto", channel_id, payload)
        except ErroDoCanal:
            raise
        except RuntimeError as e:
            print(f"[Telegram] Foto recusada pelo link ({e}) — enviando como arquivo JPG")
        # O link às vezes entrega WebP com nome .png (AliExpress) e o Telegram recusa:
        # baixa, converte para JPG e manda o arquivo
        jpg = _foto_jpg(foto)
        if jpg:
            dados = {k: v for k, v in payload.items() if k != "photo"}
            if link:
                dados["reply_markup"] = json.dumps(_teclado(link))
            try:
                return _enviar("sendPhoto", channel_id, dados, arquivos={"photo": ("oferta.jpg", jpg, "image/jpeg")})
            except ErroDoCanal:
                raise
            except RuntimeError as e:
                print(f"[Telegram] Foto em arquivo também recusada, postando só o texto: {e}")
    # Sem foto (Amazon sem API, Shopee do Telegram): a prévia do link mostra a foto da loja
    previa = link if p.get("fonte") in ("amazon", "shopee") else ""
    return postar(channel_id, texto, botao_url=link, previa_url=previa)


def _foto_jpg(url: str) -> bytes | None:
    """Baixa a foto e devolve em JPG (até 1280 px); None se não der."""
    try:
        from PIL import Image
        resp = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0 (FafitoOfertas)"})
        resp.raise_for_status()
        img = Image.open(io.BytesIO(resp.content))
        if img.mode in ("RGBA", "LA", "P"):
            fundo = Image.new("RGB", img.size, "white")
            img = img.convert("RGBA")
            fundo.paste(img, mask=img.getchannel("A"))
            img = fundo
        img = img.convert("RGB")
        img.thumbnail((1280, 1280))
        saida = io.BytesIO()
        img.save(saida, "JPEG", quality=88)
        return saida.getvalue()
    except Exception as e:
        print(f"[Telegram] Não consegui converter a foto ({e})")
        return None


def postar_com_arte(channel_id: str, texto: str, png: bytes | None) -> dict:
    """
    Posta o cupom com a imagem gerada (cupom_arte.py) e o texto como legenda.
    Sem imagem, legenda longa demais ou imagem recusada: posta só o texto.
    """
    if png and len(texto) <= LIMITE_LEGENDA:
        dados = {"chat_id": channel_id, "caption": texto, "parse_mode": "MarkdownV2"}
        try:
            return _enviar("sendPhoto", channel_id, dados,
                           arquivos={"photo": ("cupom.png", png, "image/png")})
        except ErroDoCanal:
            raise
        except RuntimeError as e:
            print(f"[Telegram] Arte do cupom recusada, postando só o texto: {e}")
    return postar(channel_id, texto)


def _teclado(url: str) -> dict:
    return {"inline_keyboard": [[{"text": BOTAO_OFERTA, "url": url}]]}


def _enviar(metodo: str, channel_id: str, payload: dict, arquivos: dict | None = None) -> dict:
    """
    Chama a Bot API. Se o Telegram pedir para esperar (429) ou derrubar a conexão,
    espera e tenta de novo, até 3 tentativas ao todo.
    Em erro, levanta RuntimeError (ou ErroDoCanal) com o motivo que o Telegram deu.
    arquivos: envio de arquivo (multipart); aí o payload vai como campos do formulário.
    """
    tentativas = 3  # a primeira e mais duas
    for tentativa in range(tentativas):
        ultima = tentativa == tentativas - 1
        try:
            if arquivos:
                resp = requests.post(f"{TG_API}/{metodo}", data=payload, files=arquivos, timeout=60)
            else:
                resp = requests.post(f"{TG_API}/{metodo}", json=payload, timeout=30)
        except requests.ConnectionError as e:
            # Conexão derrubada pelo Telegram ("Connection reset by peer"): costuma
            # ser passageiro; espera um pouco e tenta de novo (3 s, depois 10 s)
            if not ultima:
                espera = 3 if tentativa == 0 else 10
                print(f"[Telegram] Conexão caiu ({e}) — tentativa {tentativa + 2} de {tentativas} em {espera} s")
                time.sleep(espera)
                continue
            raise
        if resp.status_code == 429 and not ultima:
            try:
                espera = int(resp.json().get("parameters", {}).get("retry_after", 5))
            except (ValueError, AttributeError):
                espera = 5
            time.sleep(min(max(espera, 1), 30))
            continue
        break
    if resp.status_code >= 400:
        motivo = _motivo(resp)
        erro = ErroDoCanal if (resp.status_code == 403
                               or any(t in motivo.lower() for t in _ERROS_DO_CANAL)) else RuntimeError
        raise erro(f"Telegram recusou o post no chat {channel_id} ({resp.status_code}): {motivo}"
                   + (" — confira se o bot é administrador do canal e se o ID está certo"
                      if erro is ErroDoCanal else ""))
    return resp.json()
