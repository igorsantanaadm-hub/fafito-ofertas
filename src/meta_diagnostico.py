"""
meta_diagnostico.py — Só lê: confere a bio e o link dos perfis do Fafito e o que o "Comenta QUERO"
precisa para responder no direct. Não publica, não responde e não muda nada.

  python src/meta_diagnostico.py        (workflow "Diagnóstico: perfis e QUERO")

O repositório é público e o log também: nunca mostra nome, id ou texto de quem comentou, nem chave.
TikTok e X não têm leitura da bio por API com as chaves que o robô tem: esses, só olhando no perfil.
"""

import os
import re
from urllib.parse import parse_qs, urlsplit

import requests

import meta_redes
import vip

QUERO = re.compile(r"\bquero+\b", re.I)
# O que a resposta no direct usa. pages_messaging é só para o QUERO do Facebook.
PERMISSOES = ["instagram_basic", "instagram_manage_comments", "instagram_manage_messages",
              "pages_show_list", "pages_read_engagement", "pages_manage_metadata"]


def conferir_link(texto: str, base: str, origem: str) -> tuple[bool, str]:
    """O endereço da bio aponta para a página do Fafito, com a origem certa? (regra pura, testável)"""
    texto = (texto or "").strip()
    if not texto:
        return False, "sem link"
    u = urlsplit(texto if "://" in texto else "https://" + texto)
    if u.netloc.lower() != urlsplit(base).netloc.lower():
        return False, "o link não é o da página do Fafito"
    if u.path.rstrip("/") not in ("", "/bio"):
        return False, "o link é do Fafito, mas não abre a página da bio"
    o = (parse_qs(u.query).get("o") or [""])[0].lower()
    if o != origem:
        return False, f"abre a página certa, mas sem ?o={origem} (a visita não conta como {origem})"
    return True, "certo"


def links_do_texto(texto: str) -> list:
    return re.findall(r"(?:https?://|www\.)[^\s<>\"']+|[\w.-]+\.workers\.dev[^\s<>\"']*", texto or "")


def passo(nome: str, fazer) -> None:
    print(f"\n=== {nome}")
    try:
        fazer()
    except Exception as e:  # noqa: BLE001 — um perfil com erro não impede os outros
        texto = meta_redes._limpar(e)
        for chave in ("META_APP_SECRET", "YOUTUBE_API_KEY", "BUFFER_API_KEY", "BUSCA_BOT_TOKEN", "TELEGRAM_BOT_TOKEN"):
            if os.getenv(chave):
                texto = texto.replace(os.environ[chave], "***")
        print(f"❌ não deu para ler: {texto[:300]}")


def _mostrar_link(rede: str, link: str, base: str) -> None:
    ok, motivo = conferir_link(link, base, rede)
    print(f"{'✅' if ok else '❌'} link: {link or '(vazio)'} → {motivo}")
    if not ok:
        print(f"   deveria ser: {base}/bio?o={rede}")


def instagram(c: dict, base: str) -> None:
    p = meta_redes.api(f"/{c['ig']}", {"fields": "username,name,biography,website,media_count,followers_count"},
                       "GET", c["token"])
    print(f"@{p.get('username')} · {p.get('name')} · {p.get('media_count')} posts · {p.get('followers_count')} seguidores")
    print(f"bio: {p.get('biography') or '(vazia)'}")
    _mostrar_link("instagram", p.get("website", ""), base)


def facebook(c: dict, base: str) -> None:
    p = meta_redes.api(f"/{c['pagina']}", {"fields": "name,username,about,description,website,link"}, "GET", c["token"])
    print(f"{p.get('name')} · {p.get('link')}")
    print(f"sobre: {p.get('about') or p.get('description') or '(vazio)'}")
    _mostrar_link("facebook", p.get("website", ""), base)


def youtube(base: str) -> None:
    from metricas import canais_buffer, params_canal_youtube
    canais = canais_buffer() if os.getenv("BUFFER_API_KEY") else []
    print("ligados no Buffer:", ", ".join(f"{c['service']} ({c.get('name')})" for c in canais) or "nenhum")
    ids = [c["serviceId"] for c in canais if c.get("service") == "youtube" and c.get("serviceId")]
    alvo = {"id": ids[0]} if ids else params_canal_youtube(os.getenv("YOUTUBE_CANAL", ""))
    if not (alvo and os.getenv("YOUTUBE_API_KEY")):
        print("⚠️ sem YOUTUBE_API_KEY ou YOUTUBE_CANAL")
        return
    r = requests.get("https://www.googleapis.com/youtube/v3/channels", timeout=30,
                     params={"part": "snippet", "key": os.environ["YOUTUBE_API_KEY"], **alvo})
    r.raise_for_status()
    itens = r.json().get("items") or []
    if not itens:
        print("❌ canal não encontrado")
        return
    s = itens[0]["snippet"]
    print(f"{s.get('title')} · {s.get('customUrl')}\ndescrição: {s.get('description') or '(vazia)'}")
    achados = links_do_texto(s.get("description", ""))
    if achados:
        _mostrar_link("youtube", next((x for x in achados if "/bio" in x), achados[0]), base)
    else:
        print("⚠️ sem link na descrição (os links do topo do canal a API não mostra: confira no perfil)")


