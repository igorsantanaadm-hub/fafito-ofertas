# Clipes do Fafito apresentador

Os vídeos das ofertas (`src/video_oferta.py`) são apresentados pelo Fafito em três momentos:

| Momento | Quando | O que ele faz | Nome do arquivo |
|---|---|---|---|
| **abertura** | 0 a 1,6 s, grande no meio da tela | surpreso com o preço, reage ("Olha o que eu achei!") | `abertura*.mp4` |
| **apresenta** | meio do vídeo, pequeno no canto de baixo à esquerda | fala e gesticula, aponta para cima e para a direita (onde está o produto). **Repete em loop** | `apresenta*.mp4` |
| **final** | últimos 2,4 s, no canto | comemora: pula, vibra, faz joinha. **Repete em loop** | `final*.mp4` |

Enquanto não houver arquivo para um momento, o vídeo usa uma animação provisória feita a partir do
`assets/fafito.png` (pulo, balanço). É só colocar os arquivos aqui e fazer commit, sem mexer em código.

## Como gerar

1. Na ferramenta de IA que transforma imagem em vídeo, suba o **`base_fundo_verde.png`** (desta pasta)
   como primeiro quadro. Formato vertical 9:16, de 2 a 5 segundos.
2. Use um dos prompts abaixo.
3. Salve aqui com o nome do momento: `abertura.mp4`, `apresenta.mp4`, `final.mp4`.
   Pode ter mais de um por momento (`abertura_2.mp4`, `abertura_susto.mp4`...): cada vídeo sorteia um,
   e o mesmo produto sempre sai com o mesmo clipe.

### Prompts (pode colar em inglês, as ferramentas costumam obedecer melhor)

**abertura**
> The cartoon raccoon looks at the camera, suddenly surprised and excited, eyes wide, jumps back a little
> and then smiles big, as if he just found an incredible deal. Keep the solid green background unchanged,
> static camera, no other objects, no text.

**apresenta** (pense que vai repetir em loop: peça para começar e terminar na mesma pose)
> The cartoon raccoon talks enthusiastically to the camera and points up and to his left with his hand,
> nodding, like a TV presenter showing a product. Starts and ends in the same pose. Keep the solid green
> background unchanged, static camera, no other objects, no text.

**final**
> The cartoon raccoon celebrates: hops happily, pumps his fist and gives a thumbs up to the camera.
> Starts and ends in the same pose. Keep the solid green background unchanged, static camera, no text.

## Regras para o recorte sair limpo

- **Fundo verde liso** (`.mp4`): a cor é lida no canto de cima à esquerda do 1º quadro e removida.
  Sem sombra no chão, sem degradê e sem nada verde no Fafito.
- Também vale um **`.webm` ou `.mov` com fundo transparente**, se a ferramenta exportar assim.
- Câmera parada. O tamanho do Fafito no vídeo é ajustado sozinho, então não importa se ele está
  grande ou pequeno no clipe.
- Só os primeiros segundos de cada clipe são usados: abertura 2,1 s, apresenta 8 s e final 2,9 s.
- Mantenha o personagem igual ao `fafito.png` (guaxinim, jaqueta azul com laranja, estrela amarela).
  Se a ferramenta mudar a cara dele, gere de novo.
- Conteúdo feito com IA: quando a rede pedir (TikTok, Instagram), marque o vídeo como "gerado por IA".

## Conferir antes de publicar

Rode **Vídeos para TikTok e Shorts** em Actions com `publicar = nao`. O vídeo chega só no chat de
alertas e fica para baixar em *Artifacts*. O log mostra quais clipes entraram, por exemplo
`[Fafito] Clipes: abertura.mp4, apresenta.mp4, provisório (final)`.
