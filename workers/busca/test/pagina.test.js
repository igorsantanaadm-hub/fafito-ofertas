// Busca, colar link, nº do POST e "Me avise se baixar", com D1 (SQLite do Node), KV e lojas simulados.

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import worker, { tratar } from "../src/index.js";
import { acharLink, produtoDoLink, produtoDaVitrine } from "../src/colar.js";
import { conferirMonitores, MAX_MONITORES } from "../src/monitor.js";
import { termoParaStart, lerTermo } from "../src/texto.js";
import { POR_VISITANTE } from "../src/limite.js";
import { assinarShopee } from "../src/shopee.js";
import { melhores } from "../src/bio.js";

function d1() {
  const db = new DatabaseSync(":memory:");
  db.exec(readFileSync(new URL("../schema.sql", import.meta.url), "utf8"));
  return { raw: db, prepare(sql) {
    let a = [];
    const st = { bind(...x) { a = x; return st; },
      async first() { return db.prepare(sql).get(...a) ?? null; },
      async all() { return { results: db.prepare(sql).all(...a) }; },
      async run() { const r = db.prepare(sql).run(...a); return { meta: { last_row_id: Number(r.lastInsertRowid) } }; } };
    return st;
  } };
}
function kv() {
  const m = new Map();
  return { m, async put(k, v) { m.set(k, v); }, async get(k, op) { const v = m.get(k) ?? null; return v && op?.type === "json" ? JSON.parse(v) : v; },
    async list({ prefix }) { return { keys: [...m.keys()].filter((k) => k.startsWith(prefix)).map((name) => ({ name })) }; } };
}

let env, pedidos, avisos, precoAli, precoShp, bloqueado;
const itemAli = (id) => ({ product_id: id, product_title: "Fone Bluetooth Lenovo LP40", target_sale_price: String(precoAli),
  target_original_price: "120", promotion_link: "https://s.click.aliexpress.com/e/_meu", product_main_image_url: "https://ae.exemplo/f.jpg" });
beforeEach(() => {
  pedidos = []; avisos = []; precoAli = 60; precoShp = 86; bloqueado = false;
  env = { DB: d1(), MIDIA: kv(), WEBHOOK_SECRET: "s", BUSCA_BOT_TOKEN: "t", LOMADEE_API_KEY: "k", SHOPEE_APP_ID: "a", SHOPEE_APP_SECRET: "b",
    ALIEXPRESS_APP_KEY: "k", ALIEXPRESS_APP_SECRET: "s", ALIEXPRESS_TRACKING_ID: "t" };
  globalThis.fetch = async (url, op = {}) => {
    url = String(url);
    pedidos.push(url);
    const u = new URL(url);
    if (u.host === "api.telegram.org") {
      if (bloqueado) return Response.json({ ok: false, error_code: 403 });
      avisos.push(JSON.parse(op.body));
      return Response.json({ ok: true, result: { message_id: 1 } });
    }
    if (u.host === "api-sg.aliexpress.com") {
      const metodo = u.searchParams.get("method");
      const ids = (new URLSearchParams(op.body).get("product_ids") || "1005001").split(",");
      const lista = precoAli ? ids.map(itemAli) : [];
      return Response.json({ [metodo.replaceAll(".", "_") + "_response"]: { resp_result: lista.length
        ? { resp_code: 200, result: { products: { product: lista } } } : { resp_code: 405, resp_msg: "The result is empty" } } });
    }
    if (u.host === "open-api.affiliate.shopee.com.br") {
      const q = JSON.parse(op.body).query;
      if (q.includes("generateShortLink")) return Response.json({ data: { generateShortLink: { shortLink: "https://s.shopee.com.br/meu" } } });
      if (q.includes("keyword")) return Response.json({ errors: [{ message: "System Error" }] });
      const id = /itemId: (\d+)/.exec(q)[1];
      return Response.json({ data: { productOfferV2: { nodes: [{ itemId: Number(id), productName: "Earbud Aiwa", priceMin: String(precoShp),
        priceDiscountRate: 50, offerLink: "https://s.shopee.com.br/x" }] } } });
    }
    if (u.host === "api.lomadee.com.br") {
      if (u.pathname === "/affiliate/brands") {
        const n = Number(u.searchParams.get("page"));
        return Response.json({ pagination: { totalPages: 2 }, data: [n === 1
          ? { id: "org1", name: "Loja Um", site: "https://www.lojaum.com.br", network: { active: true } }
          : { id: "org2", name: "Loja Dois", site: "lojadois.com.br", network: { active: true } }] });
      }
      if (u.pathname === "/affiliate/shortener/url") {
        const b = JSON.parse(op.body);
        env.pedido = b;
        return Response.json([{ shortUrls: ["https://lmdee.link/" + b.organizationId] }]);
      }
      return Response.json({ data: [] });
    }
    const destinos = { "https://amzn.to/abc": "https://www.amazon.com.br/Fone-JBL-Tune/dp/B0ABCDEF12?tag=outro-20",
      "https://meli.la/z": "https://interno.exemplo/segredo" };
    if (destinos[url]) return new Response(null, { status: 302, headers: { Location: destinos[url] } });
    throw new Error("URL inesperada: " + url);
  };
});

