# Diário de bordo — Fafito Ofertas

## 04/12/2026 — Coleta diária de métricas
- Novo `src/metricas.py` + workflow "Métricas (só lê números)" (todo dia 23h37 de Brasília): grava `dados/seguidores.jsonl` (membros dos 10 canais do Telegram), `dados/metricas.jsonl` (vídeos do TikTok, X e YouTube pelo Buffer, mesmo formato do Giro 60) e `dados/afiliados.jsonl` (pedidos e comissão de 30 dias de Lomadee, Shopee e AliExpress).
- Decisões: a lista de vídeos vem do próprio Buffer (posts enviados nos canais "fafito"), porque o `videos_log.json` não guarda o id do post. Falha de afiliado não manda alerta (fica no arquivo), porque Shopee/AliExpress podem recusar até liberar a permissão.
- Limites: Telegram não dá visualizações por mensagem; Buffer não dá seguidores (inscritos do YouTube só com `YOUTUBE_API_KEY`, opcional); Amazon e Mercado Livre não têm relatório de vendas por API.
- Testes: `python tests/teste_metricas.py` (sem internet e sem chaves; o workflow roda antes de coletar).
