"""O armazém local: onde as fichas e as fotos ficam enquanto o Drive não entra.

A pasta é `documentos/dados/` (fora do git — tem documento pessoal):

    dados/
      indice.json      ← as fichas (a verdade)
      indice.csv       ← a mesma coisa, legível (abre no Sheets/Calc)
      categorias.json  ← os tipos (os 6 iniciais + os que ele criar)
      fotos/<id>.jpg   ← a foto otimizada de cada documento

Gravação segura: escreve num `.novo` e troca de uma vez (`os.replace`), e guarda
o índice anterior em `.anterior` — se algo der errado no meio, nada fica pela
metade.

Na Parte 4 este módulo ganha um irmão (`Drive`) com a MESMA cara, e o app escolhe
qual usar. Nada aqui sabe de internet.
"""

from __future__ import annotations

import csv
import json
import os
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from . import config, drive, regra, texto

RAIZ_PADRAO = Path(__file__).resolve().parent.parent / "dados"

CABECALHO_CSV = ["id", "data", "tipo", "nome", "valor", "descritivo", "texto",
                 "nome_arquivo", "pdf", "drive_em", "criado_em", "atualizado_em"]


def _agora() -> str:
    return datetime.now().isoformat(timespec="microseconds")


class Local:
    def __init__(self, raiz: Path | str | None = None):
        self.raiz = Path(raiz) if raiz else RAIZ_PADRAO
        self.fotos = self.raiz / "fotos"
        self.pdfs = self.raiz / "pdfs"
        self.indice = self.raiz / "indice.json"
        self.indice_csv = self.raiz / "indice.csv"
        self.categorias_json = self.raiz / "categorias.json"
        self.raiz.mkdir(parents=True, exist_ok=True)
        self.fotos.mkdir(parents=True, exist_ok=True)
        self.pdfs.mkdir(parents=True, exist_ok=True)
        self._cache = {"mtime": None, "fichas": None}

    # ------------------------------------------------------------ leitura

    def _ler_indice(self) -> list[dict]:
        mtime = self.indice.stat().st_mtime if self.indice.exists() else None
        if self._cache["mtime"] == mtime and self._cache["fichas"] is not None:
            return [dict(f) for f in self._cache["fichas"]]
        fichas = []
        if self.indice.exists():
            try:
                dados = json.loads(self.indice.read_text(encoding="utf-8"))
                fichas = list(dados.get("fichas") or [])
            except (json.JSONDecodeError, OSError):
                # Índice corrompido: não finge que está vazio — avisa quem chamou.
                raise RuntimeError(
                    "O índice (%s) está ilegível. A cópia anterior é %s.anterior."
                    % (self.indice, self.indice))
        self._cache = {"mtime": mtime, "fichas": [dict(f) for f in fichas]}
        return fichas

    def fichas(self) -> list[dict]:
        return regra.ordenar(self._ler_indice())

    def achar(self, identificador: str) -> dict | None:
        for f in self._ler_indice():
            if f.get("id") == identificador:
                return dict(f)
        return None

    def total(self) -> int:
        return len(self._ler_indice())

    # ------------------------------------------------------------ gravação

    def _gravar(self, fichas: list[dict]) -> None:
        fichas = regra.ordenar(fichas)
        conteudo = json.dumps({"versao": 1, "atualizado_em": _agora(),
                               "fichas": fichas}, ensure_ascii=False, indent=1)

        novo = self.indice.with_suffix(".json.novo")
        novo.write_text(conteudo, encoding="utf-8")
        if self.indice.exists():
            shutil.copy2(self.indice, self.indice.with_suffix(".json.anterior"))
        os.replace(novo, self.indice)

        self._gravar_csv(fichas)
        self._cache = {"mtime": self.indice.stat().st_mtime,
                       "fichas": [dict(f) for f in fichas]}

    def _gravar_csv(self, fichas: list[dict]) -> None:
        """Cópia legível. `;` e vírgula decimal porque ele abre no Sheets/Calc."""
        novo = self.indice_csv.with_suffix(".csv.novo")
        with open(novo, "w", encoding="utf-8-sig", newline="") as arquivo:
            escritor = csv.writer(arquivo, delimiter=";")
            escritor.writerow(CABECALHO_CSV)
            for f in fichas:
                linha = []
                for c in CABECALHO_CSV:
                    v = f.get(c)
                    if c == "valor" and v not in (None, ""):
                        v = ("%.2f" % float(v)).replace(".", ",")
                    linha.append("" if v is None else v)
                escritor.writerow(linha)
        os.replace(novo, self.indice_csv)

    # ------------------------------------------------------------ categorias

    def categorias(self) -> list[str]:
        """Os tipos que existem hoje. Na primeira vez, semeia com os 6 iniciais."""
        if self.categorias_json.exists():
            try:
                dados = json.loads(self.categorias_json.read_text(encoding="utf-8"))
                lista = [str(c) for c in dados.get("tipos") or [] if str(c).strip()]
                if lista:
                    return lista
            except (json.JSONDecodeError, OSError):
                pass
        lista = list(config.TIPOS)
        self._gravar_categorias(lista)
        return lista

    def _gravar_categorias(self, lista: list[str]) -> None:
        novo = self.categorias_json.with_suffix(".json.novo")
        novo.write_text(json.dumps({"tipos": lista}, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        os.replace(novo, self.categorias_json)

    def adicionar_categoria(self, nome: str) -> bool:
        nome = " ".join(str(nome or "").split())
        if not nome or len(nome) > 40:
            return False
        atuais = self.categorias()
        if regra.limpar(nome) in [regra.limpar(c) for c in atuais]:
            return False
        atuais.append(nome)
        self._gravar_categorias(atuais)
        return True

    # ------------------------------------------------------------ documentos

    def adicionar(self, dados: dict, foto_jpeg: bytes) -> dict:
        """Cria a ficha + grava a foto. `dados` já vem validado e otimizado."""
        identificador = uuid.uuid4().hex[:12]
        caminho = self.fotos / ("%s.jpg" % identificador)
        caminho.write_bytes(foto_jpeg)

        existentes = {str(f.get("nome_arquivo") or "") for f in self._ler_indice()}
        ficha = {
            "id": identificador,
            "data": dados["data"],
            "tipo": dados["tipo"],
            "nome": dados["nome"],
            "valor": dados.get("valor"),
            "descritivo": dados.get("descritivo") or "",
            "texto": dados.get("texto") or "",
            "nome_arquivo": regra.nome_arquivo(dados, existentes),
            "foto": "%s.jpg" % identificador,
            "pdf": "",
            "criado_em": _agora(),
            "atualizado_em": _agora(),
        }
        ficha["pdf"] = self._gerar_pdf(foto_jpeg, ficha)
        fichas = self._ler_indice()
        fichas.append(ficha)
        self._gravar(fichas)
        return ficha

    def atualizar(self, ficha: dict, foto_jpeg: bytes | None = None) -> dict:
        """Grava as mudanças. Se veio foto nova, troca o arquivo."""
        fichas = self._ler_indice()
        for i, atual in enumerate(fichas):
            if atual.get("id") != ficha.get("id"):
                continue
            if atual.get("atualizado_em") != ficha.get("atualizado_em"):
                raise RuntimeError("Esta ficha mudou em outro lugar — recarregue e "
                                   "confira antes de gravar por cima.")

            nova = dict(atual)
            for campo in ("data", "tipo", "nome", "valor", "descritivo", "texto"):
                if campo in ficha:
                    nova[campo] = ficha[campo]

            if foto_jpeg:
                (self.fotos / atual["foto"]).write_bytes(foto_jpeg)

            # O nome do arquivo acompanha os campos (menos ele mesmo).
            existentes = {str(f.get("nome_arquivo") or "") for f in fichas
                          if f.get("id") != nova["id"]}
            novo_nome = regra.nome_arquivo(nova, existentes)
            if novo_nome != nova.get("nome_arquivo"):
                nova["nome_arquivo"] = novo_nome

            nova["atualizado_em"] = _agora()
            nova["pdf"] = self._gerar_pdf(self._bytes_da_foto(nova), nova)
            fichas[i] = nova
            self._gravar(fichas)
            return nova
        raise RuntimeError("Não achei esta ficha no índice (foi apagada?).")

    def apagar(self, identificador: str) -> bool:
        fichas = self._ler_indice()
        restantes = []
        apagou = False
        for f in fichas:
            if f.get("id") == identificador:
                apagou = True
                arquivo = self.fotos / str(f.get("foto") or "")
                if f.get("foto") and arquivo.exists():
                    arquivo.unlink()
                pdf = self.pdfs / str(f.get("pdf") or "")
                if f.get("pdf") and pdf.exists():
                    pdf.unlink()
            else:
                restantes.append(f)
        if apagou:
            self._gravar(restantes)
        return apagou

    def _bytes_da_foto(self, ficha: dict) -> bytes:
        caminho = self.fotos / str(ficha.get("foto") or "")
        return caminho.read_bytes() if caminho.is_file() else b""

    def _gerar_pdf(self, jpeg: bytes, ficha: dict) -> str:
        """Gera o PDF (foto + ficha + texto). Falhou? A ficha fica sem PDF.

        O documento **nunca** se perde por causa do PDF: se der erro, o app segue
        com a foto e a ficha, e avisa que o PDF não saiu (`pdf` vazio).
        """
        if not jpeg:
            return ""
        try:
            destino = self.pdfs / ("%s.pdf" % ficha["id"])
            texto.gerar_pdf(jpeg, ficha, destino)
            return destino.name
        except Exception:                       # noqa: BLE001 — PDF não derruba o cadastro
            return ""

    def caminho_pdf(self, ficha: dict) -> Path | None:
        caminho = self.pdfs / str(ficha.get("pdf") or "")
        return caminho if ficha.get("pdf") and caminho.is_file() else None

    def caminho_foto(self, ficha: dict) -> Path | None:
        caminho = self.fotos / str(ficha.get("foto") or "")
        return caminho if caminho.is_file() else None

    def tamanho_dados(self) -> tuple[int, int]:
        """(quantos documentos, quantos bytes de foto) — para o aviso de espaço."""
        fichas = self._ler_indice()
        total = 0
        for f in fichas:
            caminho = self.fotos / str(f.get("foto") or "")
            if caminho.is_file():
                total += caminho.stat().st_size
        return len(fichas), total


LEIAME = """Esta pasta guarda os documentos do app Documentos (Apps Hamilton).

- Cada documento tem dois arquivos com o mesmo nome: a foto (.jpg) e um PDF
  com a foto, a ficha e o texto lido da foto (por isso a busca do Drive acha
  por palavra dentro do documento).
- Os arquivos que começam com "_" são do próprio app: _indice.json e
  _indice.csv têm a lista das fichas; _categorias.json tem os tipos.
- Não precisa organizar nada à mão: o app cuida dos nomes.
- A pasta pode ser aberta no computador, no celular e no site do app.
"""


class Espelho(Local):
    """O armazém de verdade: grava no PC (rápido) e espelha no Google Drive.

    O PC é o **cache**; o Drive é o que sobrevive. Cada gravação faz, nesta
    ordem:

    1. grava local (foto, PDF, índice) — **isso nunca falha por causa da rede**;
    2. sobe, numa chamada só, foto + PDF + índice + categorias;
    3. marca a ficha como "no Drive".

    Se a internet cair no meio, o documento **não se perde**: vale no PC e o id
    entra em `pendentes.json`, que o `sincronizar()` reenvia depois (na abertura
    do app e no botão "Enviar pendentes agora").

    Ao abrir numa máquina nova (ex.: o app publicado), o índice do Drive é
    **juntado** com o do PC (`regra.juntar`): fica a versão mais nova de cada
    ficha e nada que só exista num lado se perde.
    """

    def __init__(self, raiz: Path | str | None = None, nuvem=None):
        super().__init__(raiz)
        self.nuvem = nuvem if nuvem is not None else drive.Rclone()
        self.pendentes_json = self.raiz / "pendentes.json"
        self.erro_nuvem = ""
        self.motivo = ""

    # ------------------------------------------------------------ pendentes

    def _ler_pendentes(self) -> dict:
        try:
            dados = json.loads(self.pendentes_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            dados = {}
        return {"subir": list(dados.get("subir") or []),
                "apagar": list(dados.get("apagar") or []),
                "indice": bool(dados.get("indice"))}

    def _gravar_pendentes(self, dados: dict) -> None:
        novo = self.pendentes_json.with_suffix(".json.novo")
        novo.write_text(json.dumps(dados, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        os.replace(novo, self.pendentes_json)

    def _anotar(self, tipo: str, valor) -> None:
        dados = self._ler_pendentes()
        if tipo == "indice":
            dados["indice"] = True
        elif valor not in dados[tipo]:
            dados[tipo].append(valor)
        self._gravar_pendentes(dados)

    def _desanotar(self, tipo: str, valor) -> None:
        dados = self._ler_pendentes()
        if tipo == "indice":
            dados["indice"] = False
        elif valor in dados[tipo]:
            dados[tipo].remove(valor)
        self._gravar_pendentes(dados)

    def pendentes(self) -> int:
        dados = self._ler_pendentes()
        return len(dados["subir"]) + len(dados["apagar"]) + (1 if dados["indice"] else 0)

    # ------------------------------------------------------------ nomes

    @staticmethod
    def nome_pdf(ficha: dict) -> str:
        return str(ficha.get("nome_arquivo") or "").replace(".jpg", ".pdf")

    def _arquivos(self, ficha: dict) -> list[tuple[Path, str]]:
        pares = []
        foto = self.caminho_foto(ficha)
        if foto:
            pares.append((foto, str(ficha.get("nome_arquivo") or foto.name)))
        pdf = self.caminho_pdf(ficha)
        if pdf:
            pares.append((pdf, self.nome_pdf(ficha)))
        return pares

    # ------------------------------------------------------------ Drive

    def _marcar_no_drive(self, identificador: str, quando: str = "") -> None:
        """Anota na ficha a hora em que ela chegou ao Drive (vazio = pendente)."""
        fichas = self._ler_indice()
        mudou = False
        for f in fichas:
            if f.get("id") == identificador and (f.get("drive_em") or "") != quando:
                f["drive_em"] = quando
                mudou = True
        if mudou:
            self._gravar(fichas)

    def _publicar(self, ficha: dict | None = None) -> bool:
        """Manda para o Drive, numa chamada só, o que mudou.

        Vai numa pasta de preparo (`dados/.para-o-drive`) e sobe de uma vez: a
        foto e o PDF (se veio `ficha`) mais o índice e as categorias. Uma
        conversa só com o Google em vez de cinco — cada uma custa segundos.

        Falhou? Fica pendente e o app avisa; o documento **não se perde**, porque
        ele já está gravado no PC.
        """
        preparo = self.raiz / ".para-o-drive"
        preparo.mkdir(parents=True, exist_ok=True)
        for velho in preparo.iterdir():
            if velho.is_file():
                velho.unlink()

        # A marca "no Drive" entra no índice que está subindo; se a subida
        # falhar, ela é desfeita (o documento volta a "pendente").
        if ficha is not None:
            self._marcar_no_drive(ficha["id"], _agora())
            for origem, nome in self._arquivos(ficha):
                shutil.copy2(origem, preparo / nome)
        for local in (self.indice, self.indice_csv, self.categorias_json):
            if local.is_file():
                shutil.copy2(local, preparo / ("_" + local.name))

        try:
            self.nuvem.criar_pasta()
            self.nuvem.subir_pasta(preparo)
        except Exception as erro:                     # noqa: BLE001 — rede é instável
            self.erro_nuvem = str(erro)
            if ficha is not None:
                self._marcar_no_drive(ficha["id"], "")
                self._anotar("subir", ficha["id"])
            self._anotar("indice", True)
            return False
        finally:
            for arquivo in preparo.iterdir():
                if arquivo.is_file():
                    arquivo.unlink()

        self.erro_nuvem = ""
        if ficha is not None:
            self._desanotar("subir", ficha["id"])
        self._desanotar("indice", True)
        return True

    def _apagar_na_nuvem(self, ficha: dict) -> None:
        """Apaga os dois arquivos do documento no Drive (pelo nome que ele tinha)."""
        for nome in (str(ficha.get("nome_arquivo") or ""), self.nome_pdf(ficha)):
            if not nome:
                continue
            try:
                self.nuvem.apagar(nome)
                self._desanotar("apagar", nome)
            except Exception:                         # noqa: BLE001
                self._anotar("apagar", nome)

    # ------------------------------------------------------------ documentos

    def adicionar(self, dados: dict, foto_jpeg: bytes) -> dict:
        ficha = super().adicionar(dados, foto_jpeg)
        self._publicar(ficha)
        return self.achar(ficha["id"]) or ficha

    def atualizar(self, ficha: dict, foto_jpeg: bytes | None = None) -> dict:
        antiga = self.achar(str(ficha.get("id") or "")) or {}
        nova = super().atualizar(ficha, foto_jpeg)
        # Nome mudou (nome/valor/data/tipo)? No Drive, o antigo sai e o novo entra.
        if antiga and str(antiga.get("nome_arquivo") or "") != str(nova.get("nome_arquivo") or ""):
            self._apagar_na_nuvem(antiga)
        self._publicar(nova)
        return self.achar(nova["id"]) or nova

    def apagar(self, identificador: str) -> bool:
        ficha = self.achar(identificador) or {}
        apagou = super().apagar(identificador)
        if apagou:
            if ficha:
                self._apagar_na_nuvem(ficha)
            self._publicar()
        return apagou

    # ------------------------------------------------------------ sincronizar

    def sincronizar(self) -> int:
        """Tenta de novo tudo o que ficou pendente. Devolve quantos restaram."""
        dados = self._ler_pendentes()
        for identificador in list(dados["subir"]):
            ficha = self.achar(identificador)
            if ficha is None:                         # foi apagado antes de subir
                self._desanotar("subir", identificador)
                continue
            self._publicar(ficha)
        for nome in list(dados["apagar"]):
            try:
                self.nuvem.apagar(nome)
                self._desanotar("apagar", nome)
            except Exception:                         # noqa: BLE001
                pass
        # Depois de qualquer reenvio o índice sobe de novo, senão o outro
        # aparelho ficaria com uma lista velha.
        if self._ler_pendentes()["indice"] or dados["apagar"]:
            self._publicar()
        return self.pendentes()

    # ------------------------------------------------------------ abertura

    def preparar(self) -> dict:
        """Chamado pelo app ao abrir: pasta, índice do Drive, pendentes.

        Devolve `{'ok': bool, 'motivo': str, 'espaco': {...}}` — a tela usa isso
        para dizer se o Drive está ligado e quanto espaço sobrou.
        """
        ok, motivo = self.nuvem.disponivel()
        self.motivo = motivo
        if not ok:
            return {"ok": False, "motivo": motivo, "espaco": {}}

        try:
            self.nuvem.criar_pasta()
            self._juntar_indice()
            self._posta_o_leia_me()
        except Exception as erro:                     # noqa: BLE001
            self.erro_nuvem = str(erro)
            self.motivo = str(erro)
            return {"ok": False, "motivo": str(erro), "espaco": {}}

        self.sincronizar()
        try:
            espaco = self.nuvem.espaco()
        except Exception:                             # noqa: BLE001
            espaco = {}
        return {"ok": True, "motivo": "", "espaco": espaco}

    def _juntar_indice(self) -> None:
        """Junta o índice do Drive com o do PC (a versão mais nova de cada ficha)."""
        temporario = self.raiz / "indice.do-drive.json"
        if not self.nuvem.baixar("_indice.json", temporario):
            return                                        # primeira vez: nada lá
        try:
            dados = json.loads(temporario.read_text(encoding="utf-8"))
            do_drive = list(dados.get("fichas") or [])
        except (json.JSONDecodeError, OSError):
            do_drive = []
        finally:
            temporario.unlink(missing_ok=True)

        no_pc = self._ler_indice()
        juntas, so_no_pc = regra.juntar(no_pc, do_drive)
        for identificador in so_no_pc:
            self._anotar("subir", identificador)         # cadastrado sem internet
        if juntas != no_pc:
            self._gravar(juntas)                         # grava PC + CSV
        if juntas != do_drive:
            self._publicar()

        # Também traz de volta os tipos criados no outro lado.
        categorias_drive = self.raiz / "categorias.do-drive.json"
        if self.nuvem.baixar("_categorias.json", categorias_drive):
            try:
                dados = json.loads(categorias_drive.read_text(encoding="utf-8"))
                tipos = [str(t) for t in dados.get("tipos") or [] if str(t).strip()]
                if tipos:
                    atuais = self.categorias()
                    novos = [t for t in tipos
                             if regra.limpar(t) not in [regra.limpar(c) for c in atuais]]
                    if novos:
                        self._gravar_categorias(atuais + novos)
            except (json.JSONDecodeError, OSError):
                pass
            finally:
                categorias_drive.unlink(missing_ok=True)

    def _posta_o_leia_me(self) -> None:
        if not self.nuvem.existe("_leia-me.txt"):
            arquivo = self.raiz / "_leia-me.txt"
            arquivo.write_text(LEIAME, encoding="utf-8")
            self.nuvem.subir(arquivo, "_leia-me.txt")

    # ------------------------------------------------------------ folgados

    def miniatura(self, ficha: dict) -> Path | None:
        """A foto que já está no PC — a lista não baixa uma a uma do Drive."""
        return Local.caminho_foto(self, ficha)

    def caminho_foto(self, ficha: dict) -> Path | None:
        """Se a foto não está no PC (máquina nova), tenta trazer do Drive."""
        caminho = Local.caminho_foto(self, ficha)
        if caminho:
            return caminho
        nome = str(ficha.get("nome_arquivo") or "")
        if not nome:
            return None
        try:
            if self.nuvem.baixar(nome, self.fotos / str(ficha.get("foto"))):
                return Local.caminho_foto(self, ficha)
        except Exception:                             # noqa: BLE001
            return None
        return None

    def caminho_pdf(self, ficha: dict) -> Path | None:
        caminho = Local.caminho_pdf(self, ficha)
        if caminho:
            return caminho
        nome = self.nome_pdf(ficha)
        if not nome:
            return None
        try:
            if self.nuvem.baixar(nome, self.pdfs / str(ficha.get("pdf"))):
                return Local.caminho_pdf(self, ficha)
        except Exception:                             # noqa: BLE001
            return None
        return None
