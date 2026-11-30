// Testes do Worker com D1 falso (SQLite do Node) e fetch simulado: nada sai para a rede.
// Rodar: cd workers/busca && npm test

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";

import { combina, palavrasDaBusca, reais, chaveProduto } from "../src/texto.js";
import { numero, normalizarProduto } from "../src/lomadee.js";
import { md5, assinar, normalizarItem } from "../src/aliexpress.js";
import { tratar, montarLista } from "../src/index.js";

// ------------------------------------------------------------ D1 falso
function d1Falso() {
  const db = new DatabaseSync(":memory:");
  db.exec(readFileSync(new URL("../schema.sql", import.meta.url), "utf8"));
  return {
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

// ------------------------------------------------------------ produtos de exemplo
const item = (id, nome, preco, de, org = "loja-a", url) => ({
  _id: id, name: nome, organizationId: org, available: true,
  url: url || `https://loja.com.br/${id}`,
  options: [{ available: true, pricing: [{ price: preco, listPrice: de }] }],
});

const CATALOGO = [
  item("1", "Fone de Ouvido Bluetooth JBL Tune 510BT", 199, 299),
  item("2", "Fone Bluetooth QCY T13 TWS", "$ 99,00", "$ 149,00"),
  item("3", "Caixa de Som Bluetooth JBL Go 3", 179, 249),            // não tem "fone"
  item("4", "Fones Bluetooth Philips TAT1209", 89, 129, "loja-b"),     // plural
  item("5", "Fone Bluetooth Sem Desconto", 100, 100),                  // sem desconto
  item("6", "Fone Bluetooth Página 404", 50, 100, "loja-c"),           // página fora do ar
  item("7", "Fone de Ouvido Bluetooth JBL Tune 510BT", 210, 299, "loja-b"), // mesmo produto, outra loja
  item("8", "Fone Bluetooth Lenovo LP40", 60, 120, "loja-desativada"),
];

const CATALOGO_ORIGINAL = [...CATALOGO];
let chamadas, enviados;

// AliExpress: produto já vem com promotion_link
const ali = (id, nome, preco, de, aprovacao = "96.0%") => ({
  product_id: id, product_title: nome, target_sale_price: String(preco), target_original_price: String(de),
  evaluate_rate: aprovacao, promotion_link: `https://s.click.aliexpress.com/e/_${id}`,
  product_detail_url: `https://pt.aliexpress.com/item/${id}.html`,
});
let CATALOGO_ALI = [];
let ultimaChamadaAli = null;

function fetchFalso(url, opcoes = {}) {
  url = String(url);
  chamadas.push(url);
  const json = (obj, status = 200) => new Response(JSON.stringify(obj), { status, headers: { "Content-Type": "application/json" } });
  if (url.startsWith("https://api.lomadee.com.br/affiliate/products")) {
    const pagina = new URL(url).searchParams.get("page");
    return json({ data: pagina === "1" ? CATALOGO : [] });
  }
  if (url.startsWith("https://api.lomadee.com.br/affiliate/brands/")) {
    const org = url.split("/").pop();
    if (org === "loja-desativada") return json({ data: { name: "Desativada", network: { active: false } } });
    return json({ data: { name: org, network: { active: true } } });
  }
  if (url.startsWith("https://api.lomadee.com.br/affiliate/shortener/url")) {
    const corpo = JSON.parse(opcoes.body);
    return json([{ shortUrls: [`https://lmd.ee/${corpo.url.split("/").pop()}`] }]);
  }
  if (url.startsWith("https://loja.com.br/")) {
    if (url.endsWith("/6")) return new Response("<title>Oops! Página não encontrada</title>", { status: 404 });
    return new Response('<title>Produto</title><script type="application/ld+json">{"@type": "Product"}</script>');
  }
  if (url.startsWith("https://api-sg.aliexpress.com/sync")) {
    ultimaChamadaAli = { query: new URL(url).searchParams, corpo: new URLSearchParams(opcoes.body) };
    return json({ aliexpress_affiliate_product_query_response: { resp_result: { resp_code: 200,
      result: { products: { product: CATALOGO_ALI } } } } });
  }
  if (url.startsWith("https://api.telegram.org/")) {
    const metodo = url.split("/").pop();
    enviados.push({ metodo, corpo: JSON.parse(opcoes.body) });
    return json({ ok: true, result: { message_id: 100 + enviados.length } });
  }
  throw new Error("URL inesperada no teste: " + url);
}

let env;
beforeEach(() => {
  CATALOGO.splice(0, CATALOGO.length, ...CATALOGO_ORIGINAL);
  CATALOGO_ALI = [];
  ultimaChamadaAli = null;
  chamadas = [];
  enviados = [];
  globalThis.fetch = async (url, op) => fetchFalso(url, op);
  env = { DB: d1Falso(), LOMADEE_API_KEY: "k", BUSCA_BOT_TOKEN: "t", WEBHOOK_SECRET: "s" };
});

const mensagem = (texto, userId = 42) => ({ message: { text: texto, chat: { id: userId, type: "private" }, from: { id: userId } } });

// ------------------------------------------------------------ texto
test("combina exige todas as palavras, sem acento e aceitando plural", () => {
  assert.equal(combina("Fones Bluetooth Philips", palavrasDaBusca("fone bluetooth")), true);
  assert.equal(combina("Caixa de Som Bluetooth", palavrasDaBusca("fone bluetooth")), false);
  assert.equal(combina("Ração Golden Cães Adultos 15kg", palavrasDaBusca("racao golden")), true);
  assert.equal(combina("Rações Premier", palavrasDaBusca("ração")), true);
  assert.equal(combina("Tênis de Corrida Mizuno", palavrasDaBusca("tenis de corrida")), true);
  assert.equal(combina("Qualquer coisa", palavrasDaBusca("de")), false); // só ligação: não combina com tudo
});

test("preço em reais e número da API", () => {
  assert.equal(reais(1299.9), "R$ 1.299,90");
  assert.equal(reais(99), "R$ 99,00");
  assert.equal(numero("$ 79,00"), 79);
  assert.equal(numero("1.299,90"), 1299.9);
  assert.equal(numero("103.55"), 103.55);
});

test("normalizarProduto descarta sem desconto e desconto irreal", () => {
  assert.equal(normalizarProduto(item("x", "A", 100, 100)), null);
  assert.equal(normalizarProduto(item("x", "A", 10, 1000)), null); // 99% off: erro de cadastro
  assert.equal(normalizarProduto(item("x", "A", 80, 100)).desconto, 0.2);
  assert.equal(chaveProduto("Fone JBL - Preto"), chaveProduto("fone jbl preto"));
});

// ------------------------------------------------------------ fluxo completo
test("busca responde com as ofertas certas, em ordem de desconto, com link de afiliado", async () => {
  await tratar(mensagem("fone bluetooth"), env);

  const final = enviados.at(-1);
  assert.equal(final.metodo, "editMessageText"); // edita o "Buscando..."
  const texto = final.corpo.text;
  // fone 8 (50%) está em loja desativada; fone 6 (50%) está fora do ar; 5 sem desconto; 3 não é fone
  assert.ok(!texto.includes("Lenovo"), "loja desativada não aparece");
  assert.ok(!texto.includes("Página 404"), "produto fora do ar não aparece");
  assert.ok(!texto.includes("Caixa de Som"), "sem a palavra 'fone' não aparece");
  assert.ok(!texto.includes("Sem Desconto"));
  // ordem: QCY 34%, JBL 33%, Philips 31%; JBL da loja-b (repetido) não aparece duas vezes
  const ordem = ["QCY", "JBL Tune", "Philips"].map((n) => texto.indexOf(n));
  assert.deepEqual([...ordem].sort((a, b) => a - b), ordem);
  assert.equal(texto.split("JBL Tune").length - 1, 1);
  assert.ok(texto.includes("https://lmd.ee/2") && texto.includes("<s>R$ 149,00</s> → <b>R$ 99,00</b> (-34%)"));
  assert.ok(chamadas.length <= 48, `usou ${chamadas.length} chamadas externas`);
});

test("mesma busca logo depois usa o cache: não chama a Lomadee de novo", async () => {
  await tratar(mensagem("fone bluetooth"), env);
  const antes = chamadas.filter((u) => u.includes("lomadee.com.br")).length;
  await tratar(mensagem("Fone Bluetooth", 7), env);
  const depois = chamadas.filter((u) => u.includes("lomadee.com.br")).length;
  assert.equal(depois, antes, "nem busca nem link novos");
  assert.ok(enviados.at(-1).corpo.text.includes("QCY"));
});

test("Ver mais continua de onde parou e tira o botão da mensagem anterior", async () => {
  // catálogo com 8 fones válidos de 8 lojas: primeira página 5, depois 3
  CATALOGO.splice(0, CATALOGO.length,
    ...Array.from({ length: 8 }, (_, k) => item(`v${k}`, `Fone Bluetooth Modelo ${k}`, 100 - k, 200, `org${k}`)));
  await tratar(mensagem("fone bluetooth"), env);
  const primeira = enviados.at(-1).corpo;
  assert.equal((primeira.text.match(/Ver oferta/g) || []).length, 5);
  const botao = primeira.reply_markup.inline_keyboard[0][0];
  assert.match(botao.callback_data, /^m:\d+:5$/);

  await tratar({ callback_query: { id: "cq", data: botao.callback_data, from: { id: 42 },
    message: { message_id: 101, chat: { id: 42 } } } }, env);
  const metodos = enviados.map((e) => e.metodo);
  assert.ok(metodos.includes("answerCallbackQuery") && metodos.includes("editMessageReplyMarkup"));
  const segunda = enviados.at(-1).corpo;
  assert.equal((segunda.text.match(/Ver oferta/g) || []).length, 3);
  // acabou: sem "Ver mais", só o "🔔 Me avise"
  const botoes = segunda.reply_markup.inline_keyboard.flat().map((b) => b.callback_data);
  assert.ok(botoes.every((d) => d.startsWith("v:")), "acabou: sem Ver mais");
});

test("Ver mais de outro usuário é ignorado", async () => {
  await tratar(mensagem("fone bluetooth"), env);
  const n = enviados.length;
  await tratar({ callback_query: { id: "cq", data: "m:1:5", from: { id: 999 }, message: { message_id: 1, chat: { id: 999 } } } }, env);
  assert.deepEqual(enviados.slice(n).map((e) => e.metodo), ["answerCallbackQuery"]);
});

test("sem resultado: mensagem amigável", async () => {
  await tratar(mensagem("geladeira frost free"), env);
  assert.match(enviados.at(-1).corpo.text, /Não achei ofertas/);
});

test("limite de 10 buscas por hora por usuário", async () => {
  for (let k = 0; k < 10; k++) await tratar(mensagem(`fone bluetooth ${k}`), env);
  const n = chamadas.length;
  await tratar(mensagem("fone bluetooth"), env);
  assert.match(enviados.at(-1).corpo.text, /muitas buscas/);
  assert.equal(chamadas.length - n, 1, "só a mensagem de aviso");
});

test("/start, /ajuda e grupos", async () => {
  await tratar(mensagem("/start"), env);
  assert.match(enviados.at(-1).corpo.text, /Fafito Busca/);
  await tratar(mensagem("/ajuda"), env);
  assert.match(enviados.at(-1).corpo.text, /Como usar/);
  const n = enviados.length;
  await tratar({ message: { text: "fone", chat: { id: -1, type: "group" }, from: { id: 1 } } }, env);
  assert.equal(enviados.length, n, "não responde em grupo");
});

test("lista escapa HTML do nome", () => {
  const t = montarLista("T", [{ nome: "Fone <b>X</b> & Y", preco: 10, original: 20, desconto: 0.5, link: "https://a?b=1&c=2" }]);
  assert.ok(t.includes("Fone &lt;b&gt;X&lt;/b&gt; &amp; Y"));
  assert.ok(t.includes('href="https://a?b=1&amp;c=2"'));
});

test("saudação responde com boas-vindas, sem buscar", async () => {
  for (const oi of ["oi", "Oi!", "olá", "Bom dia", "boa noite."]) {
    await tratar(mensagem(oi), env);
    assert.match(enviados.at(-1).corpo.text, /Fafito Busca/, oi);
  }
  assert.ok(!chamadas.some((u) => u.includes("lomadee")), "não chamou a Lomadee");
  await tratar(mensagem("oi fone bluetooth"), env); // tem mais que saudação: busca
  assert.ok(chamadas.some((u) => u.includes("lomadee")));
});

// ------------------------------------------------------------ AliExpress
test("MD5 e assinatura iguais às do SDK oficial (e do aliexpress_fetch.py)", () => {
  assert.equal(md5(""), "d41d8cd98f00b204e9800998ecf8427e");
  assert.equal(md5("abc"), "900150983cd24fb0d6963f7d28e17f72");
  assert.equal(md5("ação"), "ce762a2c8073e0b6ad5d9bc99283af67");
  assert.equal(md5("a".repeat(200)).length, 32);
  assert.equal(assinar("s", { b: "2", a: "1" }), "5EE29085AF57D942F21F1C5BA3C2A90A");
});

test("normalizarItem: sem desconto, desconto irreal e mal avaliado ficam de fora", () => {
  assert.equal(normalizarItem(ali(1, "A", 50, 50)), null);
  assert.equal(normalizarItem(ali(1, "A", 5, 100)), null);
  assert.equal(normalizarItem(ali(1, "A", 50, 100, "80.0%")), null);
  const p = normalizarItem(ali(1, "Fone Bluetooth X", 50, 100));
  assert.equal(p.link, "https://s.click.aliexpress.com/e/_1");
  assert.equal(p.desconto, 0.5);
  assert.equal(p.loja, "AliExpress");
});

test("sem as chaves do AliExpress: busca só na Lomadee", async () => {
  CATALOGO_ALI = [ali(900, "Fone Bluetooth AliExpress", 50, 100)];
  await tratar(mensagem("fone bluetooth"), env);
  assert.ok(!chamadas.some((u) => u.includes("aliexpress")));
  assert.ok(!enviados.at(-1).corpo.text.includes("AliExpress"));
});

test("com AliExpress: intercala as fontes, link pronto sem gastar chamada e marca a loja", async () => {
  Object.assign(env, { ALIEXPRESS_APP_KEY: "123", ALIEXPRESS_APP_SECRET: "seg", ALIEXPRESS_TRACKING_ID: "fafito" });
  CATALOGO_ALI = [
    ali(901, "Fone Bluetooth Lenovo XT80", 40, 100),   // 60%: o melhor do AliExpress
    ali(902, "Fone Bluetooth QCY Ali", 60, 100),       // 40%
    ali(903, "Capa de Celular", 10, 50),               // não tem "fone"
  ];
  await tratar(mensagem("fone bluetooth"), env);

  // 1 chamada ao AliExpress, assinada, com tracking_id e envio para o Brasil
  assert.equal(chamadas.filter((u) => u.includes("aliexpress.com/sync")).length, 1);
  const { query, corpo } = ultimaChamadaAli;
  assert.equal(corpo.get("tracking_id"), "fafito");
  assert.equal(corpo.get("ship_to_country"), "BR");
  const params = Object.fromEntries([...query].filter(([k]) => k !== "sign").concat([...corpo]));
  assert.equal(query.get("sign"), assinar("seg", params));

  const texto = enviados.at(-1).corpo.text;
  assert.ok(texto.includes("https://s.click.aliexpress.com/e/_901"), "link do AliExpress direto");
  assert.ok(texto.includes("Lenovo XT80 <i>· AliExpress</i>"), "marca a loja");
  assert.ok(!texto.includes("Capa de Celular"));
  // intercalado: Lomadee 50% (página 404, cai) · Ali Lenovo 60% · Lomadee Lenovo LP40 (loja
  // desativada, cai) · Ali QCY 40% · Lomadee QCY 34% · Lomadee JBL 33%
  const ordem = ["Lenovo XT80", "QCY Ali", "QCY T13", "JBL Tune"].map((n) => texto.indexOf(n));
  assert.ok(ordem.every((i) => i >= 0));
  assert.deepEqual([...ordem].sort((a, b) => a - b), ordem);
  // nenhum encurtador da Lomadee foi pedido para produto do AliExpress
  assert.ok(!chamadas.some((u) => u.includes("shortener") && u.includes("901")));
});

test("AliExpress fora do ar: segue só com a Lomadee", async () => {
  Object.assign(env, { ALIEXPRESS_APP_KEY: "123", ALIEXPRESS_APP_SECRET: "seg", ALIEXPRESS_TRACKING_ID: "fafito" });
  const original = globalThis.fetch;
  globalThis.fetch = async (url, op) => (String(url).includes("aliexpress")
    ? (chamadas.push(String(url)), new Response("erro", { status: 500 }))
    : fetchFalso(url, op));
  await tratar(mensagem("fone bluetooth"), env);
  globalThis.fetch = original;
  assert.ok(enviados.at(-1).corpo.text.includes("QCY"));
});

test("sem link em nenhuma oferta: diz que a loja não está disponível e sugere termos que deram certo", async () => {
  await tratar(mensagem("fone bluetooth"), env); // dá resultado: vira sugestão
  CATALOGO.splice(0, CATALOGO.length, item("z1", "Tênis Nike Downshifter", 60, 100, "loja-desativada"));
  await tratar(mensagem("tenis nike"), env);
  const texto = enviados.at(-1).corpo.text;
  assert.match(texto, /nenhuma de loja parceira/);
  assert.match(texto, /Outras pessoas acharam ofertas com: <code>fone bluetooth<\/code>/);
});
