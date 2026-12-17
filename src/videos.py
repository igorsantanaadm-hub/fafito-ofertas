"""
videos.py — Escolhe as melhores ofertas postadas recentemente nos canais, gera o
vídeo vertical de cada uma (video_oferta.py) e manda no chat de alertas, com a
legenda pronta para TikTok / YouTube Shorts / Reels.

Enquanto a publicação automática (Buffer para o TikTok, API do YouTube) não
estiver ligada, é daqui que você baixa o vídeo e posta.

    python src/videos.py            # 2 vídeos
    python src/videos.py 3          # 3 vídeos

Secrets: TELEGRAM_BOT_TOKEN e TELEGRAM_ALERT_CHAT_ID (como ALERT_CHAT_ID).
"""

import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import re

import requests

import buffer_redes
import meta_redes
import vip
from rastreio import link_com_origem
from publisher import HASHTAGS, _enviar, link_oferta
from identidade import preco_referencia
from video_oferta import gerar_video, sem_emoji, _reais

RAIZ = Path(__file__).parent.parent
LOG = RAIZ / "channels" / "videos_log.json"
CANAIS = ["tech", "casa", "beleza", "moda", "pet", "fitness", "baby", "livros"]
JANELA_HORAS = 36


def _data(texto: str):
    try:
        d = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def candidatos(feitos: set) -> list:
    """Ofertas das últimas JANELA_HORAS horas, ainda sem vídeo, da melhor nota para a pior."""
    limite = datetime.now(timezone.utc) - timedelta(hours=JANELA_HORAS)
    saida = []
    for canal in CANAIS:
        caminho = RAIZ / "channels" / canal / "posts_log.json"
        if not caminho.exists():
            continue
        for e in json.loads(caminho.read_text(encoding="utf-8")):
            p = e.get("produto_data")
            quando = _data(e.get("postado_em") or "")
            if not p or not quando or quando < limite or str(e.get("itemId")) in feitos:
                continue
            if not p.get("priceMin") or not (p.get("imagem") or p.get("imageUrl")):
                continue
            saida.append((e.get("score", 0), quando, canal, dict(p, _canal=canal)))
    saida.sort(key=lambda x: (-x[0], -x[1].timestamp()))
    return saida


def escolher(lista: list, n: int) -> list:
    """Os n melhores, no máximo 1 por canal (variedade)."""
    escolhidos, canais = [], set()
    for score, _, canal, p in lista:
        if canal in canais:
            continue
        escolhidos.append((canal, p))
        canais.add(canal)
        if len(escolhidos) == n:
            break
    return escolhidos


def _nome_legenda(p: dict) -> str:
    """Nome limpo para legenda: o do redator (_nome) ou o título cortado na especificação."""
    import narracao
    return narracao._nome_curto(sem_emoji(p.get("_nome") or p.get("productName") or ""), 8)


def _linha_preco(p: dict) -> str:
    """'Na loja: R$ 345,27 → Aqui: R$ 189,90' (sem 'Na loja' se o desconto passar de 60%)."""
    preco = p["priceMin"] / 100_000
    ref = preco_referencia(p)
    return f"Na loja: {_reais(ref)} → Aqui: {_reais(preco)}" if ref else f"Aqui: {_reais(preco)}"


def legenda(p: dict, canal: str, rot: dict | None = None) -> str:
    """Legenda do TikTok / Shorts / Reels / Facebook (sem link: lá o link fica na bio).
    Abre com a chamada do redator (ou o gancho do roteiro), nunca com o título cru do produto."""
    abertura = (p.get("_chamada") or "").strip() or (rot or {}).get("gancho") or "ACHADO DO DIA"
    linhas = [abertura, "", _nome_legenda(p)]
    if rot and rot.get("beneficios"):
        linhas.append("✅ " + " · ".join(rot["beneficios"]))
    linhas.append("💰 " + _linha_preco(p))
    if p.get("_preco_em"):
        linhas.append(f"Preço de {p['_preco_em']}, sujeito a alteração.")
    tags = ["achadinhos", "ofertas", "promocao", "fafitoofertas"] + [
        t for t in HASHTAGS.get(canal, []) if t != "oferta"]
    linhas += ["", "📌 Salva pra não perder · link na bio", "", " ".join("#" + t for t in tags)]
    return "\n".join(linhas)


def textos_redes(p: dict, canal: str, link: str = "", rot: dict | None = None) -> dict:
    """legenda (TikTok/YouTube/Instagram/Facebook), curto com o link da oferta (X: link clicável) e título."""
    nome = _nome_legenda(p)
    chamada = (p.get("_chamada") or (rot or {}).get("gancho") or "").strip()
    # X: encurta o nome se precisar, nunca o link (buffer_redes.texto_x)
    curto = buffer_redes.texto_x(f"{chamada}\n\n" if chamada else "", nome[:90],
                                 f"\n{_linha_preco(p)}\n\n👉 {link or link_oferta(p)}\n\n#ofertas #fafitoofertas")
    titulo = f"{sem_emoji(chamada).capitalize() + ' ' if chamada else ''}{nome} por {_reais(p['priceMin'] / 100_000)}"
    return {"legenda": legenda(p, canal, rot), "curto": curto.strip(), "titulo": titulo[:100].strip()}


