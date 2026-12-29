// "Cole o link do anúncio" (/bio?q=https://... e conversa do @fafitobuscabot): devolve o mesmo produto com o link do Fafito.
//
//   Amazon         etiqueta fafito-20 (a página da Amazon nunca é aberta: sem preço nem foto)
//   AliExpress     API oficial: preço, foto e link pelo código do produto
//   Shopee         API oficial, idem
//   Mercado Livre  parâmetros de afiliado no endereço do produto
//   Lomadee        lojas parceiras, reconhecidas pelo site (tabela dominios)
//
// Só segue redirecionamento de encurtador conhecido, um passo por vez, e para ao chegar na loja.

import { chamar, listarLojas, pedirLink, lojaBloqueada } from "./lomadee.js";
import { detalharAliExpress } from "./aliexpress.js";
import { palavrasDaBusca } from "./texto.js";
import { detalharShopee, linkShopee } from "./shopee.js";
import { anotarPrecos, diaBrt, historicoDe } from "./precos.js";

const TAG_AMAZON = "fafito-20";
const ML = "?matt_word=fafito&matt_tool=65165545"; // o mesmo de src/ml_fetch.py
const CURTOS = new Set(["amzn.to", "a.co", "amzn.eu", "link.amazon", "s.shopee.com.br", "shope.ee", "br.shp.ee",
  "s.click.aliexpress.com", "a.aliexpress.com", "meli.la"]);
const DIA = 24 * 3600 * 1000;
const EU = { "User-Agent": "Mozilla/5.0 (FafitoOfertas; link colado)", "Accept-Language": "pt-BR" };
const curto = (u) => CURTOS.has(dominio(u.hostname)) || // link de "Compartilhar" do Mercado Livre: mercadolivre.com/sec/abc
  (dominio(u.hostname) === "mercadolivre.com" && u.pathname.startsWith("/sec/"));

