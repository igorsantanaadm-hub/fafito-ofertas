"""
exemplos.py — Renderiza exemplos do formato novo SEM publicar nada: um achado único de casa,
um de tech, o Top 5 temático e os slides do carrossel "Achados do Fafito", com a legenda de cada um
(a do Instagram/Facebook, com o "Comenta QUERO", e a do TikTok/YouTube).

    python src/exemplos.py pasta-de-saida            # tudo
    python src/exemplos.py pasta-de-saida achados    # só os 2 achados únicos

Usa as ofertas mais recentes dos posts_log (com foto). Voz e roteiro com IA só se houver
GEMINI_API_KEY (ou edge-tts); música só se houver faixa em assets/musica/.
"""

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).parent.parent


def ultima_oferta(canal: str, minimo_desconto: float = 0.2) -> dict | None:
    log = json.loads((RAIZ / "channels" / canal / "posts_log.json").read_text(encoding="utf-8"))
    for e in reversed(log):
        p = e.get("produto_data") or {}
        if p.get("priceMin") and (p.get("imagem") or p.get("imageUrl")) and (p.get("priceDiscountRate") or 0) >= minimo_desconto:
            return dict(p, _canal=canal)
    return None


def main():
    import carrossel
    import top5
    import videos
    from video_oferta import baixar_foto, gerar_video
    import narracao

    pasta = Path(sys.argv[1] if len(sys.argv) > 1 else "exemplos")
    pasta.mkdir(parents=True, exist_ok=True)
    so = sys.argv[2] if len(sys.argv) > 2 else "tudo"
    for canal in ("casa", "tech"):
        p = ultima_oferta(canal)
        if not p:
            print(f"[Exemplos] sem oferta de {canal}")
            continue
        rot = narracao.roteiro_video(p, canal)
        arq = pasta / f"achado-{canal}.mp4"
        ok = gerar_video(p, str(arq), canal, rot=rot)
        t = videos.textos_redes(p, canal, "", rot, numero=123)
        (pasta / f"achado-{canal}.txt").write_text(
            f"INSTAGRAM/FACEBOOK:\n{t['legenda_meta']}\n\nTIKTOK/YOUTUBE:\n{t['legenda']}", encoding="utf-8")
        print(f"[Exemplos] {arq}: {'ok' if ok else 'FALHOU'}")
    if so == "achados":
        return
    tema, itens = top5.escolher(ofertas=top5.ofertas_recentes(dias=14))
    if tema:
        fotos = [baixar_foto(p) for _, p in itens]
        arq = pasta / f"top5-{tema['id']}.mp4"
        ok, _, _ = top5.gerar_top5(str(arq), itens, tema, fotos=fotos)
        (pasta / f"top5-{tema['id']}.txt").write_text(videos.textos_top5(tema, itens, 124)["legenda_meta"], encoding="utf-8")
        print(f"[Exemplos] {arq}: {'ok' if ok else 'FALHOU'}")
    itens = carrossel.escolher_produtos(top5.ofertas_recentes(dias=14))
    if len(itens) >= 5:
        modelo, gancho, destaque = carrossel.gancho_serie(None)
        fotos = [carrossel.quadro_do_video(p) or baixar_foto(p) for _, p in itens]
        for i, b in enumerate(carrossel.gerar_slides(1, gancho, destaque, itens, fotos)):
            (pasta / f"carrossel-{i + 1}.jpg").write_bytes(b)
        (pasta / "carrossel.txt").write_text(carrossel.legenda(1, itens, "meta", 125), encoding="utf-8")


if __name__ == "__main__":
    main()