def telegram() -> None:
    r = requests.get(f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/getChat",
                     params={"chat_id": "-1004316191192"}, timeout=20).json()
    chat = r.get("result") or {}
    print(f"{chat.get('title')} · @{chat.get('username')}\ndescrição: {chat.get('description') or '(vazia)'}")


def pagina_bio(base: str) -> None:
    r = requests.get(f"{base}/bio?o=instagram", timeout=30)
    ofertas = r.text.count('class="card"')
    print(f"{'✅' if r.ok else '❌'} {base}/bio respondeu {r.status_code} · {ofertas} oferta(s) na página")
    r = requests.get(f"{base}/canal?o=instagram", timeout=30, allow_redirects=False)
    print(f"botão do canal: {r.status_code} → {r.headers.get('Location')}")


def app(c: dict) -> None:
    segredo = os.getenv("META_APP_SECRET", "")
    a = meta_redes.api("/app", {"fields": "id,name"}, "GET", c["token"])
    if not segredo:
        print("❌ sem META_APP_SECRET")
        return
    do_app = f"{a['id']}|{segredo}"
    d = meta_redes.api("/debug_token", {"input_token": c["token"]}, "GET", do_app).get("data") or {}
    tem = set(d.get("scopes") or [])
    print(f"app: {a.get('name')} · token válido: {d.get('is_valid')} · vence: {d.get('expires_at') or 'nunca'}")
    for p in PERMISSOES:
        print(f"{'✅' if p in tem else '❌'} {p}")
    print(f"{'✅' if 'pages_messaging' in tem else '⚠️'} pages_messaging (só para o QUERO no Facebook)")
    for s in meta_redes.api(f"/{a['id']}/subscriptions", {}, "GET", do_app).get("data") or []:
        print(f"webhook {s.get('object')}: ativo={s.get('active')} · campos="
              f"{[x.get('name') for x in s.get('fields') or []]} · {urlsplit(s.get('callback_url') or '').path}")
    assin = meta_redes.api(f"/{c['pagina']}/subscribed_apps", {}, "GET", c["token"]).get("data") or []
    print("assinaturas da Página:", [(x.get("name"), x.get("subscribed_fields")) for x in assin])


def comentarios(c: dict) -> None:
    """Quantos comentários e quantos "quero" nos últimos posts, sem mostrar quem."""
    midias = meta_redes.api(f"/{c['ig']}/media", {"fields": "id,timestamp,caption,comments_count", "limit": 50},
                            "GET", c["token"]).get("data") or []
    com = [m for m in midias if m.get("comments_count")]
    print(f"{len(midias)} post(s) lidos · {len(com)} com comentário")
    escondidos = 0
    for m in com[:10]:
        post = re.search(r"POST (\d+)", m.get("caption") or "")
        lista = meta_redes.api(f"/{m['id']}/comments", {"fields": "text,timestamp", "limit": 50},
                               "GET", c["token"]).get("data") or []
        escondidos += max(0, m["comments_count"] - len(lista))
        querem = [x["timestamp"] for x in lista if QUERO.search(x.get("text") or "")]
        print(f"  {m.get('timestamp')} · POST {post.group(1) if post else '?'} · {m['comments_count']} contado(s), {len(lista)} visível(is) · "
              f"{len(querem)} com QUERO {querem}")
    if escondidos:
        print(f"⚠️ {escondidos} comentário(s) que a Meta conta mas não deixa ler: confira se o app está Publicado "
              "(modo ao vivo). Também acontece com comentário apagado, oculto ou resposta a outro comentário.")


def main():
    c = meta_redes.contas()
    base = (vip.worker() or ("", ""))[0]
    print(f"Página da bio: {base or '❌ endereço do Worker não encontrado'}")
    passo("Instagram", lambda: instagram(c, base))
    passo("Facebook", lambda: facebook(c, base))
    passo("YouTube", lambda: youtube(base))
    passo("Telegram (canal principal)", telegram)
    if base:
        passo("Página da bio", lambda: pagina_bio(base))
    passo("QUERO: permissões e webhook", lambda: app(c))
    passo("QUERO: comentários recebidos", lambda: comentarios(c))


if __name__ == "__main__":
    main()
