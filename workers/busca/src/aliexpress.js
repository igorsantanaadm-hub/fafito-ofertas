// AliExpress: busca de produtos pela API de afiliados (mesma lógica de
// src/aliexpress_fetch.py dos canais, adaptada ao Worker).
//
// Uma chamada por busca, e cada produto já vem com o link de afiliado
// (promotion_link): não gasta chamadas com loja, página e encurtador como a Lomadee.
// Sem as 3 chaves (ALIEXPRESS_APP_KEY, ALIEXPRESS_APP_SECRET, ALIEXPRESS_TRACKING_ID)
// a busca do AliExpress é pulada e o bot segue só com a Lomadee.

import { chamar } from "./lomadee.js";

const API = "https://api-sg.aliexpress.com/sync";
const DESCONTO_MINIMO = 0.10;
const DESCONTO_MAXIMO_CONFIAVEL = 0.85; // "preço de" inflado
const APROVACAO_MINIMA = 85;            // % de avaliações positivas (85% ≈ 4,25 estrelas)

export function configurado(env) {
  return Boolean(env.ALIEXPRESS_APP_KEY && env.ALIEXPRESS_APP_SECRET && env.ALIEXPRESS_TRACKING_ID);
}

// ------------------------------------------------------------------ MD5
// O gateway exige assinatura MD5 e o Web Crypto padrão não tem MD5.

function md5(texto) {
  const bytes = new TextEncoder().encode(texto);
  const n = (((bytes.length + 8) >>> 6) + 1) * 16;
  const x = new Array(n).fill(0);
  for (let i = 0; i < bytes.length; i++) x[i >> 2] |= bytes[i] << ((i % 4) * 8);
  x[bytes.length >> 2] |= 0x80 << ((bytes.length % 4) * 8);
  x[n - 2] = bytes.length * 8;

  const S = [7, 12, 17, 22, 5, 9, 14, 20, 4, 11, 16, 23, 6, 10, 15, 21];
  const K = Array.from({ length: 64 }, (_, i) => Math.floor(Math.abs(Math.sin(i + 1)) * 2 ** 32) | 0);
  let [a0, b0, c0, d0] = [0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476];
  for (let bloco = 0; bloco < n; bloco += 16) {
    let [a, b, c, d] = [a0, b0, c0, d0];
    for (let i = 0; i < 64; i++) {
      let f, g;
      if (i < 16) { f = (b & c) | (~b & d); g = i; }
      else if (i < 32) { f = (d & b) | (~d & c); g = (5 * i + 1) % 16; }
      else if (i < 48) { f = b ^ c ^ d; g = (3 * i + 5) % 16; }
      else { f = c ^ (b | ~d); g = (7 * i) % 16; }
      const s = S[(i >> 4) * 4 + (i % 4)];
      const soma = (a + f + K[i] + x[bloco + g]) | 0;
      [a, d, c] = [d, c, b];
      b = (b + ((soma << s) | (soma >>> (32 - s)))) | 0;
    }
    a0 = (a0 + a) | 0; b0 = (b0 + b) | 0; c0 = (c0 + c) | 0; d0 = (d0 + d) | 0;
  }
  return [a0, b0, c0, d0]
    .map((v) => Array.from({ length: 4 }, (_, k) => ((v >>> (k * 8)) & 0xff).toString(16).padStart(2, "0")).join(""))
    .join("");
}

/** Assinatura do gateway: MD5(secret + chaves ordenadas com valores + secret), maiúsculas. */
export function assinar(secret, params) {
  const corpo = Object.keys(params).sort().map((k) => k + params[k]).join("");
  return md5(secret + corpo + secret).toUpperCase();
}

export { md5 };

// ------------------------------------------------------------------ busca

function num(valor) {
  const n = parseFloat(String(valor ?? "").replace("%", "").replace(",", "."));
  return Number.isFinite(n) ? n : 0;
}

/** Item da API → produto no formato do bot (já com link), ou null se não serve. */
export function normalizarItem(item) {
  const link = item.promotion_link;
  const preco = num(item.target_sale_price || item.sale_price);
  const original = num(item.target_original_price || item.original_price) || preco;
  if (!link || preco <= 0) return null;
  const desconto = original > preco ? (original - preco) / original : 0;
  if (desconto < DESCONTO_MINIMO || desconto > DESCONTO_MAXIMO_CONFIAVEL) return null;
  const aprovacao = num(item.evaluate_rate);
  if (aprovacao && aprovacao < APROVACAO_MINIMA) return null; // produto mal avaliado
  return {
    id: `ali-${item.product_id}`,
    nome: String(item.product_title || "").slice(0, 100),
    preco,
    original,
    desconto: Math.round(desconto * 10000) / 10000,
    url: item.product_detail_url || link,
    link,
    loja: "AliExpress",
  };
}

/** Busca o termo no AliExpress (50 mais vendidos, envio para o Brasil, em reais). */
export async function buscarAliExpress(env, orcamento, termo) {
  if (!configurado(env)) return [];
  const sistema = {
    app_key: env.ALIEXPRESS_APP_KEY,
    method: "aliexpress.affiliate.product.query",
    v: "2.0",
    format: "json",
    sign_method: "md5",
    timestamp: String(Date.now()),
  };
  const params = {
    keywords: termo, page_no: "1", page_size: "50", sort: "LAST_VOLUME_DESC",
    ship_to_country: "BR", target_currency: "BRL", target_language: "PT",
    tracking_id: env.ALIEXPRESS_TRACKING_ID,
  };
  sistema.sign = assinar(env.ALIEXPRESS_APP_SECRET, { ...sistema, ...params });
  const resp = await chamar(orcamento, `${API}?${new URLSearchParams(sistema)}`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams(params).toString(),
  });
  if (!resp.ok) throw new Error(`AliExpress respondeu ${resp.status}`);
  const corpo = await resp.json();
  if (corpo.error_response) {
    const e = corpo.error_response;
    throw new Error(`AliExpress: ${e.code} ${e.msg || ""} ${e.sub_msg || ""}`.trim());
  }
  const resultado = corpo.aliexpress_affiliate_product_query_response?.resp_result || {};
  if (String(resultado.resp_code ?? "200") !== "200") throw new Error(`AliExpress: ${resultado.resp_code} ${resultado.resp_msg}`);
  let itens = resultado.result?.products?.product || [];
  if (!Array.isArray(itens)) itens = [itens];
  return itens.map(normalizarItem).filter(Boolean);
}