/** Primeiro endereço de site no texto (o app da loja cola frase + link), como URL; null se não tem. */
export function acharLink(texto) {
  const m = /https?:\/\/[^\s"'<>]+/i.exec(texto) ||
    /^(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|br|to|co|la|ee|link|net|store|shop)(?:\/[^\s"'<>]*)?$/i.exec(texto.trim());
  if (!m) return null;
  try {
    const u = new URL(/^https?:/i.test(m[0]) ? m[0] : "https://" + m[0]);
    return u.port || u.username ? null : u;
  } catch {
    return null;
  }
}

const dominio = (h) => h.toLowerCase().replace(/^www\./, "");
const e = (host, raiz) => host === raiz || host.endsWith("." + raiz);
const ler = (s) => { try { return decodeURIComponent(s); } catch { return s; } };
const nomeDoCaminho = (s) => {
  const t = ler(s || "").replace(/[-_+]+/g, " ").trim();
  return /[a-zà-ú]{3}/i.test(t) && t.includes(" ") ? t.slice(0, 100) : "";
};

/** { loja, id, url, nome } do produto no endereço, ou null se não é um produto de loja conhecida. */
export function produtoDoLink(u) {
  const h = dominio(u.hostname);
  const p = u.pathname;
  let m;
  if (e(h, "amazon.com.br")) {
    m = /(?:^\/([^/]+))?\/(?:dp|gp\/product|gp\/aw\/d|d)\/([A-Z0-9]{10})(?=\/|$)/i.exec(p);
    return m && { loja: "Amazon", id: "amz-" + m[2].toUpperCase(), url: `https://www.amazon.com.br/dp/${m[2].toUpperCase()}`, nome: nomeDoCaminho(m[1]) };
  }
  if (e(h, "aliexpress.com") || e(h, "aliexpress.us")) {
    m = /\/(?:item|i)\/(?:[^/]*\/)?(\d{8,20})/.exec(p);
    const id = m?.[1] || /^\d{8,20}$/.exec(u.searchParams.get("productIds") || "")?.[0];
    return id ? { loja: "AliExpress", id: "ali-" + id, url: `https://pt.aliexpress.com/item/${id}.html`, nome: "" } : null;
  }
  if (e(h, "shopee.com.br")) {
    m = /^\/[a-z_-]+\/(\d+)\/(\d+)/.exec(p) || /-i\.(\d+)\.(\d+)/.exec(p);
    return m && { loja: "Shopee", id: "shp-" + m[2], url: `https://shopee.com.br/product/${m[1]}/${m[2]}`, nome: nomeDoCaminho(/^\/(.+)-i\.\d/.exec(p)?.[1]) };
  }
  if (e(h, "mercadolivre.com.br")) {
    m = /^(?:\/([^/]+))?\/(p\/MLB|up\/MLBU)(\d+)/.exec(p);
    if (m) return { loja: "Mercado Livre", id: (m[2] === "p/MLB" ? "ml-MLB" : "ml-MLBU") + m[3], url: `https://www.mercadolivre.com.br/${m[2]}${m[3]}`, nome: nomeDoCaminho(m[1]) };
    m = /^\/(MLB-(\d+)([^/]*))/.exec(p);
    return m && { loja: "Mercado Livre", id: "ml-MLB" + m[2], url: `https://produto.mercadolivre.com.br/${m[1]}`, nome: nomeDoCaminho(m[3].replace(/_JM.*$/, "")) };
  }
  return null;
}

/** Produto em destaque da vitrine de afiliado do Mercado Livre (mesma regra de src/telegram_fontes.py). */
export function produtoDaVitrine(pagina) {
  const t = pagina.replaceAll("\\u002F", "/").replaceAll("\\/", "/");
  const inicio = t.indexOf('"id":"card-featured"');
  const cards = inicio < 0 ? -1 : t.indexOf('"polycards":[', inicio);
  if (cards < 0 || t.startsWith('"polycards":[]', cards)) return null;
  const meta = '"metadata":{';
  const segundo = t.indexOf(meta, t.indexOf(meta, cards) + 1);
  const url = /"url":"([^"]*)"/.exec(t.slice(cards, segundo > 0 ? segundo : cards + 10000))?.[1];
  const link = url && acharLink(url.startsWith("http") ? url : "https://" + url);
  return link ? produtoDoLink(link) : null;
}

const TENTATIVAS_VITRINE = 3;
export const espera = { ms: 700 }; // entre as tentativas (os testes zeram)

/** A vitrine às vezes vem sem o produto em destaque e na tentativa seguinte vem certa (1 em cada 4, em 29/12). */
async function abrirVitrine(orcamento, url) {
  for (let i = 1; i <= TENTATIVAS_VITRINE; i++) {
    if (i > 1) await new Promise((ok) => setTimeout(ok, espera.ms));
    const r = await chamar(orcamento, url, { redirect: "manual", headers: EU }).catch(() => null);
    const p = r?.status === 200 ? produtoDaVitrine(await r.text().catch(() => "")) : null;
    if (p) return p;
    console.log(`[Colar] vitrine do Mercado Livre sem produto (tentativa ${i}, HTTP ${r?.status || "sem resposta"})`);
    if (r?.status === 403 || r?.status === 429) return null; // recusou de propósito: não insiste
  }
  return null;
}

/** Segue encurtadores conhecidos até a loja. Devolve o endereço final (ou o último em que parou). */
async function resolver(orcamento, u) {
  for (let i = 0; i < 5; i++) {
    // o app do AliExpress manda uma página de compartilhamento com o produto em redirectUrl
    const dentro = e(dominio(u.hostname), "aliexpress.com") && !produtoDoLink(u) && acharLink(u.searchParams.get("redirectUrl") || "");
    if (dentro && produtoDoLink(dentro)) return dentro;
    if (!curto(u)) return u;
    const r = await chamar(orcamento, u.href, { redirect: "manual", headers: EU });
    const destino = r.headers.get("Location");
    if (!destino) return u;
    u = new URL(destino, u);
    if (u.protocol !== "https:" && u.protocol !== "http:") return null;
  }
  return u;
}

const RASTREIO = /^(utm_|gclid|gbraid|wbraid|fbclid|msclkid|mdasc|ref$|aff|cmpid|srsltid|igsh|ttclid|_gl)/i;

/** Loja da Lomadee dona do site, com a lista renovada uma vez por dia. */
async function lojaDoSite(env, orcamento, host) {
  const { quando } = await env.DB.prepare("SELECT MAX(criado) AS quando FROM dominios").first();
  if (!quando || Date.now() - quando > DIA) {
    const lojas = await listarLojas(env, orcamento).catch((x) => { console.log("[Colar] lojas:", x?.message || x); return []; });
    if (lojas.length) {
      const agora = Date.now();
      await env.DB.prepare("INSERT OR REPLACE INTO dominios (dominio, org, nome, criado) SELECT json_extract(value,'$[0]'), " +
        "json_extract(value,'$[1]'), json_extract(value,'$[2]'), ? FROM json_each(?)")
        .bind(agora, JSON.stringify(lojas.map((l) => [l.dominio, l.org, l.nome]))).run();
      await env.DB.prepare("DELETE FROM dominios WHERE criado < ?").bind(agora).run(); // loja que saiu do programa
    }
  }
  const partes = dominio(host).split(".");
  const tentar = partes.map((_, i) => partes.slice(i).join(".")).filter((d) => d.includes("."));
  const { results } = await env.DB.prepare(
    `SELECT dominio, org, nome FROM dominios WHERE dominio IN (${tentar.map(() => "?").join(",")}) ORDER BY LENGTH(dominio) DESC LIMIT 1`,
  ).bind(...tentar).all();
  return results?.[0] || null;
}

/**
 * origem: de onde a pessoa colou ("bio" ou "busca", o bot), para o sub-ID da venda.
 * { item: {id, nome, loja, link, preco?, original?, imagem?} } ou { erro: texto para a pessoa }.
 */
export async function converterLink(env, orcamento, colado, origem = "bio") {
  const u = await resolver(orcamento, colado).catch(() => null);
  if (!u) return { erro: "Não consegui abrir esse link. Confira se ele está completo." };
  let p = produtoDoLink(u);
  if (!p && e(dominio(u.hostname), "mercadolivre.com.br") && u.pathname.startsWith("/social/")) {
    p = await abrirVitrine(orcamento, u.href);
    if (!p) return { erro: "O Mercado Livre não me mostrou o produto desse link. Tente de novo ou abra o produto e cole o link dele." };
  }
  if (p) {
    if (p.loja === "Amazon") return { item: { ...p, link: `${p.url}?tag=${TAG_AMAZON}` } };
    if (p.loja === "Mercado Livre") return { item: { ...p, link: p.url + ML } };
    const codigo = p.id.slice(4);
    const buscar = p.loja === "Shopee" ? detalharShopee : detalharAliExpress;
    const achado = await buscar(env, orcamento, codigo).catch((x) => { console.log(`[Colar] ${p.loja}:`, x?.message || x); return undefined; });
    if (achado) {
      await anotarPrecos(env, [[achado.id, diaBrt(), Math.round(achado.preco * 100)]]);
      if (p.loja === "Shopee") achado.link = (await linkShopee(env, orcamento, p.url, [origem, "link"]).catch(() => "")) || achado.link;
      return { item: achado };
    }
    const link = p.loja === "Shopee" ? await linkShopee(env, orcamento, p.url, [origem, "link"]).catch(() => "") : "";
    if (link) return { item: { ...p, link } };
    return { erro: achado === null
      ? `Esse produto não está no programa de parceiros da ${p.loja}, então não tenho um link meu para ele.`
      : `A ${p.loja} não respondeu agora. Tente de novo em alguns minutos.` };
  }
  const h = dominio(u.hostname);
  if (["amazon.com.br", "aliexpress.com", "shopee.com.br", "mercadolivre.com.br"].some((d) => e(h, d))) {
    return { erro: "Esse link é da loja, mas não é de um produto. Abra o anúncio do produto e copie o link dele." };
  }
  const loja = await lojaDoSite(env, orcamento, u.hostname);
  if (!loja || lojaBloqueada(u.href)) return { erro: "Ainda não tenho parceria com essa loja, então não consigo gerar o meu link." };
  for (const k of [...u.searchParams.keys()]) if (RASTREIO.test(k)) u.searchParams.delete(k);
  u.protocol = "https:";
  u.hash = "";
  const link = await pedirLink(env, orcamento, { org: loja.org, url: u.href }, `${origem}-link`);
  if (!link) return { erro: `A ${loja.nome} não liberou link de parceiro para esse endereço.` };
  const nome = u.pathname.split("/").map(nomeDoCaminho).sort((a, b) => b.length - a.length)[0] || "";
  return { item: { id: "", nome, loja: loja.nome, link } };
}

/** Começo do nome, para procurar parecidos ("Fone JBL Tune 510BT Preto Bluetooth 40h" → "fone jbl tune"). */
export const nomeCurto = (nome) => palavrasDaBusca(nome).filter((p) => p.length > 1 || /\d/.test(p)).slice(0, 3).join(" ");

/** O que já sabemos do produto: { nosso: oferta postada nos últimos 7 dias, historico, nome }. */
export async function saberDoItem(env, item, agora = Date.now()) {
  const linha = item.id && await env.DB.prepare("SELECT dados FROM ofertas WHERE id = ?").bind(item.id).first();
  const nosso = linha ? JSON.parse(linha.dados) : null;
  return { nosso, nome: item.nome || nosso?.nome || "", historico: item.id ? await historicoDe(env, item.id, agora) : null };
}
