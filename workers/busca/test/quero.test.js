// Testes do "Comenta QUERO" (quero.js): números dos posts, assinatura do webhook da Meta,
// resposta privada a comentário, "POST 123" no direct e repetição de eventos.

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import { createHmac } from "node:crypto";

import worker from "../src/index.js";
import { tratarMeta, textoLinks, receberWebhook, buscarComentarios } from "../src/quero.js";

function d1Falso() {
  const db = new DatabaseSync(":memory:");
  db.exec(readFileSync(new URL("../schema.sql", import.meta.url), "utf8"));
  return {
    raw: db,
    prepare(sql) {
      let args = [];
      const st = {
        bind(...a) { args = a.map((v) => (typeof v === "boolean" ? Number(v) : v)); return st; },
        async first() { return db.prepare(sql).get(...args) ?? null; },
        async all() { return { results: db.prepare(sql).all(...args) }; },
        async run() { const r = db.prepare(sql).run(...args); return { meta: { last_row_id: Number(r.lastInsertRowid) } }; },
      };
      return st;
    },
  };
}

const IG = "17841400000000001";
const PAGINA = "100000000000002";
let env, chamadas, legendas, pendentes;
const ctx = { waitUntil(p) { pendentes.push(p); } };

beforeEach(() => {
  chamadas = [];
  legendas = {};
  pendentes = [];
  globalThis.fetch = async (url, op = {}) => {
    url = String(url);
    if (!url.startsWith("https://graph.facebook.com/v23.0/")) throw new Error("URL inesperada: " + url);
    const caminho = url.slice("https://graph.facebook.com/v23.0/".length).split("?")[0];
    const metodo = op.method || "GET";
    chamadas.push({ metodo, caminho, corpo: op.body ? JSON.parse(op.body) : null });
    if (metodo === "GET") return Response.json(legendas[caminho] || {});
    return Response.json({ id: "ok" });
  };
  env = { DB: d1Falso(), WEBHOOK_SECRET: "s", META_TOKEN: "tk", META_APP_SECRET: "app", META_VERIFY_TOKEN: "verifica" };
});

async function registrar(links, cabecalho = { "X-Fafito-Secret": "s" }) {
  const r = await worker.fetch(new Request("https://w/posts", {
    method: "POST", headers: cabecalho, body: JSON.stringify({ tipo: "video", titulo: "Air fryer", links }),
  }), env, ctx);
  return { status: r.status, corpo: r.status === 200 ? await r.json() : null };
}

function comentarioIG(id, texto, midia, autor = "999") {
  return { object: "instagram", entry: [{ id: IG, time: 1, changes: [{ field: "comments", value: {
    id, text: texto, from: { id: autor, username: "fulano" }, media: { id: midia, media_product_type: "REELS" } } }] }] };
}

test("POST /posts numera e exige o segredo", async () => {
  assert.equal((await registrar([{ nome: "x", link: "https://a.co/1" }], {})).status, 403);
  const a = await registrar([{ nome: "Air fryer", link: "https://a.co/1" }]);
  const b = await registrar([{ nome: "Fone", link: "https://a.co/2" }]);
  assert.equal(a.status, 200);
  assert.equal(b.corpo.numero, a.corpo.numero + 1);
  assert.equal((await registrar([{ nome: "sem https", link: "http://x" }])).status, 400);
});

