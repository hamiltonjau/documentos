"""A regra do Documentos — funções puras, sem internet e sem tela.

Tudo que dá para testar sozinho mora aqui: aceitar/recusar ficha, virar nome de
arquivo, ler valor em reais, procurar texto. O `app.py` e o `armazem.py` só
chamam estas funções.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

# Campos que a ficha tem. `texto` é o que a leitura da foto vai preencher
# (Parte 3) — já existe aqui vazio para o índice não mudar de forma.
CAMPOS = ("id", "data", "tipo", "nome", "valor", "descritivo", "texto",
          "nome_arquivo", "foto", "pdf", "drive_em", "criado_em", "atualizado_em")

# ------------------------------------------------------------------ texto


def limpar(s: object) -> str:
    """Minúsculo e sem acento — é assim que a busca compara."""
    s = str(s if s is not None else "")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.lower().strip()


def _sem_acento(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def achar(termo: str, ficha: dict) -> bool:
    """A busca procura em TODOS os campos — inclusive o texto lido da foto."""
    alvo = limpar(termo)
    if not alvo:
        return True
    # Cada palavra digitada tem de aparecer em algum lugar do conjunto.
    tudo = limpar(" ".join(str(ficha.get(c) or "") for c in
                           ("data", "tipo", "nome", "descritivo", "texto")))
    if ficha.get("valor") not in (None, ""):
        tudo += " " + limpar(formatar_reais(ficha["valor"]))
        tudo += " " + limpar(_bruto(ficha["valor"]))
    return all(p in tudo for p in alvo.split())


# ---------------------------------------------------------------- valor


def _bruto(valor) -> str:
    """45.9 -> '45,90' (sem o R$)."""
    try:
        return ("%.2f" % float(valor)).replace(".", ",")
    except (TypeError, ValueError):
        return ""


def valor_digitavel(valor) -> str:
    """O que vai dentro da caixa de valor na hora de editar ('45,90')."""
    return _bruto(valor)


def formatar_reais(valor) -> str:
    if valor in (None, ""):
        return "—"
    try:
        # 1234.5 -> "1,234.50" (milhar com vírgula, decimal com ponto)
        #        -> "1X234.50" -> "1X234,50" -> "1.234,50"
        bruto = "{:,.2f}".format(float(valor))
        return "R$ " + bruto.replace(",", "X").replace(".", ",").replace("X", ".")
    except (TypeError, ValueError):
        return "—"


def ler_valor(texto) -> float | None:
    """Lê do jeito que o Hamilton digita: '45,90', 'R$ 1.234,56', '45.9', ''.

    Devolve None para vazio. Levanta ValueError quando não dá para entender —
    melhor recusar do que gravar valor errado.
    """
    if texto is None:
        return None
    s = str(texto).strip().replace("R$", "").replace("r$", "").replace(" ", "")
    if not s:
        return None

    if "," in s:                      # 1.234,56 -> 1234.56
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") > 1:            # 1.234.567 -> 1234567
        s = s.replace(".", "")
    elif "." in s:
        partes = s.split(".")
        if all(len(p) == 3 for p in partes[1:]):   # 1.234 = mil duzentos e trinta e quatro
            s = "".join(partes)

    if not re.fullmatch(r"-?\d+(\.\d{1,2})?", s):
        raise ValueError("valor não entendido: %r" % texto)
    return round(float(s), 2)


# ---------------------------------------------------------------- arquivo


def _pedaco(texto: str, limite: int = 40) -> str:
    """Vira pedaço seguro de nome de arquivo: sem acento, sem espaço, sem /."""
    s = _sem_acento(str(texto or "")).replace("º", "").replace("ª", "")
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")
    if len(s) > limite:
        s = s[:limite].rstrip("-")
    return s or "sem-nome"


def nome_arquivo(ficha: dict, existentes: set[str] | None = None) -> str:
    """`2026-12-06_Recibo_Farmacia-Sao-Joao_45-90.jpg` (sem repetir).

    O nome já diz o que é — é o que o Hamilton vê direto no Google Drive.
    """
    existentes = existentes or set()
    data = str(ficha.get("data") or "").strip() or date.today().isoformat()
    tipo = _pedaco(ficha.get("tipo") or "Outros", 20)
    nome = _pedaco(ficha.get("nome") or "", 40)
    valor = _bruto(ficha.get("valor")).replace(",", "-") if ficha.get("valor") not in (
        None, "") else ""

    base = "%s_%s_%s" % (data, tipo, nome)
    if valor:
        base += "_" + valor

    candidato = base + ".jpg"
    n = 2
    while candidato in existentes:
        candidato = "%s-%d.jpg" % (base, n)
        n += 1
    return candidato


# ---------------------------------------------------------------- ficha


def validar(data, tipo: str, nome: str, valor_texto, descritivo: str,
            tem_foto: bool, tipos_validos=()) -> list[str]:
    """Devolve a lista de problemas (vazia = pode gravar)."""
    erros = []
    if not tem_foto:
        erros.append("Falta a foto do documento.")
    if not isinstance(data, date):
        erros.append("A data está vazia ou inválida.")
    else:
        if data > date.today():
            erros.append("A data está no futuro — confira.")
    if not str(tipo or "").strip():
        erros.append("Escolha o tipo do documento.")
    elif tipos_validos and tipo not in tipos_validos:
        erros.append("Tipo desconhecido: %s." % tipo)
    if not str(nome or "").strip():
        erros.append("Falta o nome (quem emitiu: farmácia, médico, laboratório…).")
    try:
        ler_valor(valor_texto)
    except ValueError:
        erros.append("O valor não foi entendido — use 45,90 ou deixe vazio.")
    if len(str(descritivo or "")) > 2000:
        erros.append("O descritivo está grande demais (máximo 2000 caracteres).")
    return erros


def ordenar(fichas: list[dict]) -> list[dict]:
    """Mais novo primeiro: pela data do documento e, no empate, pela criação."""
    return sorted(fichas, key=lambda f: (str(f.get("data") or ""),
                                         str(f.get("criado_em") or "")),
                  reverse=True)


def anos(fichas: list[dict]) -> list[str]:
    """Anos que existem, do mais novo para o mais velho (para o filtro)."""
    vistos = {str(f.get("data") or "")[:4] for f in fichas}
    return sorted((a for a in vistos if a.isdigit()), reverse=True)


def filtrar(fichas: list[dict], termo: str = "", tipo: str = "Todos",
            ano: str = "Todos", mes: str = "Todos") -> list[dict]:
    """Aplica tudo de uma vez e devolve já ordenado."""
    saida = []
    for f in fichas:
        if tipo not in ("Todos", "", None) and f.get("tipo") != tipo:
            continue
        if ano not in ("Todos", "", None) and str(f.get("data") or "")[:4] != ano:
            continue
        if mes not in ("Todos", "", None) and str(f.get("data") or "")[5:7] != mes:
            continue
        if not achar(termo, f):
            continue
        saida.append(f)
    return ordenar(saida)


MESES = {"01": "janeiro", "02": "fevereiro", "03": "março", "04": "abril",
         "05": "maio", "06": "junho", "07": "julho", "08": "agosto",
         "09": "setembro", "10": "outubro", "11": "novembro", "12": "dezembro"}


def data_legivel(iso: str) -> str:
    """2026-12-06 -> 06/12/2026 (o jeito que ele lê)."""
    s = str(iso or "")
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return "%s/%s/%s" % (s[8:10], s[5:7], s[0:4])
    return s or "—"


# ---------------------------------------------------------------- junção


def juntar(no_pc: list[dict], no_drive: list[dict]) -> tuple[list[dict], list[str]]:
    """Une as fichas do PC com as do Drive, pelo `id`.

    Regra: **a versão mais nova vence** (quem tem `atualizado_em` maior) — é o
    que faz "editar no celular" aparecer no PC e vice-versa. Ficha que só existe
    num lado **não se perde** (a mais nova é, no caso, a única).

    Devolve `(fichas, ids_que_só_existem_no_pc)`; esses ids precisam ser enviados
    ao Drive (provavelmente foram cadastrados sem internet).
    """
    por_id: dict[str, dict] = {}
    for ficha in no_pc:
        por_id[str(ficha.get("id") or "")] = dict(ficha)
    so_no_pc = set(por_id) - {str(f.get("id") or "") for f in no_drive}

    for ficha in no_drive:
        ident = str(ficha.get("id") or "")
        atual = por_id.get(ident)
        if atual is None:
            por_id[ident] = dict(ficha)
        elif str(ficha.get("atualizado_em") or "") > str(atual.get("atualizado_em") or ""):
            por_id[ident] = dict(ficha)

    fichas = sorted(por_id.values(), key=lambda f: (str(f.get("data") or ""),
                                                    str(f.get("criado_em") or "")),
                    reverse=True)
    return fichas, sorted(so_no_pc - {""})
