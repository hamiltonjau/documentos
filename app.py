"""Documentos — acabar com o papel: foto + ficha + busca, no Google Drive.

Rode:  ./.venv/bin/python -m streamlit run app.py --server.port 8690

PARTE 3 (06/12/2026): leitura do texto da foto (Tesseract) + PDF pesquisável
(foto + ficha + texto). O Google Drive entra na Parte 4. Plano em PLANO.md.
"""

import hashlib
import hmac
import os
import traceback
from datetime import date

import streamlit as st

try:
    from src import armazem as arm
    from src import config, imagem, regra, texto
except Exception:
    st.set_page_config(page_title="Documentos (erro)", page_icon="🗂️")
    st.error("**Não consegui carregar o app.** Se você é o Hamilton, me mande este texto:")
    st.code(traceback.format_exc())
    st.stop()

st.set_page_config(page_title=config.NOME, page_icon=config.EMOJI, layout="centered")

CSS = """
<style>
  .block-container { max-width: 780px; padding-top: 1.2rem; padding-bottom: 3rem; }
  h1, h2, h3 { letter-spacing: -.2px; }
  div[data-testid="stVerticalBlockBorderWrapper"] { border-radius: 14px; }
  .stButton button, .stFormSubmitButton button { border-radius: 10px; }
  .meta { color: #6b7280; font-size: .84rem; margin: 0; }
  .tipo { display: inline-block; padding: 1px 9px; border-radius: 999px;
          background: #eef2ff; color: #3730a3; font-size: .76rem; font-weight: 600;
          letter-spacing: .2px; }
  .valor { font-weight: 700; color: #047857; }
  div[data-testid="stHorizontalBlock"] div[data-testid="stImage"] img {
    border-radius: 8px; object-fit: cover; }
  [class*="st-key-acao"] button {
    padding: .15rem .5rem !important; min-height: 2rem !important; }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


# --------------------------------------------------------------- 🔐 senha

def exigir_senha() -> None:
    """Porta de entrada. A senha vive em st.secrets — nunca no código.

    O app será publicado na internet (Parte 5): sem esta trava, qualquer um com o
    link veria exames e receitas. Fail-closed: sem senha configurada, não abre.
    """
    try:
        senha_certa = str(st.secrets.get("senha", "") or "")
    except Exception:
        senha_certa = ""

    if not senha_certa:
        st.error(
            "🔐 **App bloqueado — a senha ainda não foi configurada.**\n\n"
            "Defina `senha` em `st.secrets`:\n\n"
            "```toml\nsenha = \"sua_senha_aqui\"\n```\n\n"
            "- **No PC:** arquivo `.streamlit/secrets.toml`\n"
            "- **No Streamlit Cloud:** painel do app → *Settings* → *Secrets*"
        )
        st.stop()

    if st.session_state.get("autorizado"):
        return

    st.markdown("## 🗂️ Documentos")
    st.caption("Seus papéis em foto, com busca. Informe a senha para entrar.")
    with st.form("login"):
        tentativa = st.text_input("Senha", type="password")
        entrou = st.form_submit_button("Entrar", type="primary", width="stretch")
    if entrou:
        if hmac.compare_digest(str(tentativa), senha_certa):
            st.session_state["autorizado"] = True
            st.rerun()
        else:
            st.error("Senha incorreta.")
    st.stop()


exigir_senha()

# ------------------------------------------------------------------ armazém

# Nuvem: a chave do Drive está nos Secrets (nunca no código nem no repositório).
# No PC ela não existe — quem manda é o ~/.config/rclone/rclone.conf.
if not os.environ.get("DOCUMENTOS_RCLONE_CONF"):
    try:
        _chave_drive = str(st.secrets.get("rclone_conf", "") or "")
    except Exception:
        _chave_drive = ""
    if _chave_drive.strip():
        os.environ["DOCUMENTOS_RCLONE_CONF"] = _chave_drive

try:
    deposito = arm.Espelho()
except Exception:
    st.error("**Não consegui abrir a pasta dos documentos.**")
    st.code(traceback.format_exc())
    st.stop()

# Conversa com o Drive uma vez por sessão: pasta, índice do Drive, pendentes.
# (`st.runtime.exists()` = falso quando o arquivo é importado por um teste, fora
# do `streamlit run`; assim o teste nunca fala com a internet sem querer.)
if "drive" not in st.session_state:
    if st.runtime.exists():
        with st.spinner("Falando com o Google Drive…"):
            st.session_state["drive"] = deposito.preparar()
    else:
        st.session_state["drive"] = {"ok": False, "motivo": "fora do app",
                                     "espaco": {}}
estado_drive = st.session_state["drive"]

try:
    fichas = deposito.fichas()
    categorias = deposito.categorias()
except Exception:
    st.error("**Não consegui ler o índice dos documentos.** O arquivo pode ter sido "
             "mexido na mão ou está corrompido — a cópia anterior está em "
             "`dados/indice.json.anterior`.")
    st.code(traceback.format_exc())
    st.stop()

if flash := st.session_state.pop("flash", None):
    st.success(flash)


# ---------------------------------------------------------------- leitura

@st.cache_data(show_spinner=False, max_entries=12)
def _otimizar(assinatura: str, conteudo: bytes) -> bytes:
    return imagem.otimizar(conteudo, config.FOTO_MAX_LADO, config.FOTO_QUALIDADE)


@st.cache_data(show_spinner=False, max_entries=24)
def _ler_texto(assinatura: str, jpeg: bytes) -> tuple[str, str]:
    """(texto, erro). O erro vem como texto para a tela avisar sem derrubar."""
    try:
        return texto.ler_texto(jpeg), ""
    except Exception as erro:                    # noqa: BLE001 — a tela mostra
        return "", str(erro)


TEM_LEITOR = texto.tesseract_instalado()

# --------------------------------------------------------------- diálogos


def _abrir(qual: str, identificador: str) -> None:
    st.session_state["mostrar"] = (qual, identificador)
    st.rerun()


def _ficha_ou_aviso(identificador: str):
    ficha = deposito.achar(identificador)
    if not ficha:
        st.warning("Esta ficha não existe mais.")
    return ficha


@st.dialog("Documento", width="large")
def ver(identificador: str) -> None:
    ficha = _ficha_ou_aviso(identificador)
    if not ficha:
        return
    caminho = deposito.caminho_foto(ficha)
    if caminho:
        st.image(str(caminho), width="stretch")
    else:
        st.warning("A foto deste documento não está na pasta.")

    st.markdown('<span class="tipo">%s</span> &nbsp;<span class="meta">%s</span>'
                % (ficha["tipo"], regra.data_legivel(ficha["data"])),
                unsafe_allow_html=True)
    st.markdown("### %s" % ficha["nome"])
    if ficha.get("valor") not in (None, ""):
        st.markdown('<span class="valor">%s</span>' % regra.formatar_reais(ficha["valor"]),
                    unsafe_allow_html=True)
    if ficha.get("descritivo"):
        st.markdown(ficha["descritivo"])

    caminho_pdf = deposito.caminho_pdf(ficha)
    if caminho_pdf:
        st.download_button(
            "⬇️ Baixar o PDF (pesquisável)", caminho_pdf.read_bytes(),
            file_name=str(ficha["nome_arquivo"]).replace(".jpg", ".pdf"),
            mime="application/pdf", width="stretch", key="baixar-" + ficha["id"])
    else:
        st.caption("O PDF deste documento não foi gerado.")

    if ficha.get("drive_em"):
        st.caption("☁️ No Google Drive como `%s`" % ficha.get("nome_arquivo", "—"))
    else:
        st.caption("⏳ Este documento ainda **não** foi para o Drive — ele vai no "
                   "próximo envio.")

    c1, c2 = st.columns(2)
    if c1.button("✏️ Editar", width="stretch", key="ver-editar"):
        _abrir("editar", identificador)
    if c2.button("🗑️ Apagar", width="stretch", key="ver-apagar"):
        _abrir("apagar", identificador)


@st.dialog("Editar documento", width="large")
def editar(identificador: str) -> None:
    ficha = _ficha_ou_aviso(identificador)
    if not ficha:
        return

    caminho = deposito.caminho_foto(ficha)
    if caminho:
        st.image(str(caminho), width=180)

    if TEM_LEITOR and st.button("🔎 Ler o texto da foto de novo", key="reler-" + identificador):
        with st.spinner("Lendo…"):
            novo_texto, erro = _ler_texto(hashlib.sha1(caminho.read_bytes()).hexdigest(),
                                          caminho.read_bytes())
        if erro:
            st.error(erro)
        else:
            st.session_state["ed_texto"] = novo_texto
            st.rerun()

    valor_texto = st.session_state.pop("ed_texto", ficha.get("texto") or "")

    with st.form("form-editar"):
        foto = st.file_uploader("Trocar a foto (opcional)", type=["jpg", "jpeg", "png", "webp"])
        data = st.date_input("Data do documento", value=date.fromisoformat(ficha["data"]))
        tipo = st.selectbox("Tipo", categorias,
                            index=categorias.index(ficha["tipo"]) if ficha["tipo"] in categorias else 0)
        nome = st.text_input("Nome (quem emitiu)", value=ficha["nome"])
        valor = st.text_input("Valor (opcional)", value=regra.valor_digitavel(ficha["valor"]),
                              placeholder="ex.: 45,90")
        descritivo = st.text_area("Descritivo", value=ficha.get("descritivo") or "", height=90)
        texto_lido = st.text_area("Texto lido da foto (pode corrigir)", value=valor_texto,
                                  height=120)
        if st.form_submit_button("Salvar", type="primary", width="stretch"):
            erros = regra.validar(data, tipo, nome, valor, descritivo, tem_foto=True,
                                  tipos_validos=categorias)
            if erros:
                for erro in erros:
                    st.error(erro)
            else:
                nova_foto = None
                if foto is not None:
                    try:
                        nova_foto = _otimizar(hashlib.sha1(foto.getvalue()).hexdigest(),
                                              foto.getvalue())
                    except imagem.FotoRuim as erro:
                        st.error(str(erro))
                        return
                try:
                    salva = deposito.atualizar(
                        {**ficha, "data": data.isoformat(), "tipo": tipo,
                         "nome": nome.strip(), "valor": regra.ler_valor(valor),
                         "descritivo": descritivo.strip(), "texto": texto_lido.strip()},
                        foto_jpeg=nova_foto)
                except Exception as erro:
                    st.error("Não consegui gravar: %s" % erro)
                    return
                aviso = ("Documento atualizado." if salva.get("pdf")
                         else "Documento atualizado — mas o PDF não foi gerado.")
                if not salva.get("drive_em"):
                    aviso += (" Ficou pendente para o Drive — envio quando a "
                              "internet voltar.")
                st.session_state["flash"] = aviso
                st.session_state["mostrar"] = None
                st.rerun()


@st.dialog("Apagar documento")
def apagar(identificador: str) -> None:
    ficha = _ficha_ou_aviso(identificador)
    if not ficha:
        return
    st.write("**%s** — %s" % (ficha["nome"], regra.data_legivel(ficha["data"])))
    st.caption("A ficha, a foto e o PDF saem do app **e do Google Drive**. "
               "Isso não volta atrás.")
    c1, c2 = st.columns(2)
    if c1.button("Sim, apagar", type="primary", width="stretch", key="apagar-sim"):
        deposito.apagar(identificador)
        st.session_state["flash"] = "Documento apagado."
        st.session_state["mostrar"] = None
        st.rerun()
    if c2.button("Não", width="stretch", key="apagar-nao"):
        st.session_state["mostrar"] = None
        st.rerun()


# ------------------------------------------------------------------- tela

c1, c2 = st.columns([3, 2])
with c1:
    st.markdown("## 🗂️ Documentos")
    st.caption("Seus papéis em foto — com busca. %d documento(s) guardado(s)."
               % len(fichas))
with c2:
    st.markdown('<div style="text-align:right;padding-top:.6rem" class="meta">'
                'Parte 4 · guardando no Google Drive</div>', unsafe_allow_html=True)

if not estado_drive.get("ok"):
    st.info("**Google Drive desligado nesta máquina.** Motivo: %s\n\n"
            "Os documentos continuam sendo guardados **neste PC** e vão para o "
            "Drive sozinhos quando a ligação voltar."
            % (estado_drive.get("motivo") or "sem conexão"), icon="☁️")
    if st.button("☁️ Tentar ligar o Drive de novo", key="religar-drive"):
        st.session_state.pop("drive", None)
        st.rerun()
else:
    espaco = estado_drive.get("espaco") or {}
    livres_gb = (espaco.get("free") or 0) / 1024 / 1024 / 1024
    quantos_drive = sum(1 for f in fichas if f.get("drive_em"))
    pendentes = deposito.pendentes()
    linha = ("☁️ **No Drive:** %d de %d documento(s) · **%.1f GB livres**"
             % (quantos_drive, len(fichas), livres_gb))
    if pendentes:
        linha += " · **%d pendente(s)**" % pendentes
    st.caption(linha)
    if pendentes:
        if st.button("☁️ Enviar pendentes agora", key="sincronizar"):
            with st.spinner("Enviando…"):
                restaram = deposito.sincronizar()
            st.session_state["drive"] = {"ok": True, "motivo": "",
                                         "espaco": deposito.nuvem.espaco()
                                         if restaram == 0 else espaco}
            st.session_state["flash"] = (
                "Tudo enviado para o Drive." if restaram == 0
                else "Ainda faltam %d para enviar — a internet deve estar instável."
                     % restaram)
            st.rerun()
    if livres_gb and livres_gb < 0.5:
        st.warning("**O Drive está quase cheio (%.2f GB livres).** Os documentos já "
                   "guardados estão seguros; o próximo pode não subir." % livres_gb,
                   icon="💾")

if not TEM_LEITOR:
    st.warning("**O leitor de texto não está instalado.** O app guarda a foto e a "
               "ficha normalmente, mas não consegue ler o texto — e sem ele a busca "
               "por palavra dentro do documento não acha nada. No PC, o Hamilton roda:\n\n"
               "```\nsudo apt install tesseract-ocr tesseract-ocr-por\n```", icon="🔎")

aba_lista, aba_novo = st.tabs(["📄 Documentos", "➕ Novo documento"])

# --------------------------------------------------------------- lista

with aba_lista:
    st.text_input("🔎 Buscar", key="busca",
                  placeholder="nome do médico, farmácia, valor, palavra do documento…")
    f1, f2, f3 = st.columns(3)
    tipo_filtro = f1.selectbox("Tipo", ["Todos", *categorias], key="f_tipo")
    anos = ["Todos", *regra.anos(fichas)]
    ano_filtro = f2.selectbox("Ano", anos, key="f_ano")
    meses = ["Todos"] + [("%02d" % m) for m in range(1, 13)]
    mes_filtro = f3.selectbox("Mês", meses, key="f_mes",
                              format_func=lambda m: "Todos" if m == "Todos"
                              else regra.MESES.get(m, m))

    achadas = regra.filtrar(fichas, st.session_state.get("busca", ""), tipo_filtro,
                            ano_filtro, mes_filtro)

    st.caption("%d de %d documento(s)" % (len(achadas), len(fichas)))

    if not achadas:
        if fichas:
            st.info("Nada encontrado com esses filtros.")
        else:
            st.info("**Ainda não há documento nenhum.** Use a aba **➕ Novo documento** "
                    "para fotografar o primeiro.", icon="📷")

    limite = int(st.session_state.get("limite", 20))
    for ficha in achadas[:limite]:
        with st.container(border=True):
            col_foto, col_texto, col_acoes = st.columns([1, 3.2, 1], gap="small")
            with col_foto:
                # miniatura: só o que já está no PC (não baixa foto do Drive na lista)
                caminho = deposito.miniatura(ficha)
                if caminho:
                    st.image(str(caminho), width=92)
                else:
                    st.markdown("📄")
            with col_texto:
                st.markdown(
                    '<span class="tipo">%s</span> <span class="meta">%s</span>'
                    % (ficha["tipo"], regra.data_legivel(ficha["data"])),
                    unsafe_allow_html=True)
                st.markdown("**%s**" % ficha["nome"])
                if ficha.get("valor") not in (None, ""):
                    st.markdown('<span class="valor">%s</span>'
                                % regra.formatar_reais(ficha["valor"]),
                                unsafe_allow_html=True)
                if ficha.get("descritivo"):
                    st.markdown('<div class="meta">%s</div>' % ficha["descritivo"],
                                unsafe_allow_html=True)
                marca = "📄 PDF" if ficha.get("pdf") else "📄 sem PDF"
                nuvem = ("☁️ no Drive" if ficha.get("drive_em")
                         else "⏳ ainda não foi para o Drive")
                st.markdown('<div class="meta">%s · %s · %s</div>'
                            % (marca, "texto lido" if ficha.get("texto") else "sem texto",
                               nuvem), unsafe_allow_html=True)
            with col_acoes:
                if st.button("👁️", key="ver-" + ficha["id"], help="Ver a foto",
                             width="stretch"):
                    _abrir("ver", ficha["id"])
                if st.button("✏️", key="edit-" + ficha["id"], help="Editar",
                             width="stretch"):
                    _abrir("editar", ficha["id"])
                if st.button("🗑️", key="del-" + ficha["id"], help="Apagar",
                             width="stretch"):
                    _abrir("apagar", ficha["id"])

    if len(achadas) > limite:
        if st.button("Mostrar mais (%d restantes)" % (len(achadas) - limite),
                     width="stretch"):
            st.session_state["limite"] = limite + 40
            st.rerun()

# --------------------------------------------------------------- novo

with aba_novo:
    with st.expander("➕ Criar um tipo novo de documento"):
        with st.form("form-categoria", clear_on_submit=True):
            nova_cat = st.text_input("Nome do tipo novo", placeholder="ex.: Contrato")
            if st.form_submit_button("Criar tipo"):
                if deposito.adicionar_categoria(nova_cat):
                    st.session_state["flash"] = "Tipo “%s” criado." % nova_cat.strip()
                    st.rerun()
                else:
                    st.warning("Digite um nome novo (esse já existe).")

    foto = st.file_uploader("Foto do documento *", type=["jpg", "jpeg", "png", "webp"],
                            key="novo_foto",
                            help="Tire a foto na hora ou escolha da galeria. "
                                 "No iPhone, use o formato “Mais compatível” (JPEG).")

    jpeg = None
    texto_lido = ""
    if foto is not None:
        conteudo = foto.getvalue()
        assinatura = hashlib.sha1(conteudo).hexdigest()
        try:
            jpeg = _otimizar(assinatura, conteudo)
        except imagem.FotoRuim as erro:
            st.error(str(erro))
        else:
            st.image(jpeg, width=240, caption="como vai ser guardada (já encolhida)")
            if TEM_LEITOR:
                with st.spinner("Lendo o texto da foto…"):
                    texto_lido, erro_ocr = _ler_texto(assinatura, jpeg)
                if erro_ocr:
                    st.warning("Não consegui ler o texto desta foto: %s" % erro_ocr)
                elif not texto_lido:
                    st.info("O leitor não encontrou texto na foto — dá para digitar "
                            "no campo abaixo o que você quiser que a busca encontre.")
                # O texto lido só entra no campo quando a FOTO muda. Se entrasse em
                # toda reexibição da tela, apagaria o que ele já corrigiu à mão.
                if st.session_state.get("novo_texto_da_foto") != assinatura:
                    st.session_state["novo_texto"] = texto_lido
                    st.session_state["novo_texto_da_foto"] = assinatura

    if "novo_texto" not in st.session_state:
        st.session_state["novo_texto"] = ""

    data = st.date_input("Data do documento *", value=date.today(), key="novo_data",
                         help="A data que está escrita no papel.")
    tipo = st.selectbox("Tipo *", categorias, key="novo_tipo")
    nome = st.text_input("Nome (quem emitiu) *", key="novo_nome",
                         placeholder="ex.: Farmácia São João, Dra. Ana Paula, Lab. São Lucas")
    valor = st.text_input("Valor (opcional)", key="novo_valor",
                          placeholder="ex.: 45,90 — deixe vazio se não tiver")
    descritivo = st.text_area("Descritivo", key="novo_descritivo", height=90,
                              placeholder="ex.: losartana 50 mg, 2 caixas — receita da Dra. Ana")
    texto_campo = st.text_area("Texto lido da foto (pode corrigir)", key="novo_texto",
                               height=140,
                               help="É o que a busca usa para achar por palavra dentro "
                                    "do documento. Vai também dentro do PDF.")

    if st.button("Guardar documento", type="primary", width="stretch", key="novo_salvar"):
        erros = regra.validar(data, tipo, nome, valor, descritivo,
                              tem_foto=jpeg is not None, tipos_validos=categorias)
        if erros:
            for erro in erros:
                st.error(erro)
        else:
            ficha = deposito.adicionar(
                {"data": data.isoformat(), "tipo": tipo, "nome": nome.strip(),
                 "valor": regra.ler_valor(valor), "descritivo": descritivo.strip(),
                 "texto": texto_campo.strip()}, jpeg)
            aviso = "Documento guardado: %s (%s)." % (ficha["nome"],
                                                       regra.data_legivel(ficha["data"]))
            if not ficha.get("pdf"):
                aviso += " O PDF não foi gerado."
            if not ficha.get("drive_em"):
                aviso += (" Ficou pendente para o Drive — envio quando a internet "
                          "voltar.")
            st.session_state["flash"] = aviso
            st.session_state["limite"] = 20
            for chave in [k for k in st.session_state if k.startswith("novo_")]:
                del st.session_state[chave]
            st.rerun()

    st.caption("A foto é encolhida para ~300 KB antes de ser guardada — é o que cabe "
               "nos 3,1 GB livres do Drive. O original continua no celular.")

# --------------------------------------------------------------- rodapé

st.divider()
quantos, tamanho = deposito.tamanho_dados()
st.caption("%d documento(s) · %.1f MB em fotos · neste PC em `%s` · espelho em "
           "`%s:%s`" % (quantos, tamanho / 1024 / 1024, deposito.raiz,
                        config.DRIVE_REMOTO, config.PASTA_DRIVE))

if st.session_state.get("mostrar"):
    qual, identificador = st.session_state.pop("mostrar")
    {"ver": ver, "editar": editar, "apagar": apagar}[qual](identificador)
