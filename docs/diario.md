# Diário de bordo — Fafito Ofertas

## 04/12/2026 — Coleta diária de métricas
- Novo `src/metricas.py` + workflow "Métricas (só lê números)" (todo dia 23h37 de Brasília): grava `dados/seguidores.jsonl` (membros dos 10 canais do Telegram), `dados/metricas.jsonl` (vídeos do TikTok, X e YouTube pelo Buffer, mesmo formato do Giro 60) e `dados/afiliados.jsonl` (pedidos e comissão de 30 dias de Lomadee, Shopee e AliExpress).
- Decisões: a lista de vídeos vem do próprio Buffer (posts enviados nos canais "fafito"), porque o `videos_log.json` não guarda o id do post. Falha de afiliado não manda alerta (fica no arquivo), porque Shopee/AliExpress podem recusar até liberar a permissão.
- Limites: Telegram não dá visualizações por mensagem; Buffer não dá seguidores (inscritos do YouTube só com `YOUTUBE_API_KEY`, opcional); Amazon e Mercado Livre não têm relatório de vendas por API.
- Testes: `python tests/teste_metricas.py` (sem internet e sem chaves; o workflow roda antes de coletar).

## 04/12/2026 — Instagram e formato dos seguidores
- `seguidores.jsonl` agora segue o formato dos outros robôs (`{ data, dia, rede, n }`): a Central guarda 1 número por rede e por dia, então o Telegram vira a soma dos 10 canais (cada canal em `canais`; sem total se algum canal falhar).
- Instagram (e Página do Facebook, se tiver "fafito" no nome) pela API da Meta com o secret opcional `META_TOKEN`; sem ele, pula sem erro.

## 04/12/2026 — 1º run das métricas
- Run manual ok. Telegram: 2 membros em cada canal (20 no total). Buffer: 13 vídeos no TikTok e X (TikTok devolve 0 em tudo, mesmo com 96 h, igual ao Giro; X tem 1 a 2 views). Lomadee: 0 pedidos em 30 dias. Shopee: os secrets não existem neste repo.
- AliExpress respondia "405 The result is empty" quando não há pedido: agora isso conta como 0 pedidos, não como erro.
- Instagram também pelo par `IG_TOKEN` + `IG_USER_ID` (mesmos nomes do Jararaca). O repo do Fafito ainda não tem nenhum secret do Instagram.

## 05/12/2026 — Inscritos do YouTube sem depender do Buffer
- O Igor cadastrou `YOUTUBE_API_KEY`, mas o canal do YouTube do Fafito não está no Buffer, então a coleta não sabia qual canal ler. Agora, sem canal no Buffer, usa a variável do repositório `YOUTUBE_CANAL` (@nome, link ou id UC…; não é segredo) com `forHandle` da YouTube Data API.
- Instagram e Facebook: o código já existe; falta o secret `META_TOKEN` (ou `IG_TOKEN` + `IG_USER_ID`, que só dá o Instagram). Métricas por post dessas redes só quando o Fafito publicar nelas.
- Ficam de fora: seguidores do TikTok (API oficial exige aprovação do app) e do X (API agora é paga por uso).

## 05/12/2026 — META_TOKEN aceita token de Página
- O `META_TOKEN` agora pode ser o token da Página do Fafito (o mesmo tipo dos outros robôs, que nunca vence). Antes só funcionava token de usuário (`/me/accounts`), que vence em 60 dias. Se `/me/accounts` recusar, lê o `/me` como a própria Página.

## 05/12/2026 — Seguidores do Instagram e do Facebook ligados
- PR #11 aprovado (merge): META_TOKEN aceita o token da Página do Fafito, que não vence. Segredo META_TOKEN gravado com o token da Página "Fafito Ofertas" (id 1495045990359356).
- Problema: a 1ª rodada falhou porque o Instagram do Fafito não estava ligado à Página. Ligado em Configurações da Página → Instagram → Conectar conta.
- Conferido: "Métricas (só lê números)" #4 passou; `dados/seguidores.jsonl` ganhou as linhas instagram (6) e facebook (0).

## 07/12/2026 — Vídeos também no Instagram e no Facebook (direto pela Meta)
- Pedido do Igor: o Buffer grátis tem só 3 canais (TikTok, X e YouTube). Instagram e Facebook agora vão como Reel pelo novo `src/meta_redes.py`, o mesmo caminho dos outros robôs, sem gastar vaga no Buffer. Usa o `META_TOKEN` (token da Página) que já existia; `PUBLICAR_META=nao` desliga só essas duas.
- O resultado aparece junto no aviso do Telegram (✅/❌ por rede) e os ids ficam em `channels/videos_log.json` → `meta`. A coleta diária (`metricas.py`) lê os números desses Reels e grava em `dados/metricas.jsonl` (rede instagram/facebook), que a Central já mostra.
- A conferir no 1º vídeo: o token precisa das permissões de publicar (`instagram_content_publish` e `pages_manage_posts`). Se faltar, o aviso mostra "falta permissão de publicar" e as outras redes seguem normais.
- O repo local tinha uma cópia antiga de `metricas.py` e `metricas.yml` (igual ao commit 937d1e7); guardada no `git stash` antes de atualizar.

