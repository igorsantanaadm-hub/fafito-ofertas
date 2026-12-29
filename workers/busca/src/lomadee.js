// Lomadee: busca de produtos e link de afiliado (mesma lógica do
// src/lomadee_fetch.py dos canais, adaptada ao Worker).
//
// Cada chamada externa gasta do `orcamento` da execução: o plano grátis do
// Cloudflare permite 50 por execução (Lomadee + lojas + Telegram somados).

import { normalizar } from "./texto.js";

const API = "https://api.lomadee.com.br";
const DESCONTO_MINIMO = 0.10;
const DESCONTO_MAXIMO_CONFIAVEL = 0.85; // acima disso costuma ser erro de cadastro
const DOMINIOS_BLOQUEADOS = ["rovitex.com.br"]; // links quebram no navegador (ver lomadee_fetch.py)

const DIA = 24 * 3600 * 1000;
const VALIDADE_LINK = 7 * DIA;
const VALIDADE_FALHA = 1 * DIA; // produto sem link: tenta de novo no dia seguinte
const VALIDADE_LOJA = 1 * DIA;

export class SemOrcamento extends Error {}

/** fetch que desconta do orçamento de chamadas externas da execução. */
export async function chamar(orcamento, url, opcoes = {}) {
  if (orcamento.restante <= 0) throw new SemOrcamento();
  orcamento.restante -= 1;
  return fetch(url, opcoes);
}

function cabecalhos(env) {
  return { "x-api-key": env.LOMADEE_API_KEY, "Content-Type": "application/json", "User-Agent": "FafitoBusca/1.0" };
}

/** "$ 79,00" / "19990" / "199.90" / 199.9 → número (inválido → 0). */
export function numero(valor) {
  if (typeof valor === "number") return valor;
  if (typeof valor !== "string") return 0;
  let t = valor.replace(/[^\d,.\-]/g, "");
  if (t.includes(",")) t = t.replace(/\./g, "").replace(",", ".");
  const n = parseFloat(t);
  return Number.isFinite(n) ? n : 0;
}

/** Entre as variações disponíveis, [preço, preço original] da mais barata. */
function melhorPreco(item) {
  let melhor = null;
  for (const opcao of item.options || []) {
    if (opcao.available === false) continue;
    for (const pr of opcao.pricing || []) {
      const preco = numero(pr.price);
      const original = numero(pr.listPrice) || preco;
      if (preco > 0 && (!melhor || preco < melhor[0])) melhor = [preco, original];
    }
  }
  return melhor;
}

export function lojaBloqueada(url) {
  const dominio = String(url || "").toLowerCase().replace(/^https?:\/\/(www\.)?/, "").split("/")[0];
  return DOMINIOS_BLOQUEADOS.some((d) => dominio === d || dominio.endsWith("." + d));
}

/** Item da API → produto no formato do bot, ou null se não serve (sem desconto, fora do ar...). */
export function normalizarProduto(item) {
  if (item.available === false || !item.url || lojaBloqueada(item.url)) return null;
  const precos = melhorPreco(item);
  if (!precos) return null;
  const [preco, original] = precos;
  const desconto = original > preco ? (original - preco) / original : 0;
  if (desconto < DESCONTO_MINIMO || desconto > DESCONTO_MAXIMO_CONFIAVEL) return null;
  return {
    id: `lmd-${item._id || item.id || ""}`,
    nome: String(item.name || "").slice(0, 100),
    preco,
    original,
    desconto: Math.round(desconto * 10000) / 10000,
    url: item.url,
    org: item.organizationId || "",
    imagem: item.images?.[0]?.url || "",
  };
}

