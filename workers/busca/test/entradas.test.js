// Testes das entradas no canal principal, com D1 falso (SQLite do Node) e Telegram simulado.

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import worker, { tratar } from "../src/index.js";

function d1Falso() {
  const db = new DatabaseSync(":memory:");
  db.exec(readFileSync(new URL("../schema.sql", import.meta.url), "utf8"));
  return {
    raw: db,
    prepare(sql) {
      let args = [];
      const st = {
        bind(...a) { args = a; return st; },
        async first() { return db.prepare(sql).get(...args) ?? null; },
        async all() { return { results: db.prepare(sql).all(...args) }; },
        async run() { db.prepare(sql).run(...args); return {}; },
      };
      return st;
    },
  };
}

const CANAL = "-1004316191192";
let env, chamadas, recusar, esperas;
beforeEach(() => {
  chamadas = [];
  recusar = false;
  esperas = [];
  globalThis.fetch = async (url, op = {}) => {
    const metodo = String(url).split("/").pop();
    const corpo = JSON.parse(op.body);
    chamadas.push({ metodo, corpo });
    if (recusar) return Response.json({ ok: false, error_code: 400, description: "not enough rights" });
    if (metodo === "createChatInviteLink") return Response.json({ ok: true, result: { invite_link: `https://t.me/+${corpo.name}` } });
    return Response.json({ ok: true, result: { message_id: 1 } });
  };
  env = {
    DB: d1Falso(), BUSCA_BOT_TOKEN: "t", WEBHOOK_SECRET: "s", DONO_TELEGRAM_ID: "42",
    CANAL_PRINCIPAL_ID: CANAL, CANAL_PRINCIPAL_LINK: "https://t.me/fafitoofertas",
    MIDIA: { async list() { return { keys: [{ name: "bio:pet" }] }; }, async get() {
      return { canal: "pet", nome_canal: "Pet", ofertas: [{ id: "a", nome: "Ração", preco: 10, original: 0, link: "https://l/a", postado_em: new Date().toISOString() }] };
    } },
  };
});

const abrir = async (caminho, agente = "Mozilla/5.0 (iPhone)") => {
  const r = await worker.fetch(new Request("https://w.dev" + caminho, { headers: { "User-Agent": agente } }), env, { waitUntil: (p) => esperas.push(p) });
  await Promise.all(esperas.splice(0));
  return r;
};
const eventos = () => env.DB.raw.prepare("SELECT evento, origem FROM entradas ORDER BY id").all().map((e) => `${e.evento}:${e.origem}`);
const membro = (antes, agora, extra = {}) => ({ chat_member: {
  chat: { id: Number(CANAL) }, from: { id: 7 },
  old_chat_member: { status: antes, user: { id: 7 } }, new_chat_member: { status: agora, user: { id: 7 } }, ...extra } });

test("a /bio conta a visita e leva a origem no botão e nos filtros", async () => {
  const html = await (await abrir("/bio?o=tiktok")).text();
  assert.equal((html.match(/href="\/canal\?o=tiktok"/g) || []).length, 1);
  assert.match(html, /href="\/bio\?canal=pet&amp;o=tiktok"/);
  await abrir("/bio?canal=pet&o=tiktok");                   // filtro: não conta de novo
  await abrir("/bio?q=fone&o=tiktok");                      // busca também não
  await abrir("/bio?o=tiktok", "facebookexternalhit/1.1");  // robô de prévia
  await abrir('/bio?o="><script>');
  assert.deepEqual(eventos(), ["visita:tiktok", "visita:direto"]);
});

test("o botão cria um link por origem, uma vez só, e conta cada toque", async () => {
  for (let i = 0; i < 2; i++) {
    const r = await abrir("/canal?o=instagram");
    assert.equal(r.status, 302);
    assert.equal(r.headers.get("Location"), "https://t.me/+instagram");
    assert.equal(r.headers.get("Cache-Control"), "no-store");
  }
  assert.equal((await abrir("/canal")).headers.get("Location"), "https://t.me/+direto");
  assert.deepEqual(chamadas.map((c) => c.corpo), [{ chat_id: CANAL, name: "instagram" }, { chat_id: CANAL, name: "direto" }]);
  assert.deepEqual(eventos(), ["toque:instagram", "toque:instagram", "toque:direto"]);
});

test("Telegram recusou ou banco fora do ar: vai para o link público e não guarda o erro", async () => {
  recusar = true;
  assert.equal((await abrir("/canal?o=x")).headers.get("Location"), "https://t.me/fafitoofertas");
  recusar = false;
  assert.equal((await abrir("/canal?o=x")).headers.get("Location"), "https://t.me/+x");
  env.DB = { prepare() { throw new Error("fora do ar"); } };
  assert.equal((await abrir("/canal?o=x")).headers.get("Location"), "https://t.me/fafitoofertas");
  assert.equal((await abrir("/bio")).status, 200);
});

test("entradas e saídas: origem pelo link, só o canal principal, sem guardar a pessoa", async () => {
  await tratar(membro("left", "member", { invite_link: { name: "tiktok" } }), env);
  await tratar(membro("left", "member"), env);
  await tratar(membro("left", "member", { invite_link: { name: "outro" } }), env);
  await tratar(membro("member", "left"), env);
  await tratar(membro("member", "administrator"), env); // já estava
  await tratar(membro("left", "member", { chat: { id: -100 } }), env);
  await tratar(membro("left", "administrator", { new_chat_member: { status: "administrator", user: { id: 1, is_bot: true } } }), env);
  assert.deepEqual(eventos(), ["entrou:tiktok", "entrou:fora da página", "entrou:fora da página", "saiu:"]);
  assert.deepEqual(Object.keys(env.DB.raw.prepare("SELECT * FROM entradas").get()), ["id", "evento", "origem", "criado"]);
});

test("/entradas: só o dono, com 7 e 30 dias", async () => {
  const pedir = (id) => tratar({ message: { text: "/entradas", chat: { id, type: "private" }, from: { id } } }, env);
  await pedir(7);
  assert.match(chamadas.at(-1).corpo.text, /só do dono/);
  await abrir("/bio?o=tiktok");
  await abrir("/canal?o=tiktok");
  await tratar(membro("left", "member", { invite_link: { name: "tiktok" } }), env);
  env.DB.raw.prepare("INSERT INTO entradas (evento, origem, criado) VALUES ('saiu', '', ?)").run(Date.now() - 10 * 24 * 3600 * 1000);
  await pedir(42);
  const [sete, trinta] = chamadas.at(-1).corpo.text.split("Últimos 30 dias");
  assert.match(sete, /tiktok: 1 visitas → 1 toques → <b>1 entraram<\/b>/);
  assert.match(sete, /1 entraram, 0 saíram/);
  assert.match(trinta, /1 entraram, 1 saíram/);
});
