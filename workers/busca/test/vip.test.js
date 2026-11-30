// Testes dos Pedidos VIP com D1 falso (SQLite do Node) e Telegram simulado.

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";

import { lerPedido, AVISOS_POR_DIA } from "../src/vip.js";
import worker, { tratar } from "../src/index.js";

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

let env, enviados, bloqueado;
beforeEach(() => {
  enviados = [];
  bloqueado = new Set();
  globalThis.fetch = async (url, op = {}) => {
    url = String(url);
    if (!url.startsWith("https://api.telegram.org/")) throw new Error("URL inesperada: " + url);
    const corpo = JSON.parse(op.body);
    enviados.push({ metodo: url.split("/").pop(), corpo });
    if (bloqueado.has(corpo.chat_id)) {
      return Response.json({ ok: false, error_code: 403, description: "Forbidden: bot was blocked by the user" });
    }
    return Response.json({ ok: true, result: { message_id: enviados.length } });
  };
  env = { DB: d1Falso(), BUSCA_BOT_TOKEN: "t", WEBHOOK_SECRET: "s" };
});

const msg = (texto, id = 42) => ({ message: { text: texto, chat: { id, type: "private" }, from: { id } } });
const postarVip = (ofertas, segredo = "s") => worker.fetch(
  new Request("https://w.dev/vip", { method: "POST", headers: { "X-Fafito-Secret": segredo }, body: JSON.stringify({ ofertas }) }),
  env, { waitUntil() {} });
const oferta = (id, nome, preco, original = preco * 1.5) => ({
  id, nome, preco, original, link: `https://lmd.ee/${id}`, loja: "Loja", canal_nome: "Fafito Casa", canal_link: "https://t.me/fafitocasa",
});

test("lerPedido separa o termo e o preço máximo", () => {
  assert.deepEqual(lerPedido("/avisar air fryer até 300"), { termo: "air fryer", precoMax: 300 });
  assert.deepEqual(lerPedido("/avisar fone jbl ate R$ 1.299,90"), { termo: "fone jbl", precoMax: 1299.9 });
  assert.deepEqual(lerPedido("/avisar ração golden"), { termo: "ração golden", precoMax: null });
  assert.deepEqual(lerPedido("/avisar tv 50 polegadas abaixo de 2000 reais"), { termo: "tv 50 polegadas", precoMax: 2000 });
});

test("pedido, aviso só do que combina e do preço, e sem repetir", async () => {
  await tratar(msg("/avisar air fryer até 300"), env);
  assert.match(enviados.at(-1).corpo.text, /Combinado/);

  const r = await (await postarVip([
    oferta("a1", "Fritadeira Air Fryer Mondial 4L", 279.9),
    oferta("a2", "Air Fryer Philips Walita 6L", 599),       // acima do preço
    oferta("a3", "Liquidificador Mondial", 99),             // não combina
  ])).json();
  assert.deepEqual(r, { pedidos: 1, enviados: 1 });
  const aviso = enviados.at(-1).corpo;
  assert.equal(aviso.chat_id, 42);
  assert.match(aviso.text, /Air Fryer Mondial/);
  assert.match(aviso.text, /t\.me\/fafitocasa/);

  // o mesmo produto de novo (repost do geral) não avisa outra vez
  const r2 = await (await postarVip([oferta("a1", "Fritadeira Air Fryer Mondial 4L", 279.9)])).json();
  assert.equal(r2.enviados, 0);
});

test("segredo errado é recusado", async () => {
  const resp = await postarVip([oferta("a1", "Air Fryer", 100)], "errado");
  assert.equal(resp.status, 403);
});

test("limite de pedidos, /pedidos e cancelar pelo botão", async () => {
  for (const t of ["a", "b", "c", "d", "e"].map((x) => `/avisar produto ${x}x`)) await tratar(msg(t), env);
  await tratar(msg("/avisar mais um"), env);
  assert.match(enviados.at(-1).corpo.text, /já tem 5 pedidos/);

  await tratar(msg("/pedidos"), env);
  const botoes = enviados.at(-1).corpo.reply_markup.inline_keyboard;
  assert.equal(botoes.length, 5);
  await tratar({ callback_query: { id: "1", data: botoes[0][0].callback_data, from: { id: 42 }, message: { chat: { id: 42 }, message_id: 9 } } }, env);
  assert.equal(enviados.at(-1).corpo.reply_markup.inline_keyboard.length, 4);
});

test("no máximo AVISOS_POR_DIA avisos por pessoa", async () => {
  await tratar(msg("/avisar fone"), env);
  const ofertas = Array.from({ length: AVISOS_POR_DIA + 3 }, (_, i) => oferta(`f${i}`, `Fone Bluetooth ${i}`, 50));
  const r = await (await postarVip(ofertas)).json();
  assert.equal(r.enviados, AVISOS_POR_DIA);
});

test("quem bloqueou o bot tem os pedidos desligados", async () => {
  await tratar(msg("/avisar fone", 7), env);
  bloqueado.add(7);
  await postarVip([oferta("f1", "Fone JBL", 99)]);
  const linha = env.DB.raw.prepare("SELECT ativo FROM pedidos WHERE user_id = 7").get();
  assert.equal(linha.ativo, 0);
});

test("busca sem resultado oferece o botão de aviso, que vira pedido", async () => {
  // a busca chama a Lomadee: devolve vazio
  const fetchTg = globalThis.fetch;
  globalThis.fetch = async (url, op) => (String(url).startsWith("https://api.lomadee.com.br")
    ? Response.json({ data: [] }) : fetchTg(url, op));
  env.LOMADEE_API_KEY = "k";
  await tratar(msg("cafeteira nespresso"), env);
  const botoes = enviados.at(-1).corpo.reply_markup?.inline_keyboard;
  assert.ok(botoes?.[0]?.[0]?.callback_data?.startsWith("v:"));
  await tratar({ callback_query: { id: "1", data: botoes[0][0].callback_data, from: { id: 42 }, message: { chat: { id: 42 }, message_id: 9 } } }, env);
  assert.match(enviados.at(-1).corpo.text, /cafeteira nespresso/);
});