test("comentário com QUERO recebe o link no direct (uma vez) + resposta pública", async () => {
  const { corpo } = await registrar([{ nome: "Air fryer", link: "https://a.co/1" }]);
  await worker.fetch(new Request(`https://w/posts/${corpo.numero}/midia`, {
    method: "POST", headers: { "X-Fafito-Secret": "s" }, body: JSON.stringify({ ig: "M1", fb: "V1" }),
  }), env, ctx);
  await tratarMeta(comentarioIG("C1", "Quero!! 😍", "M1"), env);
  const dm = chamadas.find((c) => c.caminho === `${IG}/messages`);
  assert.deepEqual(dm.corpo.recipient, { comment_id: "C1" });
  assert.match(dm.corpo.message.text, /POST \d+/);
  assert.match(dm.corpo.message.text, /https:\/\/a\.co\/1/);
  assert.match(dm.corpo.message.text, /#publi · link de afiliado/);
  assert.ok(chamadas.some((c) => c.caminho === "C1/replies" && c.corpo.message));
  // a Meta reenvia o mesmo evento: não responde de novo
  chamadas = [];
  await tratarMeta(comentarioIG("C1", "Quero!! 😍", "M1"), env);
  assert.equal(chamadas.length, 0);
});

test("sem QUERO, do próprio perfil ou de post desconhecido: nada", async () => {
  await registrar([{ nome: "x", link: "https://a.co/1" }]);
  await tratarMeta(comentarioIG("C2", "que lindo", "M1"), env);
  await tratarMeta(comentarioIG("C3", "quero", "M1", IG), env);
  await tratarMeta(comentarioIG("C4", "queroo", "MX"), env); // mídia sem POST na legenda
  assert.ok(!chamadas.some((c) => c.metodo === "POST"));
  assert.ok(!/\bquero\b/i.test("conquero")); // palavra inteira
});

test("mídia ainda não ligada: acha o número pela legenda", async () => {
  const { corpo } = await registrar([{ nome: "Fone", link: "https://a.co/9" }]);
  legendas["M7"] = { caption: `Comenta "QUERO" que te mando o link no direct 🧡\n...\nPOST ${corpo.numero}` };
  await tratarMeta(comentarioIG("C5", "QUERO", "M7"), env);
  const dm = chamadas.find((c) => c.caminho === `${IG}/messages`);
  assert.match(dm.corpo.message.text, /https:\/\/a\.co\/9/);
});

test("Facebook: comentário no feed responde pela Página", async () => {
  const { corpo } = await registrar([{ nome: "Air fryer", link: "https://a.co/1" }]);
  legendas[`${PAGINA}_55`] = { message: `blá\nPOST ${corpo.numero}` };
  await tratarMeta({ object: "page", entry: [{ id: PAGINA, changes: [{ field: "feed", value: {
    item: "comment", verb: "add", comment_id: "55_1", post_id: `${PAGINA}_55`, message: "quero", from: { id: "7" } } }] }] }, env);
  assert.ok(chamadas.some((c) => c.caminho === `${PAGINA}/messages` && c.corpo.recipient.comment_id === "55_1"));
  assert.ok(chamadas.some((c) => c.caminho === "55_1/comments"));
});

test("direct com POST 123 recebe os links; eco e número desconhecido não", async () => {
  const { corpo } = await registrar([{ nome: "A", link: "https://a.co/1" }, { nome: "B", link: "https://a.co/2" }]);
  const msg = (texto, extra = {}) => ({ object: "instagram", entry: [{ id: IG, messaging: [{
    sender: { id: "u1" }, recipient: { id: IG }, timestamp: 5, message: { mid: "mid-" + texto, text: texto, ...extra } }] }] });
  await tratarMeta(msg(`oi, post ${corpo.numero}`), env);
  const dm = chamadas.find((c) => c.caminho === `${IG}/messages`);
  assert.deepEqual(dm.corpo.recipient, { id: "u1" });
  assert.match(dm.corpo.message.text, /1\. A: https:\/\/a\.co\/1/);
  assert.match(dm.corpo.message.text, /2\. B: https:\/\/a\.co\/2/);
  chamadas = [];
  await tratarMeta(msg("POST 99999"), env);
  await tratarMeta(msg(`POST ${corpo.numero}`, { is_echo: true }), env);
  assert.equal(chamadas.length, 0);
});

test("webhook: verificação GET e assinatura do POST", async () => {
  const ok = await worker.fetch(new Request("https://w/meta?hub.mode=subscribe&hub.verify_token=verifica&hub.challenge=123"), env, ctx);
  assert.equal(await ok.text(), "123");
  const ruim = await worker.fetch(new Request("https://w/meta?hub.mode=subscribe&hub.verify_token=x&hub.challenge=1"), env, ctx);
  assert.equal(ruim.status, 403);

  const { corpo } = await registrar([{ nome: "x", link: "https://a.co/1" }]);
  await env.DB.prepare("UPDATE posts SET ig = 'M1' WHERE numero = ?").bind(corpo.numero).run();
  const json = JSON.stringify(comentarioIG("C9", "quero", "M1"));
  const falsa = await worker.fetch(new Request("https://w/meta", {
    method: "POST", headers: { "X-Hub-Signature-256": "sha256=" + "0".repeat(64) }, body: json }), env, ctx);
  assert.equal(falsa.status, 403);
  const assinatura = createHmac("sha256", "app").update(json).digest("hex");
  const certa = await worker.fetch(new Request("https://w/meta", {
    method: "POST", headers: { "X-Hub-Signature-256": "sha256=" + assinatura }, body: json }), env, ctx);
  assert.equal(certa.status, 200);
  await Promise.all(pendentes);
  assert.ok(chamadas.some((c) => c.caminho === `${IG}/messages`));
});

test("sem segredos da Meta, /meta fica desligado", async () => {
  delete env.META_APP_SECRET;
  const r = await worker.fetch(new Request("https://w/meta", { method: "POST", body: "{}" }), env, ctx);
  assert.equal(r.status, 503);
});

test("texto do direct cabe no limite com muitos links", () => {
  const links = Array.from({ length: 12 }, (_, i) => ({ nome: "Produto com nome bem comprido " + i, link: "https://fafito.workers.dev/ir/abcdefgh" + i }));
  const t = textoLinks({ numero: 7, links: JSON.stringify(links) });
  assert.ok(t.length <= 1000, String(t.length));
  assert.match(t, /#publi · link de afiliado$/);
});

test("páginas da Meta: privacidade e exclusão de dados", async () => {
  for (const [caminho, texto] of [["/privacidade", /Política de privacidade/], ["/exclusao-de-dados", /EXCLUIR/]]) {
    const r = await worker.fetch(new Request("https://w" + caminho), env, ctx);
    assert.equal(r.status, 200);
    assert.equal(r.headers.get("Content-Type"), "text/html; charset=utf-8");
    assert.match(await r.text(), texto);
  }
});

test("respostas com mais de 90 dias são apagadas", async () => {
  await env.DB.prepare("INSERT INTO respostas (id, numero, criado) VALUES ('velha', 1, ?), ('nova', 1, ?)")
    .bind(Date.now() - 91 * 24 * 3600 * 1000, Date.now()).run();
  await tratarMeta({ object: "instagram", entry: [] }, env);
  assert.deepEqual(env.DB.raw.prepare("SELECT id FROM respostas").all().map((r) => r.id), ["nova"]);
});

test("diário do webhook: anota a chegada e a assinatura inválida, sem texto do comentário", async () => {
  const kv = new Map();
  const midia = { get: async (k) => kv.get(k) ?? null, put: async (k, v) => { kv.set(k, v); } };
  const esperas = [];
  const ctx = { waitUntil: (p) => esperas.push(p) };
  const e = { ...env, MIDIA: midia };
  const ruim = new Request("https://x/meta", { method: "POST", body: "{}", headers: { "X-Hub-Signature-256": "sha256=00" } });
  assert.equal((await receberWebhook(ruim, e, ctx)).status, 403);
  await Promise.all(esperas.splice(0));
  const corpo = JSON.stringify({ object: "instagram", entry: [{ id: "1", changes: [{ field: "comments", value: { text: "quero segredo" } }] }] });
  const ok = new Request("https://x/meta", { method: "POST", body: corpo, headers: { "X-Hub-Signature-256": "sha256=" + await assinar("app", corpo) } });
  assert.equal((await receberWebhook(ok, e, ctx)).status, 200);
  await Promise.all(esperas.splice(0));
  const diario = JSON.parse(kv.get("meta:diario"));
  assert.ok(diario.some((r) => r.resultado === "assinatura inválida"));
  const recebido = diario.find((r) => r.resultado === "recebido");
  assert.deepEqual([recebido.objeto, recebido.campos], ["instagram", ["comments"]]);
  assert.ok(!kv.get("meta:diario").includes("segredo"));
});

function assinar(segredo, corpo) {
  return createHmac("sha256", segredo).update(corpo).digest("hex");
}

const PASSADO = (horas) => new Date(Date.now() - horas * 3600 * 1000).toISOString();

async function cenarioBusca(comentarios, contados = comentarios.length) {
  const { corpo } = await registrar([{ nome: "Air fryer", link: "https://a.co/1" }]);
  await env.DB.prepare("UPDATE posts SET ig = 'M1' WHERE numero = ?").bind(corpo.numero).run();
  const kv = new Map();
  env.MIDIA = { get: async (k) => kv.get(k) ?? null, put: async (k, v) => { kv.set(k, v); } };
  legendas.me = { instagram_business_account: { id: IG } };
  legendas[`${IG}/media`] = { data: [{ id: "M1", comments_count: contados, comments: { data: comentarios } }] };
  return kv;
}

test("busca: responde o QUERO novo uma vez, ignora o antigo, o próprio perfil e o resto", async () => {
  const kv = await cenarioBusca([
    { id: "N1", text: "quero!", timestamp: PASSADO(1), from: { id: "u1" } },
    { id: "N2", text: "quero", timestamp: PASSADO(8 * 24), from: { id: "u2" } },
    { id: "N3", text: "lindo", timestamp: PASSADO(1), from: { id: "u3" } },
    { id: "N4", text: "quero", timestamp: PASSADO(1), from: { id: IG } },
  ]);
  await buscarComentarios(env);
  assert.deepEqual(chamadas.filter((c) => c.caminho === `${IG}/messages`).map((c) => c.corpo.recipient.comment_id), ["N1"]);
  assert.ok(chamadas.some((c) => c.caminho === "N1/replies"));
  chamadas = [];
  await buscarComentarios(env);
  assert.ok(!chamadas.some((c) => c.metodo === "POST"));
  assert.ok(!chamadas.some((c) => c.caminho === "me")); // o id do Instagram fica guardado
  assert.ok(!kv.get("meta:busca").includes("u1"));
});

test("busca: mostra quando a Meta conta comentários que não deixa ler", async () => {
  const kv = await cenarioBusca([], 1);
  await buscarComentarios(env);
  const r = JSON.parse(kv.get("meta:busca"));
  assert.deepEqual([r.ok, r.contados, r.visiveis], [true, 1, 0]);
});

test("busca: no máximo 6 respostas por vez, o resto na próxima", async () => {
  await cenarioBusca(Array.from({ length: 8 }, (_, i) => ({ id: "L" + i, text: "quero", timestamp: PASSADO(1), from: { id: "u" + i } })));
  assert.equal((await buscarComentarios(env)).respondidos, 6);
  assert.equal((await buscarComentarios(env)).respondidos, 2);
});

test("direct recusado: tenta pela Página e, sem direct, não promete em público", async () => {
  await cenarioBusca([{ id: "R1", text: "quero", timestamp: PASSADO(1), from: { id: "u1" } }]);
  const normal = globalThis.fetch;
  globalThis.fetch = async (url, op = {}) => {
    const r = await normal(url, op);
    return String(url).includes("/messages") ? Response.json({ error: { message: "sem permissão" } }, { status: 400 }) : r;
  };
  await buscarComentarios(env);
  assert.ok(chamadas.some((c) => c.caminho === "me/messages"));
  assert.ok(!chamadas.some((c) => c.caminho === "R1/replies"));
});

test("link enorme (AliExpress) vai curto no direct e /p/ leva ao certo; Amazon vai direto", async () => {
  const longo = "https://s.click.aliexpress.com/s/" + "a".repeat(1030);
  const amz = "https://www.amazon.com.br/dp/B0ABCDEF12?tag=fafito-20&x=" + "b".repeat(200);
  const base = "https://w.dev";
  const post = { numero: 31, links: JSON.stringify([{ nome: "Fone", link: longo }]) };
  assert.match(textoLinks(post, base), /https:\/\/w\.dev\/p\/31\/1/);
  assert.ok(textoLinks({ ...post, links: JSON.stringify([{ nome: "Fone", link: amz }]) }, base).includes(amz));
  // 20 links longos: cabem os que der e o resto vai na página
  const muitos = textoLinks({ numero: 9, links: JSON.stringify(Array(20).fill({ nome: "Produto de nome comprido para encher", link: longo })) }, base);
  assert.ok(muitos.length <= 950);
  assert.match(muitos, /\/p\/9\/1\n[\s\S]*bio\?post=9/);
  // nunca sai mensagem sem link, nem sem o endereço configurado… que o wrangler.toml sempre tem
  const { readFileSync } = await import("node:fs");
  assert.match(readFileSync(new URL("../wrangler.toml", import.meta.url), "utf8"), /^ENDERECO = "https:\/\/[^"]+[^/"]"$/m);
  const worker = (await import("../src/index.js")).default;
  const e = { DB: { prepare: () => ({ bind: (n) => ({ first: async () => (n === 31 ? post : null) }) }) } };
  const ir = (c) => worker.fetch(new Request(base + c), e, { waitUntil() {} });
  assert.equal((await ir("/p/31/1")).headers.get("Location"), longo);
  assert.equal((await ir("/p/31/2")).status, 404);
  assert.equal((await ir("/p/99/1")).status, 404);
});