def encurtar(url: str) -> str:
    """Link curto do Worker (/ir/...) para o X, que corta o texto em 280; o original se falhar."""
    w = vip.worker() if url else None
    if not w:
        return url
    try:
        resp = requests.post(f"{w[0]}/curto", json={"url": url}, timeout=30, headers={"X-Fafito-Secret": w[1]})
        return (resp.json().get("url") or url) if resp.status_code < 400 else url
    except Exception:
        return url


def subir_video(arquivo: Path) -> str:
    """Guarda o MP4 no Worker (7 dias) e devolve o link público; "" se não der."""
    w = vip.worker()
    if not w:
        print("[Vídeos] Sem BUSCA_BOT_TOKEN/webhook: não dá para gerar o link público do vídeo")
        return ""
    nome = re.sub(r"[^a-z0-9._-]", "-", arquivo.name.lower())
    resp = requests.put(f"{w[0]}/midia/{nome}", data=arquivo.read_bytes(), timeout=120,
                        headers={"X-Fafito-Secret": w[1], "Content-Type": "video/mp4"})
    if resp.status_code >= 400:
        print(f"[Vídeos] Worker recusou o vídeo ({resp.status_code}): {resp.text[:200]}")
        return ""
    return resp.json().get("url", "")


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    chat = os.getenv("ALERT_CHAT_ID", "").strip()
    log = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []
    feitos = {str(x.get("itemId")) for x in log}
    escolhidos = escolher(candidatos(feitos), n)
    if not escolhidos:
        print("[Vídeos] Nenhuma oferta nova para virar vídeo")
        return
    pasta = Path(os.getenv("VIDEOS_DIR") or tempfile.mkdtemp())
    pasta.mkdir(parents=True, exist_ok=True)
    for canal, p in escolhidos:
        arquivo = pasta / f"{canal}-{str(p['itemId']).replace('/', '_')}.mp4"
        import narracao
        rot = narracao.roteiro_video(p, canal)
        if not gerar_video(p, str(arquivo), canal, rot=rot):
            print(f"[Vídeos] ffmpeg falhou: {p.get('productName', '')[:50]}")
            continue
        texto = legenda(p, canal, rot)
        print(f"[Vídeos] {arquivo.name} ({arquivo.stat().st_size // 1024} KB)\n{texto}\n")
        # link com o sub-ID dos vídeos (video-<canal>), quando a loja aceita: métrica por origem
        ids_meta = publicar_e_avisar(
            arquivo, lambda: textos_redes(p, canal, encurtar(link_com_origem(p, "video", canal)), rot),
            f"{texto}\n\n— oferta: {link_oferta(p)}", chat)
        entrada = {"itemId": str(p["itemId"]), "canal": canal, "nome": _nome_legenda(p)[:60],
                   "gancho": rot["gancho"], "roteiro": rot["fonte"],
                   "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        if ids_meta:
            entrada["meta"] = ids_meta  # ids no Instagram/Facebook: a coleta de métricas lê daqui
        log.append(entrada)
    LOG.write_text(json.dumps(log[-300:], ensure_ascii=False, indent=2), encoding="utf-8")


def publicar_e_avisar(arquivo: Path, textos, texto_alerta: str, chat: str) -> dict:
    """TikTok / X / YouTube pelo Buffer (com BUFFER_API_KEY) e Instagram / Facebook direto pela Meta
    (com META_TOKEN, desde 07/12/2026), se PUBLICAR_REDES for diferente de "nao". Depois, o vídeo no
    chat de alertas com o resultado. textos: função que devolve os textos das redes.
    Devolve os ids do Instagram/Facebook ({ rede: id }), que a coleta de métricas usa."""
    resultado, ids_meta, res = "", {}, []
    publicar = os.getenv("PUBLICAR_REDES", "sim").lower() != "nao"
    usa_buffer = publicar and buffer_redes.ativo()
    usa_meta = publicar and meta_redes.ativo()
    if usa_buffer or usa_meta:
        url = subir_video(arquivo)
        if usa_buffer:
            res += buffer_redes.publicar(url, textos()) if url else [("buffer", False, "sem link público")]
        if usa_meta:
            # Instagram/Facebook não dependem do link: sem ele, o vídeo vai como arquivo
            r_meta, ids_meta = meta_redes.publicar(arquivo, url, textos())
            res += r_meta
        resultado = "\n".join(f"{'✅' if ok else '❌'} {rede}: {'publicado' if ok else det}" for rede, ok, det in res)
        print(f"[Vídeos] Redes:\n{resultado}")
    aviso = aviso_do_video(res, publicou=bool(usa_buffer or usa_meta))
    if chat and aviso == "video":
        # sem publicação automática (PUBLICAR_REDES=nao ou sem chaves): o vídeo vai ao chat para postar à mão
        cap = texto_alerta[:1024]
        with open(arquivo, "rb") as f:
            _enviar("sendVideo", chat,
                    {"chat_id": chat, "caption": cap, "supports_streaming": "true",
                     "width": "1080", "height": "1920"},
                    arquivos={"video": (arquivo.name, f.read(), "video/mp4")})
    elif chat and aviso:
        # 08/12/2026: post novo que saiu certo não avisa mais; só chega alerta quando alguma rede falhou
        _enviar("sendMessage", chat, {"chat_id": chat, "text": (aviso + "\n\n" + texto_alerta)[:4000],
                                      "link_preview_options": {"is_disabled": True}})
    return ids_meta


def aviso_do_video(res: list, publicou: bool) -> str:
    """O que mandar ao chat de alertas depois de um vídeo (08/12/2026: só falha avisa).
    "video" = mandar o próprio vídeo (não houve publicação automática); texto = alerta de falha; "" = nada."""
    if not publicou:
        return "video"
    falhas = [(rede, det) for rede, ok, det in res if not ok]
    if not falhas:
        return ""
    return "⚠️ Fafito — vídeo: " + ", ".join(rede for rede, _ in falhas) + " falhou:\n" + \
        "\n".join(f"❌ {rede}: {det}" for rede, det in falhas)


def textos_top5(tema: dict, itens: list) -> dict:
    """Legenda do Top 5 (todas as redes), texto curto (X, sem link: cada link é longo) e título."""
    import narracao
    linhas, curtas = [], []
    for i, (canal, p) in enumerate(itens):
        pos = len(itens) - i
        nome = _nome_legenda(p)
        linhas.append(f"#{pos} {nome[:70]}: {_linha_preco(p)}")
        curtas.append(f"{pos}. {narracao._nome_curto(nome, 4)[:30]}: {_reais(p['priceMin'] / 100_000)}")
    hoje = datetime.now(timezone(timedelta(hours=-3))).strftime("%d/%m")
    tags = "#achadinhos #ofertas #promocao #top5 #fafitoofertas"
    titulo = tema["gancho"].capitalize().replace("r$", "R$")
    legenda_ = (f"🔥 {tema['gancho']}\n\n" + "\n".join(linhas[::-1]) +
                f"\n\n📌 Salva pra não perder · todos os links na bio\n"
                f"Preços de {hoje}, sujeitos a alteração.\n\n{tags}")
    curto = f"🔥 {titulo}\n\n" + "\n".join(curtas[::-1]) + "\n\nLinks no perfil 👆 #ofertas #fafitoofertas"
    return {"legenda": legenda_, "curto": curto, "titulo": titulo}


def main_top5():
    import top5
    chat = os.getenv("ALERT_CHAT_ID", "").strip()
    log = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []
    hoje = datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%d")
    chave = f"top5-{hoje}"
    if chave in {str(x.get("itemId")) for x in log} and os.getenv("FORCAR_TOP5", "") != "sim":
        print(f"[Top 5] {chave} já saiu hoje")
        return
    # itens dos 2 últimos Top 5 não se repetem
    evitar = {i for x in [e for e in log if e.get("canal") == "top5"][-2:] for i in x.get("itens", [])}
    pasta = Path(os.getenv("VIDEOS_DIR") or tempfile.mkdtemp())
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / f"{chave}.mp4"
    ok, tema, itens = top5.gerar_top5(str(arquivo), evitar=evitar)
    if not ok:
        return
    textos = textos_top5(tema, itens)
    links = "\n".join(f"#{len(itens) - i} {link_oferta(p)}" for i, (_, p) in enumerate(itens))
    print(f"[Vídeos] {arquivo.name} ({arquivo.stat().st_size // 1024} KB)\n{textos['legenda']}\n")
    ids_meta = publicar_e_avisar(arquivo, lambda: textos, f"{textos['legenda']}\n\n— links:\n{links}", chat)
    entrada = {"itemId": chave, "canal": "top5", "nome": tema["gancho"], "tema": tema["id"],
               "itens": [str(p["itemId"]) for _, p in itens],
               "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if ids_meta:
        entrada["meta"] = ids_meta  # ids no Instagram/Facebook: a coleta de métricas lê daqui
    log.append(entrada)
    LOG.write_text(json.dumps(log[-300:], ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "top5":
        main_top5()
    else:
        main()
