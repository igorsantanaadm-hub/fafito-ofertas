// Testes do /midia (vídeos com link público para o Buffer) com KV falso.

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";

function kvFalso() {
  const m = new Map();
  return {
    m,
    async put(k, v, op) { m.set(k, { v: v.slice(0), meta: op?.metadata, ttl: op?.expirationTtl }); },
    async getWithMetadata(k) { const x = m.get(k); return { value: x ? x.v : null, metadata: x?.meta ?? null }; },
  };
}

let env;
beforeEach(() => { env = { MIDIA: kvFalso(), WEBHOOK_SECRET: "s" }; });
const chamar = (metodo, caminho, corpo, cab = {}) =>
  worker.fetch(new Request("https://w.dev" + caminho, { method: metodo, headers: cab, body: corpo }), env, { waitUntil() {} });

test("guarda com o segredo e entrega o vídeo inteiro e por pedaço", async () => {
  const video = new Uint8Array(1000).map((_, i) => i % 256);
  const r = await (await chamar("PUT", "/midia/casa-lmd-1.mp4", video, { "X-Fafito-Secret": "s" })).json();
  assert.equal(r.url, "https://w.dev/midia/casa-lmd-1.mp4");
  assert.equal(env.MIDIA.m.get("casa-lmd-1.mp4").ttl, 7 * 24 * 3600);

  const inteiro = await chamar("GET", "/midia/casa-lmd-1.mp4");
  assert.equal(inteiro.headers.get("Content-Type"), "video/mp4");
  assert.equal((await inteiro.arrayBuffer()).byteLength, 1000);

  const pedaco = await chamar("GET", "/midia/casa-lmd-1.mp4", undefined, { Range: "bytes=10-19" });
  assert.equal(pedaco.status, 206);
  assert.equal(pedaco.headers.get("Content-Range"), "bytes 10-19/1000");
  assert.deepEqual([...new Uint8Array(await pedaco.arrayBuffer())], [10, 11, 12, 13, 14, 15, 16, 17, 18, 19]);
});

test("sem segredo, nome estranho ou inexistente: recusa", async () => {
  assert.equal((await chamar("PUT", "/midia/a.mp4", new Uint8Array(5))).status, 403);
  assert.equal((await chamar("PUT", "/midia/..%2Fx.mp4", new Uint8Array(5), { "X-Fafito-Secret": "s" })).status, 400);
  assert.equal((await chamar("PUT", "/midia/a.exe", new Uint8Array(5), { "X-Fafito-Secret": "s" })).status, 400);
  assert.equal((await chamar("GET", "/midia/nao-existe.mp4")).status, 404);
});

test("link curto: cria com o segredo e redireciona", async () => {
  env.MIDIA.get = async (k) => env.MIDIA.m.get(k)?.v ?? null;
  const longo = "https://s.click.aliexpress.com/s/" + "x".repeat(300);
  const sem = await chamar("POST", "/curto", JSON.stringify({ url: longo }));
  assert.equal(sem.status, 403);
  const r = await (await chamar("POST", "/curto", JSON.stringify({ url: longo }), { "X-Fafito-Secret": "s" })).json();
  assert.match(r.url, /^https:\/\/w\.dev\/ir\/[0-9a-f]{10}$/);
  const ida = await chamar("GET", new URL(r.url).pathname);
  assert.equal(ida.status, 302);
  assert.equal(ida.headers.get("Location"), longo);
  assert.equal((await chamar("GET", "/ir/0000000000")).status, 404);
});