const espera = { waitUntil() {} };
const abrir = async (q, ip = "1.1.1.1") => (await worker.fetch(new Request("https://w.dev/bio?" + new URLSearchParams(q), {
  headers: { "CF-Connecting-IP": ip, "User-Agent": "Mozilla/5.0 iPhone" } }), env, espera)).text();
const h = (horas) => new Date(Date.now() - horas * 3600e3).toISOString();
const of = (id, nome, mais = {}) => ({ id, nome, preco: 90, original: 150, link: `https://lmd.ee/${id}`, imagem: "https://i.ex/x.jpg", loja: "Petz", postado_em: h(1), ...mais });
const publicar = (ofertas, canal = "tech") => worker.fetch(new Request("https://w.dev/bio", { method: "POST", headers: { "X-Fafito-Secret": "s" },
  body: JSON.stringify({ canal, nome_canal: canal, ofertas }) }), env, espera);
const msg = (text, id = 7) => ({ message: { text, chat: { id, type: "private" }, from: { id } } });

test("busca acha o que saiu em 7 dias (com a data); a página só mostra 48 h", async () => {
  await publicar([of("a", "Fones de Ouvido JBL"), of("b", "Fone Lenovo", { postado_em: h(100) }), of("c", "Fone velho", { postado_em: h(200) }), of("d", "Panela")]);
  const busca = await abrir({ q: "fone" });
  assert.match(busca, /Fones de Ouvido JBL/);
  assert.match(busca, /Fone Lenovo/);
  assert.match(busca, /preço de \d\d\/\d\d/);
  assert.doesNotMatch(busca, /Fone velho|Panela/);
  assert.equal(pedidos.length, 0); // não gasta API: só com "Procurar nas lojas"
  assert.match(busca, /lojas=1/);
  assert.match(busca, /noindex/);
  assert.doesNotMatch(await abrir({}), /Fone Lenovo/);
});

test("nada postado: procura nas lojas, com o termo escapado e o aviso no Telegram", async () => {
  const p = await abrir({ q: "fone bluetooth" });
  assert.match(p, /Nas lojas agora/);
  assert.match(p, /s\.click\.aliexpress\.com\/e\/_meu/);
  assert.match(p, /start=p_ali-1005001/);
  assert.ok(p.includes("start=" + termoParaStart("fone bluetooth")));
  const x = await abrir({ q: '"><script>alert(1)</script>' });
  assert.doesNotMatch(x, /<script/);
});

test("limite por visitante, sem guardar o IP; robô não gasta API", async () => {
  for (let i = 0; i < POR_VISITANTE; i++) await abrir({ q: "produto x" + i });
  assert.match(await abrir({ q: "outra coisa" }), /Muita gente buscando/);
  assert.doesNotMatch(await abrir({ q: "outra coisa" }, "2.2.2.2"), /Muita gente buscando/);
  assert.ok(!JSON.stringify(env.DB.raw.prepare("SELECT * FROM usos").all()).includes("1.1.1.1"));
  const n = pedidos.length;
  await worker.fetch(new Request("https://w.dev/bio?q=novo+termo", { headers: { "User-Agent": "Googlebot" } }), env, espera);
  assert.equal(pedidos.length, n);
});

