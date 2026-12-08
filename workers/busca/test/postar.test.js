// Testes do /postar (só o dono; dispara o workflow do GitHub) com GitHub e Telegram simulados.

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { lerPostar } from "../src/postar.js";
import { tratar } from "../src/index.js";

let env, telegram, github, respostaGithub;
beforeEach(() => {
  telegram = [];
  github = [];
  respostaGithub = new Response(null, { status: 204 });
  globalThis.fetch = async (url, op = {}) => {
    url = String(url);
    if (url.startsWith("https://api.github.com/")) {
      github.push({ url, corpo: JSON.parse(op.body), auth: op.headers.Authorization });
      return respostaGithub;
    }
    if (url.startsWith("https://api.telegram.org/")) {
      telegram.push(JSON.parse(op.body));
      return Response.json({ ok: true, result: { message_id: 1 } });
    }
    throw new Error("URL inesperada: " + url);
  };
  env = { BUSCA_BOT_TOKEN: "t", GH_DISPATCH_TOKEN: "ghp", DONO_TELEGRAM_ID: "42", GITHUB_REPO: "dono/fafito" };
});
const msg = (texto, id = 42) => ({ message: { text: texto, chat: { id, type: "private" }, from: { id } } });

test("lerPostar entende preço antigo opcional e nome", () => {
  assert.deepEqual(lerPostar("/postar pet https://amzn.to/abc 89,90 129,90 Ração Golden 10kg"),
    { canal: "pet", link: "https://amzn.to/abc", preco: "89,90", preco_antigo: "129,90", nome: "Ração Golden 10kg" });
  assert.deepEqual(lerPostar("/postar Casa https://s.shopee.com.br/x R$1.299,90 Air Fryer"),
    { canal: "casa", link: "https://s.shopee.com.br/x", preco: "1.299,90", preco_antigo: "", nome: "Air Fryer" });
  // número no começo do nome não vira preço antigo quando não há mais nada depois
  assert.equal(lerPostar("/postar tech https://amzn.to/a 50 300").erro, "nome");
  assert.equal(lerPostar("/postar tech https://amzn.to/a 50 300 Kit").preco_antigo, "300");
  assert.equal(lerPostar("/postar xyz https://amzn.to/a 50 Kit").erro, "canal");
  assert.equal(lerPostar("/postar tech http://amzn.to/a 50 Kit").erro, "link");
  assert.equal(lerPostar("/postar tech https://amzn.to/a cinquenta Kit").erro, "preço");
  assert.match(lerPostar("/postar tech https://amzn.to/a 50 40 Kit").erro, /preço antigo/);
});

test("o dono posta: dispara o workflow com os campos", async () => {
  await tratar(msg("/postar pet https://amzn.to/abc 89,90 129,90 Ração Golden 10kg"), env);
  assert.equal(github.length, 1);
  assert.match(github[0].url, /repos\/dono\/fafito\/actions\/workflows\/postar-manual\.yml\/dispatches$/);
  assert.equal(github[0].auth, "Bearer ghp");
  assert.deepEqual(github[0].corpo, { ref: "main", inputs: {
    canal: "pet", link: "https://amzn.to/abc", preco: "89,90", preco_antigo: "129,90", nome: "Ração Golden 10kg" } });
  assert.match(telegram.at(-1).text, /Enviado para o canal <b>pet<\/b>/);
});

test("outra pessoa não posta", async () => {
  await tratar(msg("/postar pet https://amzn.to/abc 89,90 Ração", 7), env);
  assert.equal(github.length, 0);
  assert.match(telegram.at(-1).text, /só do dono/);
});

test("sem DONO_TELEGRAM_ID ninguém posta", async () => {
  delete env.DONO_TELEGRAM_ID;
  await tratar(msg("/postar pet https://amzn.to/abc 89,90 Ração"), env);
  assert.equal(github.length, 0);
});

test("erro do GitHub e comando torto viram resposta", async () => {
  respostaGithub = new Response("Bad credentials", { status: 401 });
  await tratar(msg("/postar pet https://amzn.to/abc 89,90 Ração Golden"), env);
  assert.match(telegram.at(-1).text, /recusou \(401\)/);
  await tratar(msg("/postar pet amzn.to/abc 89,90 Ração Golden"), env);
  assert.match(telegram.at(-1).text, /Confira o link/);
  assert.equal(github.length, 1);
});
