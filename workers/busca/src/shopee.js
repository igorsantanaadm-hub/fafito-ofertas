// Shopee: Open API de afiliados (GraphQL), a mesma de src/shopee_fetch.py. Sem as chaves
// (SHOPEE_APP_ID, SHOPEE_APP_SECRET) tudo aqui devolve vazio e o resto segue sem a Shopee.

import { chamar } from "./lomadee.js";

const API = "https://open-api.affiliate.shopee.com.br/graphql";
const CAMPOS = "itemId productName imageUrl priceMin priceDiscountRate ratingStar productLink offerLink";

export const configurada = (env) => Boolean(env.SHOPEE_APP_ID && env.SHOPEE_APP_SECRET);

/** Assinatura: SHA256(AppId + segundos + corpo + segredo). */
export async function assinarShopee(id, segredo, corpo, segundos) {
  const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(id + segundos + corpo + segredo));
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function consultar(env, orcamento, query) {
  const corpo = JSON.stringify({ query });
  const t = String(Math.floor(Date.now() / 1000));
  const assinatura = await assinarShopee(env.SHOPEE_APP_ID, env.SHOPEE_APP_SECRET, corpo, t);
  const r = await chamar(orcamento, API, {
    method: "POST", body: corpo,
    headers: {
      "Content-Type": "application/json",
      Authorization: `SHA256 Credential=${env.SHOPEE_APP_ID}, Timestamp=${t}, Signature=${assinatura}`,
    },
  });
  if (!r.ok) throw new Error(`Shopee respondeu ${r.status}`);
  const d = await r.json();
  if (d.errors || !d.data) throw new Error(`Shopee: ${d.errors?.[0]?.message || "resposta vazia"}`);
  return d.data;
}

function normalizar(n) {
  const preco = Number(n?.priceMin) || 0;
  if (!n?.offerLink || preco <= 0) return null;
  const desconto = Math.min(Math.max(Number(n.priceDiscountRate) || 0, 0), 99) / 100;
  return {
    id: `shp-${n.itemId}`, nome: String(n.productName || "").slice(0, 100), preco,
    original: Math.round((preco / (1 - desconto)) * 100) / 100, desconto,
    nota: Number(n.ratingStar) || 0, url: n.productLink || "", link: n.offerLink, imagem: n.imageUrl || "", loja: "Shopee",
  };
}

export async function buscarShopee(env, orcamento, termo) {
  if (!configurada(env)) return [];
  const d = await consultar(env, orcamento,
    `{ productOfferV2(keyword: ${JSON.stringify(String(termo))}, limit: 30, sortType: 2) { nodes { ${CAMPOS} } } }`);
  return (d.productOfferV2?.nodes || []).map(normalizar)
    .filter((p) => p && p.desconto >= 0.1 && p.desconto <= 0.85 && (!p.nota || p.nota >= 4.25));
}

/** Produto pelo código do item; null se não está à venda no programa. */
export async function detalharShopee(env, orcamento, item) {
  if (!configurada(env) || !/^\d{1,20}$/.test(item)) return null;
  const d = await consultar(env, orcamento, `{ productOfferV2(itemId: ${item}, limit: 1) { nodes { ${CAMPOS} } } }`);
  return normalizar((d.productOfferV2?.nodes || []).find((n) => String(n.itemId) === item));
}

/** Link de afiliado de qualquer página da Shopee, com sub-IDs (só letras e números). */
export async function linkShopee(env, orcamento, url, subids) {
  if (!configurada(env)) return "";
  const d = await consultar(env, orcamento, `mutation { generateShortLink(input: { originUrl: ${JSON.stringify(url)}, ` +
    `subIds: ${JSON.stringify(subids)} }) { shortLink } }`);
  return d.generateShortLink?.shortLink || "";
}