test("reconhece os endereços de produto de cada loja", () => {
  const id = (t) => produtoDoLink(acharLink(t))?.id;
  assert.equal(id("Olha isso: https://www.amazon.com.br/Fone-X/dp/B0ABCDEF12/ref=sr_1?x=1"), "amz-B0ABCDEF12");
  assert.equal(id("https://pt.aliexpress.com/item/1005008154245742.html?spm=1"), "ali-1005008154245742");
  assert.equal(id("https://shopee.com.br/opaanlp/150/479?x=1"), "shp-479");
  assert.equal(id("https://shopee.com.br/Fone-legal-i.12.34"), "shp-34");
  assert.equal(id("https://www.mercadolivre.com.br/fone-legal/p/MLB123?pdp=1"), "ml-MLB123");
  assert.equal(id("produto.mercadolivre.com.br/MLB-99-fone-_JM"), "ml-MLB99");
  assert.equal(id("https://www.amazon.com.br.golpe.com/dp/B0ABCDEF12"), undefined);
  assert.equal(acharLink("air fryer 4.5 litros"), null);
  assert.equal(produtoDaVitrine('{"id":"card-featured","polycards":[{"metadata":{"url":"www.mercadolivre.com.br\\u002Fx\\u002Fp\\u002FMLB6"}}]}').id, "ml-MLB6");
});

test("colar link: Amazon ganha a etiqueta e a loja nunca é aberta", async () => {
  const p = await abrir({ q: "https://amzn.to/abc" });
  assert.match(p, /href="https:\/\/www\.amazon\.com\.br\/dp\/B0ABCDEF12\?tag=fafito-20"/);
  assert.doesNotMatch(p, /outro-20/);
  assert.match(p, /Fone JBL Tune/);
  assert.ok(!pedidos.some((u) => u.includes("amazon.com.br")));
});

test("colar link: AliExpress e Shopee com preço, histórico e 'avise se baixar'", async () => {
  const dia = (n) => new Date(Date.now() - n * 24 * 3600e3).toISOString().slice(0, 10);
  await publicar([of("ali-1005009", "Fone Lenovo", { precos: [[dia(9), 5000], [dia(8), 7000], [dia(5), 6500]] })]);
  const p = await abrir({ q: "https://pt.aliexpress.com/item/1005009000.html" });
  assert.match(p, /R\$ 60,00/);
  const q = await abrir({ q: "https://pt.aliexpress.com/item/1005009.html" });
  assert.match(q, /Não reconheci|não é de um produto/); // código curto demais
  env.DB.raw.exec("UPDATE precos SET item = 'ali-1005009000'");
  assert.match(await abrir({ q: "https://pt.aliexpress.com/item/1005009000.html" }), /Já vimos por <b>R\$ 50,00<\/b>/);
  const s = await abrir({ q: "https://shopee.com.br/product/12/34567" });
  assert.match(s, /s\.shopee\.com\.br\/meu/);
  assert.match(s, /start=p_shp-34567/);
});

test("colar link: loja parceira da Lomadee sem rastreio; desconhecida e encurtador para fora não", async () => {
  const p = await abrir({ q: "https://www.lojadois.com.br/panela-de-pressao/p?idsku=5&utm_source=x" });
  assert.match(p, /https:\/\/lmdee\.link\/org2/);
  assert.deepEqual([env.pedido.url, env.pedido.mdasc], ["https://www.lojadois.com.br/panela-de-pressao/p?idsku=5", "bio-link"]);
  assert.match(p, /panela de pressao/);
  assert.match(await abrir({ q: "https://lojadesconhecida.com.br/x" }), /não tenho parceria/);
  assert.match(await abrir({ q: "https://meli.la/z" }), /não tenho parceria/);
  assert.ok(!pedidos.some((u) => u.includes("interno.exemplo")));
});

test("nº do POST: pelo campo ou escrito na busca", async () => {
  env.DB.raw.prepare("INSERT INTO posts (numero, titulo, links, criado) VALUES (31, 'Top 5', ?, 1)")
    .run(JSON.stringify([{ nome: "Air Fryer", link: "https://lmd.ee/af" }]));
  assert.match(await abrir({ post: "31" }), /Air Fryer[\s\S]*Ver oferta/);
  assert.match(await abrir({ q: "post 31" }), /https:\/\/lmd\.ee\/af/);
  assert.match(await abrir({ post: "99" }), /Não achei o POST 99/);
});

