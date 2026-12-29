// Busca do usuário: ofertas do termo (com cache) e links de afiliado por página.

import { buscarProdutos, linkAfiliado, SemOrcamento, MDASC } from "./lomadee.js";
import { buscarAliExpress } from "./aliexpress.js";
import { buscarShopee } from "./shopee.js";
import { combina, chaveProduto, palavrasDaBusca, normalizar } from "./texto.js";

const VALIDADE_CACHE = 2 * 3600 * 1000; // o mesmo termo buscado de novo em 2h não gasta Lomadee
export const POR_PAGINA = 5;
const LOTE = 3;            // produtos testados em paralelo
const RESERVA_TELEGRAM = 3; // chamadas guardadas para responder ao usuário

/** Termo como fica guardado: minúsculas, sem acento e espaços repetidos. */
export function termoNormalizado(termo) {
  return normalizar(termo).replace(/\s+/g, " ").trim().slice(0, 60);
}

/** Intercala as listas (a1, b1, c1, a2...), para uma fonte não tomar a página toda. */
function intercalar(...listas) {
  const saida = [];
  for (let i = 0; i < Math.max(...listas.map((l) => l.length)); i++) {
    for (const l of listas) if (i < l.length) saida.push(l[i]);
  }
  return saida;
}

/**
 * Ofertas do termo na Lomadee, no AliExpress e na Shopee, sem o mesmo produto repetido
 * e só com as que têm todas as palavras buscadas no nome. Cada fonte vem da
 * melhor para a pior (maior desconto primeiro) e elas são intercaladas:
 * o desconto do AliExpress costuma ser inflado e tomaria a lista inteira.
 * Se uma fonte falhar, segue com a outra.
 */
export async function obterOfertas(env, orcamento, termo) {
  const chave = termoNormalizado(termo);
  const salvo = await env.DB.prepare("SELECT produtos, criado FROM cache_busca WHERE termo = ?").bind(chave).first();
  if (salvo && Date.now() - salvo.criado < VALIDADE_CACHE) return JSON.parse(salvo.produtos);

  const buscadas = palavrasDaBusca(termo);
  const [lmd, ali, shp] = await Promise.allSettled([
    buscarProdutos(env, orcamento, termo),
    buscarAliExpress(env, orcamento, termo),
    buscarShopee(env, orcamento, termo),
  ]);
  if (lmd.status === "rejected" && ali.status === "rejected") throw lmd.reason;
  for (const [nome, r] of [["Lomadee", lmd], ["AliExpress", ali], ["Shopee", shp]]) {
    if (r.status === "rejected") console.log(`[Busca] ${nome} falhou:`, r.reason?.message || r.reason);
  }
  const ordenar = (lista) => lista
    .filter((p) => combina(p.nome, buscadas))
    .sort((a, b) => b.desconto - a.desconto || a.preco - b.preco);
  const produtos = intercalar(
    ordenar(lmd.status === "fulfilled" ? lmd.value : []),
    ordenar(ali.status === "fulfilled" ? ali.value : []),
    ordenar(shp.status === "fulfilled" ? shp.value : []),
  );

  const vistos = new Set();
  const ofertas = produtos.filter((p) => {
    const k = chaveProduto(p.nome);
    if (vistos.has(k)) return false;
    vistos.add(k);
    return true;
  });
  await env.DB.prepare("INSERT OR REPLACE INTO cache_busca (termo, produtos, criado) VALUES (?, ?, ?)")
    .bind(chave, JSON.stringify(ofertas), Date.now()).run();
  return ofertas;
}

/**
 * A partir da posição `inicio` da lista, junta até POR_PAGINA ofertas com link
 * de afiliado. Muitos produtos do catálogo saíram do site da loja, então
 * testa em lotes paralelos até completar a página ou acabar o orçamento.
 * Devolve { itens, proximo } — proximo é a posição para o "Ver mais" (null se acabou).
 */
export async function paginaComLinks(env, orcamento, ofertas, inicio = 0, mdasc = MDASC) {
  const itens = [];
  const lojasRuins = new Map();
  let i = inicio;
  try {
    while (itens.length < POR_PAGINA && i < ofertas.length) {
      // AliExpress já vem com link: entra sem gastar chamada
      if (ofertas[i].link) {
        itens.push(ofertas[i]);
        i += 1;
        continue;
      }
      // cada produto da Lomadee pode gastar até 3 chamadas (loja, página, encurtador)
      const cabem = Math.floor((orcamento.restante - RESERVA_TELEGRAM) / 3);
      const tamanho = Math.min(LOTE, POR_PAGINA - itens.length, cabem);
      if (tamanho <= 0) break;
      const lote = ofertas.slice(i, i + tamanho);
      i += lote.length;
      const links = await Promise.all(lote.map((p) => p.link || linkAfiliado(env, orcamento, p, lojasRuins, mdasc)));
      lote.forEach((p, k) => { if (links[k]) itens.push({ ...p, link: links[k] }); });
    }
  } catch (e) {
    if (!(e instanceof SemOrcamento)) throw e;
  }
  return { itens, proximo: i < ofertas.length ? i : null };
}
