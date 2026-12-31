"""
comparar.py — O nome que veio do post do Telegram é o mesmo produto que a loja mostra?

Caso que motivou (29/12/2026): "Garmin Venu 3 (45 mm)" saiu com o link do Venu 3s de 41 mm.
Compara marca, modelo ("3" x "3s", "Pro" x sem "Pro") e variante (mm, GB, V, ml, kg, unidades...).
Na dúvida entre "é outro" e "o título só não diz", barra o que contradiz e deixa passar o que falta:
o título sem a voltagem não contradiz "220 V", mas "127 V" contradiz.
"""

import re
import unicodedata

_MARCAS = """acer adidas aiwa amazfit amd apple arno asics asus aoc bacardi baseus black+decker bosch britania brother
canon casio cadence consul corsair dell dewalt edifier electrolux elgin epson fossil fujifilm gamesir garmin gigabyte gopro
haylou havit hisense honor hp huawei hyperx intelbras jbl karcher kingston lenovo lg logitech makita microsoft midea
mondial motorola msi multilaser nespresso neutrogena nike nintendo nokia oneplus oppo oster panasonic philco philips
positivo puma qcy realme redragon samsung sandisk seagate sony stanley tcl tplink tramontina ugreen ulanzi
vonder walita wap warrior xiaomi""".split()
# Linha que só uma marca tem: "Galaxy Watch" e "Samsung Watch" são da mesma marca
_LINHAS = {"iphone": "apple", "ipad": "apple", "macbook": "apple", "airpods": "apple", "galaxy": "samsung",
           "redmi": "xiaomi", "poco": "xiaomi", "playstation": "sony", "kindle": "amazon", "echo": "amazon"}
_VERSOES = {"pro", "max", "plus", "ultra", "mini", "lite", "slim", "neo", "fe", "se"}
_VAZIAS = {"de", "da", "do", "das", "dos", "com", "sem", "para", "por", "e", "em", "no", "na", "a", "o", "ate", "the"}
# Número depois destas palavras é quantidade ou ficha técnica, não o modelo
_ANTES_NAO_E_MODELO = _VAZIAS | {"kit", "jogo", "pack", "conjunto", "caixa", "bluetooth", "wifi", "ip", "ipx", "usb",
                                 "hdmi", "ddr", "pcie", "aro", "tamanho", "fps", "ou", "ac", "ax", "qc", "pd"}

# unidade escrita → (grandeza, fator)
_UNIDADES = {
    "mm": ("tamanho", 1), "cm": ("tamanho", 10), "m": ("tamanho", 1000), "metros": ("tamanho", 1000),
    "metro": ("tamanho", 1000),
    "mb": ("memória", 0.001), "gb": ("memória", 1), "tb": ("memória", 1000),
    "v": ("voltagem", 1), "volts": ("voltagem", 1),
    "w": ("potência", 1), "watts": ("potência", 1), "va": ("potência", 1), "mah": ("bateria", 1),
    "ml": ("volume", 1), "l": ("volume", 1000), "litro": ("volume", 1000), "litros": ("volume", 1000),
    "mg": ("peso", 0.001), "g": ("peso", 1), "gramas": ("peso", 1), "kg": ("peso", 1000), "quilos": ("peso", 1000),
    "pol": ("tela", 1), "polegadas": ("tela", 1), "polegada": ("tela", 1), '"': ("tela", 1), "hz": ("frequência", 1),
    "un": ("quantidade", 1), "und": ("quantidade", 1), "unid": ("quantidade", 1), "unidade": ("quantidade", 1),
    "unidades": ("quantidade", 1), "peca": ("quantidade", 1), "pecas": ("quantidade", 1), "pcs": ("quantidade", 1),
    "pares": ("quantidade", 1), "capsulas": ("quantidade", 1), "comprimidos": ("quantidade", 1),
}
_NUM = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?"
_MEDIDA = re.compile(rf"(?<![\w.,])({_NUM})\s*({'|'.join(sorted(map(re.escape, _UNIDADES), key=len, reverse=True))})(?!\w)")
# "110/220V", "110 ou 220 V": o primeiro número também é voltagem
_VOLTS = re.compile(r"(?<!\d)(110|115|120|127|220|230|240)\s*v?\s*(?:/|-|ou|e)\s*(110|115|120|127|220|230|240)\s*v(?:olts)?(?!\w)")
_IGUAIS = {("voltagem", 110): 127, ("voltagem", 115): 127, ("voltagem", 120): 127, ("voltagem", 230): 220,
           ("voltagem", 240): 220, ("memória", 1024): 1000, ("memória", 2048): 2000, ("memória", 4096): 4000}


def _plano(texto: str) -> str:
    texto = re.sub(r"(\d)\s*[ªº°]", r"\1 ", str(texto or ""))       # "5ª geração" → "5 geração"
    texto = re.sub(r"[™®©]", " ", texto)
    texto = re.sub(r"\bPS(?=\s?\d\b)", "PlayStation ", texto, flags=re.I)
    if not texto.isupper():  # "SE" e "FE" são versão; "se" é a palavra
        texto = re.sub(r"\bse\b", " ", texto)
    texto = re.sub(r"(\w)\+(?!\w)", r"\1 plus ", texto)              # "S24+" → "S24 plus"
    texto = re.sub(r"[”“″]|''", '"', texto)
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"\btp[- ]link\b", "tplink", texto)
    return re.sub(r"\bwi[- ]?fi\b", "wifi", texto).replace("air fryer", "airfryer")


