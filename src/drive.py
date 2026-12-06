"""O Google Drive, do jeito mais simples que funciona aqui: pelo `rclone`.

**Por que rclone e não a API do Google:** a conta de serviço do Google **não tem
cota** de Drive (lição 26/31) e não consegue criar nem subir arquivo. Quem pode
subir é a **chave do dono** — que já está configurada no `rclone` como o remoto
`floradrive` (a mesma que o backup da casa usa). Reaproveitar essa chave evita
pedir ao Hamilton mais uma autorização no navegador.

**Nada aqui é chamado no import:** só quando o app precisa. Assim os testes
rodam sem rede e o app abre mesmo com a internet caída.

Este módulo **não sabe** de fichas nem de índice — só copia, apaga, lista e
pergunta o espaço. A regra fica no `armazem.Espelho`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import config

PASTA_PADRAO = config.PASTA_DRIVE
PASTA_TESTE = "_teste-do-app"


class DriveIndisponivel(RuntimeError):
    """O rclone não está instalado, ou o remoto configurado não existe."""

    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


def _binario() -> str:
    caminho = shutil.which("rclone")
    if not caminho:
        raise DriveIndisponivel(
            "o programa que fala com o Drive (rclone) não está instalado nesta máquina.")
    return caminho


def _config() -> list[str]:
    """Argumentos `--config` quando a chave vem dos *Secrets* (app publicado).

    No PC existe `~/.config/rclone/rclone.conf`. Na nuvem não existe: o app
    recebe o conteúdo pela variável `DOCUMENTOS_RCLONE_CONF` (preenchida pelo
    `app.py` a partir de `st.secrets["rclone_conf"]`) e o grava num arquivo
    temporário só para o rclone ler.
    """
    if (Path.home() / ".config" / "rclone" / "rclone.conf").is_file():
        return []
    conteudo = os.environ.get("DOCUMENTOS_RCLONE_CONF", "").strip()
    if not conteudo:
        return []
    destino = Path(tempfile.gettempdir()) / "documentos-rclone.conf"
    if not destino.is_file() or destino.read_text(encoding="utf-8") != conteudo:
        destino.write_text(conteudo, encoding="utf-8")
        destino.chmod(0o600)
    return ["--config", str(destino)]


def _rodar(*argumentos: str, timeout: int = 120) -> subprocess.CompletedProcess:
    """Roda o rclone e devolve a saída. Erro do rclone vira exceção com o motivo."""
    comando = [_binario(), *_config(), *argumentos]
    try:
        saida = subprocess.run(comando, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as erro:
        raise DriveIndisponivel("o Drive demorou demais para responder.") from erro
    except OSError as erro:
        raise DriveIndisponivel("não consegui executar o rclone: %s" % erro) from erro
    if saida.returncode != 0:
        motivo = (saida.stderr or "").strip().splitlines()
        # A primeira linha útil costuma ser o motivo de verdade; o resto é ruído.
        raise DriveIndisponivel("o Drive recusou: %s"
                                % (" / ".join(motivo[-2:]) or "erro desconhecido"))
    return saida


class Rclone:
    """O Drive visto como uma pasta: subir, baixar, apagar, listar, espaço."""

    def __init__(self, remoto: str = config.DRIVE_REMOTO, pasta: str = PASTA_PADRAO):
        self.remoto = remoto
        self.pasta = pasta

    # ------------------------------------------------------------ nomes

    def _alvo(self, nome: str = "") -> str:
        nome = str(nome or "").strip("/")
        base = "%s:%s" % (self.remoto, self.pasta)
        return base + ("/" + nome if nome else "")

    # ------------------------------------------------------------ estado

    def disponivel(self) -> tuple[bool, str]:
        """(está tudo pronto?, motivo em português se não estiver)."""
        try:
            saida = _rodar("listremotes", timeout=30)
        except DriveIndisponivel as erro:
            return False, erro.motivo
        nomes = [l.strip() for l in (saida.stdout or "").splitlines() if l.strip()]
        if self.remoto + ":" not in nomes:
            return False, ("o Drive não está configurado (o rclone não conhece o "
                           "remoto “%s”)." % self.remoto)
        return True, ""

    def criar_pasta(self) -> None:
        _rodar("mkdir", self._alvo(), timeout=60)

    # ------------------------------------------------------------ arquivos

    def subir(self, origem: Path | str, nome: str) -> None:
        _rodar("copyto", str(origem), self._alvo(nome), timeout=180)

    def subir_pasta(self, pasta: Path | str) -> None:
        """Sobe tudo o que está numa pasta, numa chamada só.

        É o que deixa um documento novo no Drive em **uma** conversa com o
        Google (foto + PDF + índice) em vez de cinco — cada conversa custa
        alguns segundos de rede.
        """
        _rodar("copy", str(pasta), self._alvo(), "--transfers", "4", timeout=300)

    def baixar(self, nome: str, destino: Path | str) -> bool:
        """True se baixou; False se o arquivo não existe lá (não é erro)."""
        if not self.existe(nome):
            return False
        Path(destino).parent.mkdir(parents=True, exist_ok=True)
        _rodar("copyto", self._alvo(nome), str(destino), timeout=180)
        return True

    def existe(self, nome: str) -> bool:
        try:
            _rodar("lsf", self._alvo(nome), timeout=30)
            return True
        except DriveIndisponivel:
            # `lsf` de um arquivo que não existe devolve erro — é o "não existe".
            return False

    def apagar(self, nome: str) -> bool:
        """Apaga de verdade (não manda para a lixeira, que continuaria contando)."""
        try:
            _rodar("deletefile", "--drive-use-trash=false", self._alvo(nome), timeout=90)
            return True
        except DriveIndisponivel:
            return False

    def listar(self) -> list[str]:
        saida = _rodar("lsf", "--files-only", self._alvo(), timeout=30)
        return [l.strip() for l in (saida.stdout or "").splitlines() if l.strip()]

    def espaco(self) -> dict:
        """{'total','used','free','other'} em bytes — para o aviso de 'Drive cheio'."""
        saida = _rodar("about", self._alvo(), "--json", timeout=30)
        try:
            dados = json.loads(saida.stdout or "{}")
        except json.JSONDecodeError:
            return {}
        return {chave: int(dados.get(chave) or 0)
                for chave in ("total", "used", "free", "other")}

    def apagar_pasta(self) -> None:
        """Só para o teste real: apaga a pasta inteira (vai para a lixeira do
        Drive, que o dono pode esvaziar; nenhum documento de verdade mora lá)."""
        _rodar("purge", self._alvo(), timeout=120)
