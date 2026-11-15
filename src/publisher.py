import os
import requests

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"


def formatar_mensagem(p: dict) -> str:
    """Formata a mensagem de oferta para o Telegram com Markdown."""
    nome = p["productName"][:60]
    preco = p["priceMin"] / 100_000
    desconto = int(p.get("priceDiscountRate", 0) * 100)
    preco_original = preco / (1 - p["priceDiscountRate"]) if p.get("priceDiscountRate") else preco
    frete = "Frete grátis ✅" if p.get("freeShipping") else "Ver frete"
    rating = p.get("ratingStar", 0)
    link = p.get("offerLink", p.get("productLink", ""))

    return (
        f"🔥 *{nome}*\n\n"
        f"De: ~R$ {preco_original:.2f}~\n"
        f"Por: *R$ {preco:.2f}* ({desconto}% OFF)\n\n"
        f"{frete} | ⭐ {rating}/5\n\n"
        f"[COMPRAR AGORA]({link})\n\n"
        f"#tech #gadgets #oferta"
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
