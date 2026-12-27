// Filma as cenas desenhadas dos vídeos de trends com a peça "encena" da fábrica (repositório fabrica, robos/encena):
// cada fala vira bonecos num cenário 3D ("bonecos") ou desenho animado ("palco"). Quem chama é src/trends_video.py.
//   node src/cenas/filmar.js pedido.json   → grava os quadros e escreve pedido.pasta/cenas.json
// FABRICA_DIR = pasta da fábrica (o workflow baixa num commit fixo). CHROME = caminho do Chrome (sem ele, o do servidor).
// O diretor de cena usa 1 pedido ao Gemini; sem chave ou com erro, monta a cena pelas palavras da fala.
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright-core');
const { filmarCenas } = require(path.join(path.resolve(process.env.FABRICA_DIR || 'fabrica'), 'robos/encena/encena.js'));

const pedido = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const chave = (process.env.GEMINI_API_KEY || '').trim();

async function ia(sistema, texto, esquema) {
  const modelo = process.env.GEMINI_MODELO || 'gemini-flash-lite-latest';
  const r = await fetch('https://generativelanguage.googleapis.com/v1beta/models/' + modelo + ':generateContent', {
    method: 'POST', headers: { 'content-type': 'application/json', 'x-goog-api-key': chave }, signal: AbortSignal.timeout(90000),
    body: JSON.stringify({ systemInstruction: { parts: [{ text: sistema }] }, contents: [{ parts: [{ text: texto }] }],
      generationConfig: { responseMimeType: 'application/json', responseSchema: esquema } }),
  });
  if (!r.ok) throw new Error('Gemini HTTP ' + r.status);
  return JSON.parse((await r.json()).candidates[0].content.parts.map(p => p.text || '').join(''));
}

(async () => {
  const cenas = await filmarCenas(pedido.estilo, pedido.itens, pedido.pasta, {
    id: pedido.id, fps: 12, quadros: pedido.quadros || undefined, foco: pedido.foco, neutro: true, ia: chave ? ia : undefined,
    log: x => console.log('[Cenas] ' + x),
    abrirNavegador: args => chromium.launch(Object.assign({ args }, process.env.CHROME ? { executablePath: process.env.CHROME } : { channel: 'chrome' })),
  });
  fs.writeFileSync(path.join(pedido.pasta, 'cenas.json'), JSON.stringify(cenas.map(c => ({ quadros: c.quadros, laco: c.laco }))));
})().catch(e => { console.error('[Cenas] ' + e.message); process.exit(1); });