/** Busca o termo na Lomadee (até 2 páginas de 100) e devolve os produtos com desconto. */
export async function buscarProdutos(env, orcamento, termo) {
  const itens = [];
  for (let pagina = 1; pagina <= 2; pagina++) {
    const url = `${API}/affiliate/products?` + new URLSearchParams({
      search: termo, isAvailable: "true", limit: "100", page: String(pagina),
    });
    const resp = await chamar(orcamento, url, { headers: cabecalhos(env) });
    if (!resp.ok) {
      if (itens.length) break; // falhou no meio: aproveita o que veio
      throw new Error(`Lomadee respondeu ${resp.status}: ${(await resp.text()).slice(0, 200)}`);
    }
    const dados = (await resp.json()).data || [];
    itens.push(...dados);
    if (dados.length < 100) break;
  }
  const vistos = new Set();
  const produtos = [];
  for (const item of itens) {
    const p = normalizarProduto(item);
    if (p && !vistos.has(p.id)) {
      vistos.add(p.id);
      produtos.push(p);
    }
  }
  return produtos;
}

// ------------------------------------------------------------------ lojas

/** true (ativa), false (desativada ou não liberada para a conta) ou null (não deu para saber). Cache de 1 dia no D1. */
export async function lojaAtiva(env, orcamento, org) {
  if (!org) return null;
  const salvo = await env.DB.prepare("SELECT ativa, criado FROM lojas WHERE org = ?").bind(org).first();
  if (salvo && Date.now() - salvo.criado < VALIDADE_LOJA) return salvo.ativa === null ? null : !!salvo.ativa;

  let ativa = null, nome = null;
  const resp = await chamar(orcamento, `${API}/affiliate/brands/${org}`, { headers: cabecalhos(env) });
  if (resp.status === 404) ativa = false;
  else if (resp.ok) {
    let loja = await resp.json();
    if (loja && typeof loja.data === "object" && !Array.isArray(loja.data)) loja = loja.data;
    nome = loja?.name || null;
    const rede = loja?.network || {};
    if (rede.active === false) ativa = false;
    else if (rede.active === true) ativa = true;
  }
  await env.DB.prepare("INSERT OR REPLACE INTO lojas (org, ativa, nome, criado) VALUES (?, ?, ?, ?)")
    .bind(org, ativa === null ? null : ativa ? 1 : 0, nome, Date.now()).run();
  return ativa;
}

// ------------------------------------------------------------------ página do produto

