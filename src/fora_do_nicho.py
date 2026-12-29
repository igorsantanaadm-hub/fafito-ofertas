"""fora_do_nicho.py — Só lê: quantas ofertas dos canais públicos (channels/fontes_telegram.yml) não cabem
em nenhum nicho, e quantos posts ficam de fora por causa da loja. Não posta nada."""

import sys
from collections import Counter
from datetime import datetime, timedelta, timezone

import telegram_fontes as tf
from classificador import classificar

NICHOS = ["tech", "pet", "beleza", "casa", "moda", "fitness", "livros", "baby"]


def main(horas: float):
    limite = datetime.now(timezone.utc) - timedelta(hours=horas)
    nomes, motivos = {}, Counter()
    for fonte in tf.fontes_comuns().get("canais") or []:
        try:
            posts = [p for p in tf.baixar_canal(fonte) if (tf._data(p["data"]) or limite) >= limite]
        except Exception as e:  # noqa: BLE001
            print(f"@{fonte}: não deu para ler ({e})")
            continue
        for p in posts:
            hosts = {tf._host(u) for u in tf.re.findall(r"https?://[^\s<>\"']+", p["texto"])} - {"t.me", "telegram.me"}
            o = tf.oferta_do_post(p, fonte)
            if not o:
                motivos[(fonte, "fora: " + (", ".join(sorted(hosts))[:60] or "sem link"))] += 1
                continue
            motivos[(fonte, "aceita: " + o["loja"])] += 1
            nome = o["nome"] or tf.extrair_nome(p["texto"])
            if nome:
                nomes[(o["loja"], o["chave"])] = nome
    print(f"\n== Posts das últimas {horas:g} h")
    for (fonte, m), n in sorted(motivos.items(), key=lambda x: (x[0][0], -x[1])):
        print(f"  @{fonte} · {n} · {m}")
    lista = list(nomes.values())
    onde = {n: [] for n in lista}
    for nicho in NICHOS:
        votos, _ = classificar(nicho, lista)
        if votos is None:
            print(f"⚠️ a IA não respondeu para {nicho}")
            continue
        for n, ok in zip(lista, votos):
            if ok:
                onde[n].append(nicho)
    fora = [n for n, x in onde.items() if not x]
    print(f"\n== {len(lista)} oferta(s) de loja aceita, {len(fora)} sem nicho")
    for n, x in onde.items():
        print(f"  {'❌ nenhum' if not x else ', '.join(x)} · {n[:70]}")


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 24)