## 10/12/2026 — vigia de riscos: o robô anota as próprias cotas em `dados/cotas.json`
- A Central (só lê) passa a avisar antes de o Fafito parar. Novo `src/cotas.py`: conta pedidos ao Gemini (classificador e redator), ao Groq (reserva) e à voz do Gemini (vídeos); anota `esgotada_em` quando a resposta 429 é da cota do DIA. Formato: `central/docs/formatos.md` → "Vigia de riscos".
- `producao`: cada rodada de canal (`main.py`) que termina sem post recusado zera as falhas; post recusado ou erro inesperado soma 1 (o motivo vai em `ultimo_erro`, com o nome do canal). Os 10 canais dividem o mesmo contador.
- Os canais rodam quase juntos, então o uso passa por `.cotas-rodada.json` (fora do git) e cada workflow (canais, vídeos, stories) ganhou o passo "Salvar cotas", depois do log de posts e com `continue-on-error`. "conta" é apelido (serviço + 6 letras embaralhadas da chave), nunca a chave. Teste: `tests/teste_cotas.py` (roda no workflow Métricas).

## 10/12/2026 — Post não falha mais com desconto de 100%
- Na rodada manual do Livros (#71) alguns quadrinhos não saíram: a loja mandou desconto de 100%, e a conta do preço "De" (`preço ÷ (1 − desconto)`) em `src/publisher.py` dividia por zero.
- Agora desconto fora de 0–100% vale como "sem desconto": o post mostra só o preço. As outras telas (story, vídeo, top 5, narração) já tinham essa trava.
- Correção do passo "Salvar cotas": comparava com o GitHub antes do `git add` e não via o `dados/cotas.json` novo. Teste novo: `tests/teste_preco.py` (roda no workflow Métricas).

## 25/12/2026 — Piloto: vídeo de piada com cenas de IA (custo zero, não publica)
- Pedido do Igor, a partir de dois Reels de cachorro com braços musculosos. Novo `src/piada.py` + workflow manual "Piloto de piada com IA (não publica)": "Amor, para de comprar besteira" / "Eu:", 4 cenas com um produto real do canal pet, selo "Vídeo feito com IA" e a foto real no fim.
- A 1ª versão chamava o Gemini Omni (cerca de US$ 0,70 por vídeo; o Veo foi desligado em 22/10/2026). O Igor pediu custo 0 e a chamada paga saiu do código: nenhum gerador de vídeo ou imagem da API do Gemini é grátis.
- Agora são 2 passos: `roteiro` manda a piada, a foto e o texto para colar num app grátis (Google Vids ou Flow); `montar` baixa as cenas pelo link do Google Drive e fecha o vídeo.
- Ensaio testado com a "Roupa de Halloween com Faca para Cães". Falta testar com cenas de verdade e conferir o limite grátis dos apps na conta do Igor.

## 26/12/2026 — /bio leva ao canal principal e conta as entradas
- A `/bio` só tinha links dos canais de nicho, no rodapé. Agora o topo e o rodapé têm o botão do canal principal, o único que o Igor divulga.
- `/bio?o=<rede>` separa a origem; `/canal` conta o toque e usa um link de convite por origem; o Telegram avisa (`chat_member`) quem entrou por qual link. `/entradas` no bot mostra os números, só para o dono. Nada identifica a pessoa. Código: `workers/busca/src/entradas.js`.
- O Worker no ar desde 18/12 era do branch do PR #15 (diário do webhook da Meta), que não estava na main. `quero.js` e o teste dele vieram junto, para o deploy não tirar isso do ar.
- O canal Relógios não entrou nos repostos do Geral: está sem posts desde 28/11 e não tem workflow.

## 27/12/2026 — Leitura de preço corrigida e histórico contra desconto de enfeite
- Ideias da versão 2.0 do pega-oferta (MIT). Nos posts dos canais do Telegram, valor de cupom, desconto, cashback e frete com muitas palavras era lido como o preço ("R$ 299,90 com cupom de R$ 50" virava R$ 50). Corrigido em `src/telegram_fontes.py`.
- Novo `src/historico.py`: 96% dos posts do AliExpress e 86% dos da Shopee anunciavam 50% ou mais, então o desconto não separava oferta boa de ruim. Agora cada canal guarda o que os produtos custam em `precos.json`, barra o desconto de enfeite e avisa o menor preço.
- Só opina depois de 7 dias e 3 leituras. Grava uma vez por dia, para o repositório não crescer à toa.
- A conferir depois de uma semana: quantos produtos cada canal barra (linha `[Histórico]` no log). Se um canal ficar sem posts, afrouxar a regra.

## 27/12/2026 — Geral confere o preço antes de repostar
- Dos últimos 200 reposts, 37 tinham saído mais de 12 h depois do post original, com o preço salvo. Novo `src/conferir.py`: AliExpress e Shopee pela API oficial; Amazon e Lomadee, só post de até 6 h (`horas_sem_conferir`).
- O workflow do Geral passou a receber as chaves do AliExpress.
- A conferir na 1ª rodada: linhas `[Conferência]` no log. Se todas disserem "a API não respondeu", a consulta por produto não está liberada na conta.
