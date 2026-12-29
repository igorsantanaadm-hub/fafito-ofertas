// Páginas que a Meta pede para publicar o app (Configurações do app → Básico):
//   GET /privacidade        política de privacidade
//   GET /exclusao-de-dados  como pedir a exclusão dos dados
// Texto simples, sem coleta nova: descreve o que o Worker de fato guarda (quero.js, vip.js, index.js).

const ESTILO = `body{margin:0;background:#FFF4E0;color:#0B1640;font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:720px;margin:0 auto;padding:28px 18px 48px}h1{font-size:1.6rem;line-height:1.15;margin:.2em 0 .6em}
h2{font-size:1.1rem;margin:1.6em 0 .4em}a{color:#1D3FBF}li{margin:.25em 0}small{color:#6b7280}`;

function pagina(titulo, corpo) {
  return new Response(`<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>${titulo} · Fafito Ofertas</title>
<style>${ESTILO}</style></head><body><main>${corpo}</main></body></html>`, {
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "public, max-age=3600",
      "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'",
    },
  });
}

export function politicaPrivacidade() {
  return pagina("Política de privacidade", `
<h1>Política de privacidade do Fafito Ofertas</h1>
<p>O Fafito Ofertas (@fafitoofertas) divulga ofertas de lojas on-line com links de afiliado no Instagram, Facebook,
TikTok, YouTube, X e Telegram. Esta página explica quais dados pessoais usamos e por quê.</p>

<h2>Quando você comenta ou manda mensagem no Instagram ou no Facebook</h2>
<ul>
<li>Se você comenta "quero" num post nosso, ou manda "POST" e o número do post no direct, recebemos da Meta o
identificador do comentário ou da mensagem, o seu identificador na plataforma e o texto que você escreveu.</li>
<li>Usamos isso só para responder no direct com o link da oferta daquele post.</li>
<li>Guardamos apenas o identificador do comentário/mensagem e a data, para não responder duas vezes a mesma coisa.
Não guardamos o texto, o seu nome de usuário nem a sua foto.</li>
</ul>

<h2>No bot de busca do Telegram (@fafitobuscabot)</h2>
<ul>
<li>Guardamos o seu identificador do Telegram, os termos que você buscou e os avisos que você pediu (de um assunto ou do preço de um produto), para
mostrar os resultados, limitar o número de buscas e mandar os avisos.</li>
</ul>

<h2>Na página de ofertas (link na bio)</h2>
<ul><li>Não usamos cookies. Contamos quantas pessoas abrem a página, tocam no botão do Telegram e entram ou saem do
canal, e de qual rede vieram. São só totais: não guardamos nome, identificador nem endereço IP.</li>
<li>O que você busca ou cola na página vai para as lojas parceiras só para achar o produto, e não guardamos ligado a você.
Para evitar abuso, contamos as buscas da última hora com um código embaralhado que muda todo dia e não permite descobrir
o seu endereço IP; ele é apagado depois.</li>
<li>Ao tocar numa oferta você vai para o site da loja, que tem a própria
política de privacidade.</li></ul>

<h2>O que não fazemos</h2>
<ul><li>Não vendemos nem compartilhamos dados pessoais com ninguém. Não mandamos mensagens para quem não falou com a gente.</li></ul>

<h2>Por quanto tempo</h2>
<ul><li>Os registros de respostas e de buscas são apagados ou anonimizados em até 90 dias, ou antes, se você pedir.</li></ul>

<h2>Seus direitos (LGPD)</h2>
<p>Você pode pedir acesso, correção ou exclusão dos seus dados a qualquer momento: veja
<a href="/exclusao-de-dados">como pedir a exclusão</a>.</p>
<p><small>Última atualização: 29/12/2026.</small></p>`);
}

export function exclusaoDeDados() {
  return pagina("Exclusão de dados", `
<h1>Como pedir a exclusão dos seus dados</h1>
<p>Para apagar o que o Fafito Ofertas guarda sobre você (registros de respostas no Instagram/Facebook e de buscas no Telegram):</p>
<ol>
<li>Mande uma mensagem no direct do <b>@fafitoofertas</b> no Instagram (ou na Página do Facebook) com a palavra
<b>EXCLUIR</b>.</li>
<li>Apagamos os registros ligados à sua conta em até 15 dias e confirmamos por mensagem.</li>
</ol>
<p>No Telegram, mande <b>/pedidos</b> ao @fafitobuscabot para cancelar os avisos, ou peça a exclusão pelo direct.</p>
<p>Você também pode remover o acesso do app nas configurações do Instagram/Facebook (Apps e sites).</p>
<p><a href="/privacidade">Política de privacidade</a></p>`);
}
