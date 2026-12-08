"""Ajudantes comuns às rotas: proteção das telas, auditoria, leitura de formulários,
busca de contas e download de arquivos.

Fica separado do app.py para as rotas (pasta rotas/) poderem usar sem import circular.
"""
import io
import re
from functools import wraps

from flask import abort, flash, g, redirect, request, send_file, url_for

import config
import db
import regras
import seguranca

# ---------- Limites dos campos ----------

EMAIL_VALIDO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TAM_NOME = 120
TAM_EMAIL = 254


# ---------- Proteção das rotas ----------
# A trava em app.py (conferir_rotas_protegidas) impede o app de subir se alguma rota
# ficar sem um destes decoradores.

def login_obrigatorio(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not g.usuario:
            return redirect(url_for("acesso.login", proximo=request.path))
        return view(*args, **kwargs)
    wrapper.exige_login = True
    return wrapper


def admin_obrigatorio(view):
    """Só deixa passar administradores. Visualizador recebe 403 (mesmo digitando a URL)."""
    @wraps(view)
    def so_admin(*args, **kwargs):
        if not g.usuario["admin"]:
            abort(403)
        return view(*args, **kwargs)
    wrapper = login_obrigatorio(so_admin)  # quem não entrou vai para o login antes
    wrapper.so_admin = True
    return wrapper


# ---------- Usuário logado e auditoria ----------

def ip_atual():
    return request.remote_addr


def usuario_principal():
    return {"id": None, "nome": config.ADMIN_USER, "cargo": "Administrador principal",
            "admin": True, "principal": True, "precisa_trocar": False, "tem_senha": True}


def chave_usuario(u) -> str:
    """Identifica quem fez algo (a mesma forma da auditoria): "admin principal" ou "usuario:<id>"."""
    return "admin principal" if u.get("principal") else f"usuario:{u['id']}"


def auditar(acao, alvo=None, detalhe=None, autor=None):
    seguranca.auditar(acao, autor=autor if autor is not None else g.get("usuario"),
                      ip=ip_atual(), alvo=alvo, detalhe=detalhe)


# ---------- Formulários ----------

def limpar_texto(valor, maximo: int) -> str:
    """Texto sem espaços nas pontas e sem caracteres de controle, cortado em maximo + 1
    (o +1 deixa a validação perceber que passou do limite)."""
    texto = "".join(c for c in str(valor or "") if c.isprintable()).strip()
    return texto[:maximo + 1]


def texto_do_form(campo: str, maximo: int) -> str:
    """Texto do formulário sem espaços nas pontas e sem caracteres de controle."""
    return limpar_texto(request.form.get(campo, ""), maximo)


def email_valido(email: str) -> bool:
    return len(email) <= TAM_EMAIL and bool(EMAIL_VALIDO.match(email))


def ler_periodo(texto_ini: str, texto_fim: str, de_que: str):
    """Valida um par de datas (início < fim). de_que: "do contrato", "das férias"...

    Devolve (inicio, fim, erros).
    """
    try:
        ini, fim = regras.para_data(texto_ini), regras.para_data(texto_fim)
    except ValueError:
        return None, None, ["Data inválida."]
    if not ini or not fim:
        return ini, fim, [f"Informe o início e o fim {de_que}."]
    if fim <= ini:
        return ini, fim, [f"O fim {de_que} deve ser depois do início."]
    return ini, fim, []


# Seções do perfil do funcionário (/funcionarios/<id>#secao) para onde um formulário pode voltar.
SECOES_PERFIL = ("contrato", "horario", "ferias")


def veio_do_perfil() -> bool:
    """O formulário foi aberto pelo perfil (campo/parâmetro voltar=perfil; só esse valor é aceito)."""
    return request.values.get("voltar") == "perfil"


def depois_de_salvar(fid: int, secao: str, padrao: str):
    """Redireciona para o perfil, na seção, se o formulário veio de lá; senão, para o destino de sempre."""
    if veio_do_perfil() and secao in SECOES_PERFIL:
        return redirect(url_for("funcionarios.perfil", fid=fid, _anchor=secao))
    return redirect(padrao)


def mostrar_erros(erros):
    for e in erros:
        flash(e, "erro")


# ---------- Funcionários ----------

def funcionario_ou_404(fid: int) -> dict:
    """O funcionário (todas as colunas); se não existir, a página responde 404."""
    f = db.consultar_um("SELECT * FROM funcionarios WHERE id = ?", (fid,))
    if not f:
        abort(404)
    return f


def nomes_dos_funcionarios() -> dict:
    """{id: nome} de todos os funcionários (também os inativos)."""
    return {f["id"]: f["nome"] for f in db.consultar("SELECT id, nome FROM funcionarios")}


# ---------- Contas ----------

def buscar_usuario_por_email(email: str):
    return db.consultar_um("SELECT * FROM usuarios WHERE email = ?", (email.strip().lower(),))


def buscar_usuario(identificador: str):
    """Acha a conta pelo login (ex.: cconceicao) ou, se tiver "@", pelo e-mail."""
    identificador = identificador.strip().lower()
    if not identificador:
        return None
    if "@" in identificador:
        return buscar_usuario_por_email(identificador)
    return db.consultar_um("SELECT * FROM usuarios WHERE login = ?", (identificador,))


def logins_em_uso() -> set[str]:
    return {u["login"] for u in db.consultar("SELECT login FROM usuarios WHERE login IS NOT NULL")}


def zerar_tentativas(u):
    """Libera a conta bloqueada por senha errada (no login e na troca de senha)."""
    seguranca.desbloquear_conta(u["login"])
    seguranca.desbloquear_conta(f"uid:{u['id']}")


# ---------- Downloads ----------

def enviar_arquivo(conteudo: bytes, nome_base: str, extensao: str, mimetype: str):
    # nome_base vem sempre do código (nunca do usuário): o usuário não escolhe caminho nem nome.
    return send_file(io.BytesIO(conteudo), mimetype=mimetype, as_attachment=True,
                     download_name=f"{nome_base}_{regras.agora():%Y-%m-%d_%H-%M}.{extensao}")


def enviar_pdf(conteudo: bytes, nome_base: str):
    return enviar_arquivo(conteudo, nome_base, "pdf", "application/pdf")