const NAVEGADOR = {
  "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
  "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
  "Accept-Language": "pt-BR,pt;q=0.9",
};
const TITULOS_NAO_ENCONTRADO = ["nao encontrad", "not found", "oops", "pagina inexistente", "produto indisponivel"];
const MARCADOR_PRODUTO = /"@type"\s*:\s*"Product"|property=["']og:type["']\s+content=["']product|content=["']product["']\s+property=["']og:type|itemtype=["']https?:\/\/schema\.org\/Product/i;

/**
 * "ok", "bloqueio" (a loja recusa robôs: 403/429) ou "falha" (produto saiu do site).
 * O catálogo da Lomadee traz produtos que já saíram da loja: o link funciona mas
 * cai em "Não encontrado".
 */
export async function checarPagina(orcamento, url) {
  let resp;
  try {
    resp = await chamar(orcamento, url, { headers: NAVEGADOR, redirect: "follow" });
  } catch (e) {
    if (e instanceof SemOrcamento) throw e;
    return "falha";
  }
  if (resp.status === 403 || resp.status === 429) return "bloqueio";
  const corpo = (await resp.text()).slice(0, 400000);
  const titulo = normalizar((corpo.match(/<title[^>]*>([^<]*)/i) || [])[1] || "");
  if (resp.status >= 400 || TITULOS_NAO_ENCONTRADO.some((t) => titulo.includes(t))) return "falha";
  return MARCADOR_PRODUTO.test(corpo) ? "ok" : "falha";
}

// ------------------------------------------------------------------ link de afiliado

export const MDASC = "busca-bot"; // vendas que vieram do @fafitobuscabot

/** Lojas liberadas para a conta: [{ dominio, org, nome }]. A API entrega 20 por página. */
export async function listarLojas(env, orcamento) {
  const pagina = async (n) => {
    const r = await chamar(orcamento, `${API}/affiliate/brands?limit=100&page=${n}`, { headers: cabecalhos(env) });
    if (!r.ok) throw new Error(`Lomadee respondeu ${r.status}`);
    return r.json();
  };
  const primeira = await pagina(1);
  const total = Math.min(Number(primeira.pagination?.totalPages) || 1, 12);
  const outras = await Promise.all(Array.from({ length: total - 1 }, (_, i) => pagina(i + 2)));
  return [primeira, ...outras].flatMap((p) => p.data || [])
    .filter((b) => b.site && b.id && b.network?.active !== false)
    .map((b) => ({ dominio: String(b.site).toLowerCase().replace(/^https?:\/\//, "").replace(/^www\./, "").split("/")[0], org: b.id, nome: String(b.name || "") }))
    .filter((l) => l.dominio.includes("."));
}

/** Chama o encurtador e devolve o primeiro link curto ("" se a loja não libera). */
export async function pedirLink(env, orcamento, produto, mdasc = MDASC) {
  const resp = await chamar(orcamento, `${API}/affiliate/shortener/url`, {
    method: "POST",
    headers: cabecalhos(env),
    // mdasc: sub-ID do clique; os pedidos da Lomadee voltam com ele (métrica "por_origem")
    body: JSON.stringify({ organizationId: produto.org, type: "Custom", url: produto.url, mdasc }),
  });
  if (!resp.ok) return "";
  let canais = await resp.json();
  if (canais && !Array.isArray(canais)) canais = canais.data ?? [canais];
  if (canais && !Array.isArray(canais)) canais = [canais];
  for (const canal of canais || []) {
    const urls = canal?.shortUrls || [];
    if (urls.length) return urls[0];
  }
  return "";
}

/**
 * Link de afiliado do produto, com cache no D1 (7 dias; falha fica 1 dia).
 * `lojasRuins` guarda, nesta execução, as lojas desativadas ou com páginas
 * fora do ar, para não gastar chamadas com os outros produtos delas.
 * Devolve "" se o produto não deve ser mostrado.
 */
export async function linkAfiliado(env, orcamento, produto, lojasRuins, mdasc = MDASC) {
  // cada origem tem o seu link guardado (o sub-ID vai dentro dele)
  const chave = mdasc === MDASC ? produto.id : `${produto.id}@${mdasc}`;
  const salvo = await env.DB.prepare("SELECT link, criado FROM links WHERE produto_id = ?").bind(chave).first();
  if (salvo) {
    const idade = Date.now() - salvo.criado;
    if (salvo.link && idade < VALIDADE_LINK) return salvo.link;
    if (!salvo.link && idade < VALIDADE_FALHA) return "";
  }
  if ((lojasRuins.get(produto.org) || 0) >= 2) return "";

  const guardar = (link) => env.DB.prepare("INSERT OR REPLACE INTO links (produto_id, link, criado) VALUES (?, ?, ?)")
    .bind(chave, link, Date.now()).run();

  if ((await lojaAtiva(env, orcamento, produto.org)) === false) {
    lojasRuins.set(produto.org, 99);
    await guardar("");
    return "";
  }
  const pagina = await checarPagina(orcamento, produto.url);
  // "bloqueio": a loja recusa o servidor do Cloudflare, mas o link costuma
  // abrir normal no celular do usuário. Aceita, sem gravar falha.
  if (pagina === "falha") {
    lojasRuins.set(produto.org, (lojasRuins.get(produto.org) || 0) + 1);
    await guardar("");
    return "";
  }
  const link = await pedirLink(env, orcamento, produto, mdasc);
  if (!link) lojasRuins.set(produto.org, 99); // loja não liberou link para a conta
  await guardar(link);
  return link;
}
