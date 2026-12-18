"""
meta_webhook.py — Liga a Página do Fafito ao app da Meta para o "Comenta QUERO" (uma vez) e confere
as permissões do META_TOKEN. Não publica nada.

  1. POST /<página>/subscribed_apps (feed, messages): sem isso, a Meta não manda os comentários e
     mensagens da Página e do Instagram ligado a ela para o webhook do Worker (/meta).
     Sem pages_messaging (caso de uso de Messenger), assina só "feed": o Instagram funciona igual.
  2. Testa as permissões que a resposta no direct usa (comentários e mensagens do Instagram).

    python src/meta_webhook.py

Secret: META_TOKEN (token da Página, gerado de novo depois de adicionar as permissões).
"""

import sys

import meta_redes

CAMPOS = "feed,messages"


def passo(nome: str, fazer) -> bool:
    try:
        r = fazer()
        print(f"✅ {nome}: {r}")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"❌ {nome}: {meta_redes._limpar(e)[:300]}")
        return False


def main():
    if not meta_redes.ativo():
        print("❌ Sem META_TOKEN")
        sys.exit(1)
    c = meta_redes.contas()
    pagina, ig, tk = c["pagina"], c["ig"], c["token"]
    print(f"Página {pagina} · Instagram @{c.get('usuario_ig')} ({ig})")
    ok = passo("assinar a Página no app (feed, messages)",
               lambda: meta_redes.api(f"/{pagina}/subscribed_apps", {"subscribed_fields": CAMPOS}, "POST", tk))
    if not ok:  # sem pages_messaging (caso de uso de Messenger) só dá para assinar "feed": basta p/ o Instagram
        ok = passo("assinar a Página no app só com feed (sem Messenger)",
                   lambda: meta_redes.api(f"/{pagina}/subscribed_apps", {"subscribed_fields": "feed"}, "POST", tk))
    passo("assinaturas da Página",
          lambda: [(a.get("name"), a.get("subscribed_fields")) for a in
                   meta_redes.api(f"/{pagina}/subscribed_apps", {}, "GET", tk).get("data", [])])
    ok &= passo("ler comentários do Instagram (instagram_manage_comments)",
                lambda: f"{len(meta_redes.api(f'/{ig}/media', {'fields': 'id,comments_count', 'limit': 3}, 'GET', tk).get('data', []))} mídia(s) lidas")
    ok &= passo("ler o direct do Instagram (instagram_manage_messages)",
                lambda: f"{len(meta_redes.api(f'/{pagina}/conversations', {'platform': 'instagram', 'limit': 1}, 'GET', tk).get('data', []))} conversa(s) visível(is)")
    passo("ler o direct da Página (pages_messaging, opcional: só p/ o QUERO no Facebook)",
          lambda: f"{len(meta_redes.api(f'/{pagina}/conversations', {'limit': 1}, 'GET', tk).get('data', []))} conversa(s) visível(is)")
    if not ok:
        print("\nAlguma permissão faltou: gere o token da Página de novo (com as permissões novas) e atualize o META_TOKEN.")
        sys.exit(1)


if __name__ == "__main__":
    main()