test("filtros de preço e loja, e as melhores de hoje", async () => {
  await publicar([of("a", "Barato", { preco: 40, original: 80 }), of("b", "Caro", { preco: 400, original: 500, loja: "Amazon" }), of("c", "Médio", { preco: 80, original: 81, menor_dias: 20 })]);
  const ate = await abrir({ ate: "50" });
  assert.match(ate, /Barato/);
  assert.doesNotMatch(ate, /Caro|Médio/);
  assert.match(ate, /class="chip ativo" href="\/bio">Até R\$ 50/); // tocar de novo desliga
  const loja = await abrir({ loja: "Amazon", o: "tiktok" });
  assert.match(loja, /Caro/);
  assert.doesNotMatch(loja, /Barato/);
  assert.match(loja, /ate=50&amp;loja=Amazon&amp;o=tiktok/);
  assert.match(ate, /apagado">Amazon \(0\)/); // sem oferta até R$ 50: apagada, não some
  assert.match(ate, />Petz \(1\)</);
  await publicar([of("l", "Livro", { loja: "Shopee" })], "livros");
  const livros = await abrir({ canal: "livros" });
  assert.match(livros, />Shopee \(1\)</);
  assert.match(livros, /apagado">Petz \(0\)[\s\S]*apagado">Amazon \(0\)/);
  const inicio = await abrir({});
  assert.match(inicio, /Melhores de hoje/);
  assert.match(inicio, /Menor preço em 20 dias/);
  assert.equal(inicio.split(">Barato<").length, 2); // não aparece duas vezes
  assert.deepEqual(melhores([of("x", "X", { canal: "a" }), of("y", "Y", { canal: "a" }), of("z", "Z", { canal: "b", original: 90 })]).map((o) => o.id), ["x"]);
});

test("avise se baixar: cria pelo link, avisa só quando cai e aparece em /pedidos", async () => {
  await tratar(msg("/start p_ali-1005001"), env);
  assert.match(avisos.at(-1).text, /Estou de olho[\s\S]*R\$ 60,00/);
  const rodada = (horas) => conferirMonitores(env, { restante: 40 }, Date.now() + horas * 3600e3);
  assert.deepEqual(await rodada(1), { conferidos: 0, avisos: 0 }); // conferido há pouco
  precoAli = 59;
  assert.deepEqual(await rodada(7), { conferidos: 1, avisos: 0 }); // caiu menos de 3%
  precoAli = 45;
  assert.deepEqual(await rodada(14), { conferidos: 1, avisos: 1 });
  assert.match(avisos.at(-1).text, /Baixou![\s\S]*R\$ 60,00[\s\S]*R\$ 45,00/);
  assert.deepEqual(await rodada(21), { conferidos: 1, avisos: 0 }); // não repete
  await tratar(msg("/pedidos"), env);
  const botao = avisos.at(-1).reply_markup.inline_keyboard[0][0].callback_data;
  await tratar({ callback_query: { id: "1", data: botao, from: { id: 99 }, message: { chat: { id: 99 } } } }, env);
  assert.equal(env.DB.raw.prepare("SELECT ativo FROM monitores").get().ativo, 1); // outra pessoa não cancela
  await tratar({ callback_query: { id: "1", data: botao, from: { id: 7 }, message: { chat: { id: 7 } } } }, env);
  assert.equal(env.DB.raw.prepare("SELECT ativo FROM monitores").get().ativo, 0);
});

test("avise se baixar: limite, fora de venda, bloqueio e sem orçamento fica para depois", async () => {
  for (let i = 0; i <= MAX_MONITORES; i++) await tratar(msg(`/start p_shp-${100 + i}`), env);
  assert.match(avisos.at(-1).text, /já segue/);
  precoAli = 0;
  await tratar(msg("/start p_ali-5", 8), env);
  assert.match(avisos.at(-1).text, /não está mais à venda/);
  await tratar(msg("/start p_amz-B0", 8), env);
  assert.match(avisos.at(-1).text, /Não consigo seguir/);
  precoShp = 40;
  const r = await conferirMonitores(env, { restante: MAX_MONITORES + 2 }, Date.now() + 7 * 3600e3);
  assert.equal(r.avisos, 2);
  bloqueado = true;
  await conferirMonitores(env, { restante: 40 }, Date.now() + 8 * 3600e3);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM monitores WHERE ativo = 1").get().n, 0);
});

test("me avise do termo pelo botão da página", async () => {
  assert.equal(lerTermo(termoParaStart("Ração Golden 15kg").slice(2)), "racao golden 15 kg");
  assert.ok(termoParaStart("palavra ".repeat(30)).length <= 64);
  await tratar(msg("/start " + termoParaStart("air fryer até 300")), env);
  assert.deepEqual({ ...env.DB.raw.prepare("SELECT termo, preco_max FROM pedidos").get() }, { termo: "air fryer", preco_max: 300 });
  await tratar(msg("/start"), env);
  assert.match(avisos.at(-1).text, /Fafito Busca/);
});

test("cron: preços de hora em hora, comentários no outro", async () => {
  const feitos = [];
  await worker.scheduled({ cron: "7 * * * *" }, env, { waitUntil: (p) => feitos.push(p) });
  assert.deepEqual(await feitos[0], { conferidos: 0, avisos: 0 });
  assert.equal(pedidos.length, 0);
});

test("assinatura da Shopee igual à do Python", async () => {
  const { createHash } = await import("node:crypto");
  assert.equal(await assinarShopee("APP", "SEG", '{"q":1}', "1700000000"), createHash("sha256").update('APP1700000000{"q":1}SEG').digest("hex"));
});

test("bot: link colado vira link do Fafito, com aviso de preço e parecidos", async () => {
  await tratar(msg("Olha que legal https://shopee.com.br/product/12/34567?utm_source=x"), env);
  const m = avisos.at(-1);
  assert.match(m.text, /Earbud Aiwa[\s\S]*R\$ 86,00[\s\S]*<code>https:\/\/s\.shopee\.com\.br\/meu<\/code>/);
  const b = m.reply_markup.inline_keyboard.flat();
  assert.equal(b[0].url, "https://s.shopee.com.br/meu");
  const tocar = (data, id = 7) => tratar({ callback_query: { id: "1", data, from: { id }, message: { message_id: 1, chat: { id } } } }, env);
  await tocar(b[1].callback_data);
  assert.match(avisos.at(-1).text, /Estou de olho/);
  const n = avisos.length;
  await tocar(b[2].callback_data, 99); // outra pessoa: só confirma o toque
  assert.equal(avisos.length, n + 1);
  await tocar(b[2].callback_data);
  assert.ok(avisos.some((a) => /Buscando ofertas de <b>earbud aiwa<\/b>/.test(a.text || "")));
  assert.ok(!JSON.stringify(env.DB.raw.prepare("SELECT * FROM buscas").all()).includes("shopee.com.br"));
});

test("bot: Amazon, sub-ID da Lomadee, loja desconhecida e limite", async () => {
  await tratar(msg("https://amzn.to/abc"), env);
  assert.match(avisos.at(-1).text, /dp\/B0ABCDEF12\?tag=fafito-20/);
  await tratar(msg("https://www.lojaum.com.br/panela-grande/p"), env);
  assert.equal(env.pedido.mdasc, "busca-link");
  await tratar(msg("https://lojadesconhecida.com.br/x"), env);
  assert.match(avisos.at(-1).text, /não tenho parceria/);
  for (let i = 0; i < 8; i++) await tratar(msg("https://amzn.to/abc"), env);
  assert.match(avisos.at(-1).text, /muitas buscas/);
});

test("links de compartilhar: app do AliExpress e mercadolivre.com/sec", async () => {
  const falso = globalThis.fetch;
  globalThis.fetch = async (u, o) => String(u) === "https://mercadolivre.com/sec/1abc"
    ? new Response(null, { status: 302, headers: { Location: "https://www.mercadolivre.com.br/fone-legal/p/MLB77?x=1" } }) : falso(u, o);
  assert.match(await abrir({ q: "https://mercadolivre.com/sec/1abc" }), /\/p\/MLB77\?matt_word=fafito&amp;matt_tool=65165545/);
  const alvo = encodeURIComponent("https://pt.aliexpress.com/item/1005009000.html");
  assert.match(await abrir({ q: "https://star.aliexpress.com/share/share.htm?redirectUrl=" + alvo }), /start=p_ali-1005009000/);
});

test("meli.la: vitrine sem o produto tenta de novo, no máximo 3 vezes, e não insiste se for recusado", async () => {
  const { espera: pausa } = await import("../src/colar.js");
  pausa.ms = 0;
  const falso = globalThis.fetch;
  const boa = '{"id":"card-featured","polycards":[{"metadata":{"url":"www.mercadolivre.com.br/x/p/MLB6"}}]}';
  let vezes, respostas;
  globalThis.fetch = async (u, o) => {
    if (String(u) === "https://meli.la/v") return new Response(null, { status: 302, headers: { Location: "https://www.mercadolivre.com.br/social/fulano?ref=1" } });
    if (String(u).includes("/social/")) return new Response(...respostas[Math.min(vezes++, respostas.length - 1)]);
    return falso(u, o);
  };
  const colar = async (r) => { vezes = 0; respostas = r; return abrir({ q: "https://meli.la/v" }); };
  assert.match(await colar([["vazia"], [boa]]), /\/p\/MLB6\?matt_word=fafito/);
  assert.equal(vezes, 2);
  assert.match(await colar([["vazia"]]), /não me mostrou o produto/);
  assert.equal(vezes, 3);
  await colar([["", { status: 403 }]]);
  assert.equal(vezes, 1);
});
