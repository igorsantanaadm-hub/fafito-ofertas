// Testes da página "link na bio" com KV falso.

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";
import { limparEntrada, juntar, paginaBio, HORAS_BIO } from "../src/bio.js";

function kvFalso() {
  const m = new Map();
  return {
    m,
    async put(k, v, op) { m.set(k, { v, ttl: op?.expirationTtl }); },
    async get(k, op) { const x = m.get(k); return x ? (op?.type === "json" ? JSON.parse(x.v) : x.v) : null; },
    async list({ prefix }) { return { keys: [...m.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })) }; },
  };
}

let env;
beforeEach(() => { env = { MIDIA: kvFalso(), WEBHOOK_SECRET: "s" }; });
const chamar = (metodo, caminho, corpo, cab = {}) =>
  worker.fetch(new Request("https://w.dev" + caminho, { method: metodo, headers: cab, body: corpo }), env, { waitUntil() {} });

const agora = new Date().toISOString();
const oferta = (id, extra = {}) => ({
  id, nome: `Produto ${id}`, preco: 99.9, original: 199.9, link: `https://lmd.ee/${id}?mdasc=bio-pet`,
  imagem: "https://img.exemplo/x.jpg", loja: "Petz", postado_em: agora, ...extra,
});

test("guarda com o segredo e mostra a página", async () => {
  const corpo = JSON.stringify({ canal: "pet", nome_canal: "Pet", link_canal: "https://t.me/fafitopet", ofertas: [oferta("a1")] });
  assert.equal((await chamar("POST", "/bio", corpo)).status, 403);
  const r = await chamar("POST", "/bio", corpo, { "X-Fafito-Secret": "s", "Content-Type": "application/json" });
  assert.equal(r.status, 200);
  assert.equal(env.MIDIA.m.get("bio:pet").ttl, 3 * 24 * 3600);

  const pagina = await chamar("GET", "/bio");
  assert.equal(pagina.headers.get("Content-Type"), "text/html; charset=utf-8");
  const html = await pagina.text();
  assert.match(html, /Produto a1/);
  assert.match(html, /R\$ 99,90/);
  assert.match(html, /-50%/);
  assert.match(html, /href="https:\/\/lmd\.ee\/a1\?mdasc=bio-pet"/);
  assert.match(html, /rel="nofollow sponsored noopener"/);
  assert.doesNotMatch(html, /t\.me\/fafitopet/); // só o canal principal é divulgado
  assert.equal((html.match(/class="entrar" href="\/canal"/g) || []).length, 2);
});

test("escapa HTML e recusa link que não é https", () => {
  const d = limparEntrada({ canal: "pet", ofertas: [
    oferta("x", { nome: '<script>alert(1)</script>' }),
    oferta("y", { link: "javascript:alert(1)" }),
    oferta("z", { imagem: "http://inseguro/x.jpg" }),
  ] });
  assert.deepEqual(d.ofertas.map((o) => o.id), ["x", "z"]);
  assert.equal(d.ofertas[1].imagem, "");
  const html = paginaBio([d]);
  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /&lt;script&gt;/);
});

test("canal inválido ou sem lista: recusa", () => {
  assert.equal(limparEntrada({ canal: "../x", ofertas: [] }), null);
  assert.equal(limparEntrada({ canal: "pet" }), null);
  assert.equal(limparEntrada({ canal: "pet", link_canal: "https://malicioso.com", ofertas: [] }).link_canal, "");
});

test("junta canais, mais novas primeiro, sem repetir e sem as velhas", () => {
  const t = Date.parse("2026-12-08T12:00:00Z");
  const h = (horas) => new Date(t - horas * 3600 * 1000).toISOString();
  const lista = juntar([
    { canal: "pet", nome_canal: "Pet", ofertas: [oferta("a", { postado_em: h(5) }), oferta("velha", { postado_em: h(HORAS_BIO + 1) })] },
    { canal: "casa", nome_canal: "Casa", ofertas: [oferta("b", { postado_em: h(1) }), oferta("a", { postado_em: h(2) })] },
  ], t);
  assert.deepEqual(lista.map((o) => o.id), ["b", "a"]);
});

test("filtro por canal", () => {
  const canais = [
    { canal: "pet", nome_canal: "Pet", ofertas: [oferta("p1")] },
    { canal: "casa", nome_canal: "Casa", ofertas: [oferta("c1")] },
  ];
  const html = paginaBio(canais, "casa");
  assert.match(html, /Produto c1/);
  assert.doesNotMatch(html, /Produto p1/);
  assert.match(html, /class="chip ativo" href="\/bio\?canal=casa"/);
});

test("arte de story em jpg pelo /midia", async () => {
  const r = await chamar("PUT", "/midia/story-pet-1.jpg", new Uint8Array(10), { "X-Fafito-Secret": "s" });
  assert.equal(r.status, 200);
});

test("página nova: mascote, contador, NOVO e desconto inflado escondido", async () => {
  const agora = Date.parse("2026-12-08T12:00:00Z");
  const h = (horas) => new Date(agora - horas * 3600 * 1000).toISOString();
  const canais = [{ canal: "casa", nome_canal: "Casa", ofertas: [
    oferta("n1", { postado_em: h(1) }),
    oferta("v1", { postado_em: h(10), preco: 10, original: 100 }), // -90%: referência inflada
  ] }];
  const html = paginaBio(canais, "", agora);
  assert.match(html, /src="\/bio\/fafito\.webp"/);
  assert.match(html, /2 achados nas últimas 48 h/);
  assert.equal((html.match(/class="novo"/g) || []).length, 1);
  assert.doesNotMatch(html, /-90%/);
  assert.match(html, /-50%/);
  const r = await worker.fetch(new Request("https://w/bio/fafito.webp"), env, { waitUntil() {} });
  assert.equal(r.headers.get("Content-Type"), "image/webp");
  assert.ok((await r.arrayBuffer()).byteLength > 1000);
});
