"""
meta_diagnostico.py — Lista os comentários dos 3 últimos posts do Instagram e as assinaturas da
Página, para conferir o "Comenta QUERO" (usado pelo workflow "Meta: diagnóstico do QUERO").
"""

import meta_redes


def main():
    c = meta_redes.contas()
    pagina, ig, tk = c["pagina"], c["ig"], c["token"]
    print(f"Página {pagina} · Instagram @{c.get('usuario_ig')} ({ig})")
    assin = meta_redes.api(f"/{pagina}/subscribed_apps", {}, "GET", tk).get("data", [])
    print("Assinaturas da Página:", [(a.get("name"), a.get("subscribed_fields")) for a in assin])
    midias = meta_redes.api(f"/{ig}/media", {"fields": "id,caption,timestamp,comments_count", "limit": 3},
                            "GET", tk).get("data", [])
    for m in midias:
        legenda = (m.get("caption") or "").replace("\n", " ")
        post = "POST" in legenda and legenda[legenda.find("POST"):][:10]
        print(f"\nMídia {m['id']} · {m.get('timestamp')} · {m.get('comments_count')} comentário(s) · {post or 'sem POST n'}")
        try:
            coms = meta_redes.api(f"/{m['id']}/comments", {"fields": "id,text,username,timestamp,from",
                                                            "limit": 10}, "GET", tk).get("data", [])
        except Exception as e:  # noqa: BLE001
            print("  ❌ comentários:", meta_redes._limpar(e)[:200])
            continue
        for x in coms:
            print(f"  - {x.get('timestamp')} @{x.get('username')} (id {x.get('from', {}).get('id')}): {x.get('text')!r}")


if __name__ == "__main__":
    main()