def _numero(texto: str) -> float:
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", texto):
        texto = texto.replace(".", "")
    return float(texto.replace(",", "."))


def _medidas(texto: str) -> tuple[dict, str]:
    """({grandeza: {valores}}, o texto sem as medidas)."""
    achadas = {}

    def anotar(numero, unidade):
        grandeza, fator = _UNIDADES[unidade]
        valor = _numero(numero) * fator
        if grandeza == "peso" and valor <= 5 and unidade == "g":
            return  # rede 4G e 5G
        valor = _IGUAIS.get((grandeza, valor), valor)
        achadas.setdefault(grandeza, set()).add(valor)

    def volts(m):
        anotar(m.group(1), "v")
        anotar(m.group(2), "v")
        return " ; "

    def medida(m):
        anotar(m.group(1), m.group(2))
        return " ; "
    texto = _MEDIDA.sub(medida, _VOLTS.sub(volts, texto))
    if re.search(r"\bbivolt\b", texto):
        achadas.setdefault("voltagem", set()).update({127, 220})
    return achadas, texto


def _palavras(texto: str) -> list:
    """Palavras em ordem, com letra→número separados ("Watch8" → "watch", "8"); "3s" fica inteiro."""
    texto = re.sub(r"([a-z])(?=\d)", r"\1 ", texto)
    return re.findall(r"\d+(?:[.,]\d+)?[a-z]*|[a-z]+|;", texto)


def _marcas(palavras: list) -> set:
    return {_LINHAS.get(w, w) for w in palavras if w in _MARCAS or w in _LINHAS}


def _so_deles(a: set, b: set) -> set:
    """Valores de `a` que não estão em `b` (diferença de até 1% é arredondamento)."""
    return {x for x in a if not any(abs(x - y) <= 0.01 * max(x, y) for y in b)}


def _lista(valores) -> str:
    return "/".join(f"{v:g}" if isinstance(v, float) else str(v) for v in sorted(valores))


def divergencia(nome: str, titulo: str) -> str:
    """Por que o título da loja não é o produto do nome; "" quando os dois batem."""
    med_n, txt_n = _medidas(_plano(nome))
    med_t, txt_t = _medidas(_plano(titulo))
    pal_n, pal_t = _palavras(txt_n), _palavras(txt_t)
    conj_n, conj_t = set(pal_n), set(pal_t)

    marca_n, marca_t = _marcas(pal_n), _marcas(pal_t)
    if marca_n and marca_t and not marca_n & marca_t:
        return f"marca {_lista(marca_n)} x {_lista(marca_t)}"

    # Modelo: cada número do nome tem de estar no título. Depois de "para" é o aparelho compatível
    # ("Capa para iPhone 15"): aí só conta se o título disser outro número para a mesma palavra.
    acessorio = False
    for i, w in enumerate(pal_n):
        if w in ("para", "compativel"):
            acessorio = True
        antes = pal_n[i - 1] if i else ""
        depois = pal_n[i + 1] if i + 1 < len(pal_n) else ""
        if not w[0].isdigit() or w in conj_t or antes in _ANTES_NAO_E_MODELO | {"", ";"} or antes[0].isdigit():
            continue
        if re.fullmatch(r"[345]g", w) or (depois == "em" and w.isdigit()):
            continue  # rede 5G; "4 em 1"
        outros = {pal_t[j + 1] for j in range(len(pal_t) - 1) if pal_t[j] == antes and pal_t[j + 1][0].isdigit()}
        if outros or not acessorio:
            return f"modelo {antes} {w} x {antes + ' ' + _lista(outros) if outros else 'título sem ' + w}"

    # Versão: "Pro" só de um lado. No título, só vale colada no que o nome também diz ("Buds 2 Pro"),
    # porque a descrição da loja usa "max" e "mini" para outras coisas.
    falta = {w for w in conj_n & _VERSOES if w not in conj_t}
    sobra = {w for j, w in enumerate(pal_t) if j and w in _VERSOES and w not in conj_n
             and (pal_t[j - 1] in conj_n and pal_t[j - 1] not in _VAZIAS)}
    if falta or sobra:
        return f"versão {_lista(falta) or 'comum'} x {_lista(sobra) or 'comum'}"

    # Variante: os dois lados dizem a medida e cada um tem um valor que o outro não tem
    for grandeza in med_n.keys() & med_t.keys():
        a, b = _so_deles(med_n[grandeza], med_t[grandeza]), _so_deles(med_t[grandeza], med_n[grandeza])
        if a and b:
            return f"{grandeza} {_lista(a)} x {_lista(b)}"

    # Sem marca em comum e quase nenhuma palavra igual: é outro produto
    def raiz(ws):
        return {w.rstrip("s") for w in ws if w.isalpha() and len(w) > 2 and w not in _VAZIAS}
    a, b = raiz(conj_n), raiz(conj_t)
    if a and b and not marca_n & marca_t and len(a & b) / len(a) < 0.25:
        return "nome e título não têm quase nada em comum"
    return ""
