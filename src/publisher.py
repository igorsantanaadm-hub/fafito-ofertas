import os
import requests

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"


# Hashtags de cada canal (o canal de origem fica salvo no produto, em "_canal")
HASHTAGS = {
    "tech":   ["tech", "tecnologia", "oferta"],
    "pet":    ["pet", "petshop", "oferta"],
    "beleza": ["beleza", "cuidados", "oferta"],
    "casa":   ["casa", "decoracao", "oferta"],
    "moda":   ["moda", "estilo", "oferta"],
}


def _esc(text: str) -> str:
    """Escapa caracteres especiais do MarkdownV2 do Telegram."""
    for ch in r"\_*[]()~`>#+-=|{}.!":
        text = text.replace(ch, f"\\{ch}")
    return text


def formatar_mensagem(p: dict) -> str:
    """Formata a mensagem de oferta para o Telegram com Markdown."""
    nome = _esc(p["productName"][:60])
    preco = p["priceMin"] / 100_000
    desconto = int(p.get("priceDiscountRate", 0) * 100)
    preco_original = preco / (1 - p["priceDiscountRate"]) if p.get("priceDiscountRate") else preco
    frete = "Frete grátis ✅" if p.get("freeShipping") else "Ver frete"
    rating = p.get("ratingStar")
    link = p.get("offerLink") or p.get("productLink", "")

    preco_str = _esc(f"R$ {preco:.2f}")
    original_str = _esc(f"R$ {preco_original:.2f}")
    # Só mostra a nota quando a fonte informa (a Lomadee não informa)
    info = frete if rating is None else f"{frete} \\| ⭐ {_esc(str(rating))}/5"

    tags = HASHTAGS.get(p.get("_canal"), ["oferta"])
    hashtags = " ".join(f"\\#{t}" for t in tags)

    return (
        f"🔥 *{nome}*\n\n"
        f"De: ~{original_str}~\n"
        f"Por: *{preco_str}* \\({desconto}% OFF\\)\n\n"
        f"{info}\n\n"
        f"[COMPRAR AGORA]({link})\n\n"
        f"{hashtags}"
    )


def postar(channel_id: str, texto: str) -> dict:
    """Posta uma mensagem no canal Telegram via Bot API."""
    resp = requests.post(
        f"{TG_API}/sendMessage",
        json={
            "chat_id": channel_id,
            "text": texto,
            "parse_mode": "MarkdownV2",
            "disable_web_page_preview": False,
        },
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()
