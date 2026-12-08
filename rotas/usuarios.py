"""Contas de acesso (só admin): criar, redefinir senha, bloquear, promover, excluir e baixar backup.

Também traz os comandos de terminal "flask criar-admin" e "flask desbloquear".
"""
import click
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

import config
import db
import logins
import senhas
import seguranca
from web import (TAM_EMAIL, TAM_NOME, admin_obrigatorio, auditar, buscar_usuario, buscar_usuario_por_email,
                 email_valido, enviar_arquivo, logins_em_uso, mostrar_erros, texto_do_form, zerar_tentativas)

# cli_group=None: os comandos ficam como "flask criar-admin" (e não "flask usuarios criar-admin").
bp = Blueprint("usuarios", __name__, url_prefix="/usuarios", cli_group=None)

TAM_CARGO_USUARIO = 80

# ação da URL -> (coluna, valor, texto da mensagem, evento da auditoria)
ACOES_USUARIO = {
    "aprovar": ("aprovado", True, "liberado(a)", "usuario_liberado"),
    "bloquear": ("aprovado", False, "bloqueado(a)", "usuario_bloqueado"),
    "promover": ("admin", True, "promovido(a) a administrador", "usuario_promovido"),
    "rebaixar": ("admin", False, "rebaixado(a) a visualizador", "usuario_rebaixado"),
}


def seria_o_ultimo_admin(uid) -> bool:
    """True se tirar o acesso de admin deste usuário deixaria o sistema sem nenhum admin."""
    if config.ADMIN_PASSWORD_HASH:  # o admin principal do .env sempre existe
        return False
    outros = db.consultar_um("SELECT COUNT(*) AS n FROM usuarios WHERE admin = ? AND aprovado = ? AND id <> ?",
                             (True, True, uid))["n"]
    return outros == 0


def pagina_usuarios(resultado=None, status=200):
    contas = db.consultar(
        "SELECT id, nome, login, email, cargo, google_id, senha_hash, aprovado, admin, precisa_trocar_senha, criado_em "
        "FROM usuarios ORDER BY aprovado, nome")
    for u in contas:
        u["bloqueado_ate"] = seguranca.bloqueio_da_conta("login", u["login"])
    solicitacoes = db.consultar(
        "SELECT s.id, s.criado_em, u.id AS usuario_id, u.nome, u.login, u.email FROM solicitacoes_senha s "
        "JOIN usuarios u ON u.id = s.usuario_id WHERE s.status = ? ORDER BY s.criado_em", ("pendente",))
    return render_template("usuarios.html", lista=contas, admin_user=config.ADMIN_USER, solicitacoes=solicitacoes,
                           backup_disponivel=not db.USA_POSTGRES, resultado=resultado), status


def ler_senha_manual():
    """Senha digitada pelo admin (opcional). Devolve (senha ou None, erros)."""
    manual = request.form.get("senha_manual", "")
    if not manual:
        return None, []
    return manual, senhas.problemas_na_senha(manual)


@bp.get("")
@admin_obrigatorio
def lista():
    return pagina_usuarios()


@bp.route("/novo", methods=["GET", "POST"])
@admin_obrigatorio
def novo():
    if request.method == "GET":
        return render_template("usuario_form.html", d={})
    d = {"nome": texto_do_form("nome", TAM_NOME), "email": texto_do_form("email", TAM_EMAIL).lower(),
         "login": texto_do_form("login", logins.TAM_LOGIN).lower(),
         "cargo": texto_do_form("cargo", TAM_CARGO_USUARIO), "nivel": request.form.get("nivel", "")}
    erros = []
    if not d["nome"] or len(d["nome"]) > TAM_NOME:
        erros.append(f"Informe o nome (até {TAM_NOME} caracteres).")
    if d["login"]:  # digitado pelo admin; em branco = gerado a partir do nome
        if not logins.LOGIN_VALIDO.match(d["login"]):
            erros.append("Login inválido: use de 2 a 40 letras minúsculas, números, ponto, hífen ou _ (sem acento).")
        elif d["login"] in logins.reservados() or d["login"] in logins_em_uso():
            erros.append("Já existe uma conta com esse login.")
    if not email_valido(d["email"]):
        erros.append("Informe um e-mail válido.")
    elif d["email"] == config.ADMIN_USER.lower() or buscar_usuario_por_email(d["email"]):
        erros.append("Já existe uma conta com esse e-mail.")
    if len(d["cargo"]) > TAM_CARGO_USUARIO:
        erros.append(f"O cargo pode ter até {TAM_CARGO_USUARIO} caracteres.")
    if d["nivel"] not in ("visualizador", "admin"):
        erros.append("Escolha o nível de acesso.")
    senha, erros_senha = ler_senha_manual()
    erros += erros_senha
    if erros:
        mostrar_erros(erros)
        return render_template("usuario_form.html", d=d), 400
    senha = senha or senhas.gerar_temporaria()
    login_novo = d["login"] or logins.login_livre(d["nome"], logins_em_uso())
    uid = db.inserir(
        "INSERT INTO usuarios (nome, login, email, cargo, senha_hash, aprovado, admin, precisa_trocar_senha) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (d["nome"], login_novo, d["email"], d["cargo"], senhas.gerar_hash(senha), True, d["nivel"] == "admin", True))
    auditar("usuario_criado", alvo=f"usuario:{uid}", detalhe=f"nível {d['nivel']}")
    # A senha aparece UMA vez, direto nesta resposta (não vai para cookie, log nem banco).
    return pagina_usuarios({"nome": d["nome"], "login": login_novo, "senha": senha, "novo": True})


@bp.route("/<int:uid>/redefinir-senha", methods=["GET", "POST"])
@admin_obrigatorio
def redefinir_senha(uid):
    u = db.consultar_um("SELECT id, nome, login, email FROM usuarios WHERE id = ?", (uid,))
    if not u:
        abort(404)
    if uid == g.usuario["id"]:
        flash("Para a sua própria conta, use \"Minha conta\".", "erro")
        return redirect(url_for("usuarios.lista"))
    if request.method == "GET":
        return render_template("redefinir_senha.html", u=u)
    senha, erros = ler_senha_manual()
    if erros:
        mostrar_erros(erros)
        return render_template("redefinir_senha.html", u=u), 400
    senha = senha or senhas.gerar_temporaria()
    agora = seguranca.para_texto(seguranca.agora_utc())
    with db.transacao():
        db.executar("UPDATE usuarios SET senha_hash = ?, precisa_trocar_senha = ? WHERE id = ?",
                    (senhas.gerar_hash(senha), True, uid))
        db.executar("UPDATE solicitacoes_senha SET status = ?, atendida_em = ?, atendida_por = ? "
                    "WHERE usuario_id = ? AND status = ?",
                    ("atendida", agora, "admin principal" if g.usuario["principal"] else f"usuario:{g.usuario['id']}",
                     uid, "pendente"))
        seguranca.encerrar_sessoes_do_usuario(uid)
    zerar_tentativas(u)
    auditar("senha_redefinida", alvo=f"usuario:{uid}")
    return pagina_usuarios({"nome": u["nome"], "login": u["login"], "senha": senha, "novo": False})


@bp.post("/<int:uid>/<acao>", endpoint="acao")
@admin_obrigatorio
def aplicar_acao(uid, acao):
    if acao not in ACOES_USUARIO and acao not in ("desbloquear", "excluir"):
        abort(404)
    u = db.consultar_um("SELECT id, nome, login, email, admin FROM usuarios WHERE id = ?", (uid,))
    if not u:
        abort(404)
    eu = uid == g.usuario["id"]
    if eu and acao in ("bloquear", "rebaixar", "excluir"):
        flash("Você não pode bloquear, rebaixar nem excluir a si mesmo.", "erro")
        return redirect(url_for("usuarios.lista"))
    if u["admin"] and acao in ("bloquear", "rebaixar", "excluir") and seria_o_ultimo_admin(uid):
        flash("Não é possível: este é o último administrador do sistema.", "erro")
        return redirect(url_for("usuarios.lista"))

    if acao == "desbloquear":
        zerar_tentativas(u)
        auditar("usuario_desbloqueado", alvo=f"usuario:{uid}")
        flash(f"{u['nome']} desbloqueado(a): já pode tentar entrar de novo.", "ok")
    elif acao == "excluir":
        with db.transacao():
            seguranca.encerrar_sessoes_do_usuario(uid)
            db.executar("DELETE FROM usuarios WHERE id = ?", (uid,))
        auditar("usuario_excluido", alvo=f"usuario:{uid}")
        flash(f"Conta de {u['nome']} excluída.", "ok")
    else:
        coluna, valor, texto, evento = ACOES_USUARIO[acao]
        with db.transacao():
            # coluna vem da tabela fixa ACOES_USUARIO (nunca do usuário)
            db.executar(f"UPDATE usuarios SET {coluna} = ? WHERE id = ?", (valor, uid))
            if acao == "bloquear":
                seguranca.encerrar_sessoes_do_usuario(uid)
        auditar(evento, alvo=f"usuario:{uid}")
        flash(f"{u['nome']} {texto}.", "ok")
    return redirect(url_for("usuarios.lista"))


@bp.get("/backup")
@admin_obrigatorio
def backup():
    if db.USA_POSTGRES:
        flash("O backup por aqui é só para SQLite. No PostgreSQL, use o backup do provedor (Neon/Supabase).", "erro")
        return redirect(url_for("usuarios.lista"))
    auditar("backup_baixado")
    return enviar_arquivo(db.backup_sqlite(), "dados", "db", "application/vnd.sqlite3")


# ---------- Comandos de terminal ----------

@bp.cli.command("criar-admin")
@click.option("--email", prompt="E-mail do administrador")
@click.option("--nome", prompt="Nome", default="Administrador")
def criar_admin(email, nome):
    """Cria um administrador (ou redefine a senha e libera um que já existe)."""
    email = email.strip().lower()
    if not email_valido(email):
        raise click.ClickException("E-mail inválido.")
    senha = click.prompt("Senha (não aparece enquanto digita)", hide_input=True, confirmation_prompt="Repita a senha")
    erros = senhas.problemas_na_senha(senha)
    if erros:
        raise click.ClickException(" ".join(erros))
    existente = buscar_usuario_por_email(email)
    with db.transacao():
        if existente:
            db.executar("UPDATE usuarios SET senha_hash = ?, admin = ?, aprovado = ?, precisa_trocar_senha = ? WHERE id = ?",
                        (senhas.gerar_hash(senha), True, True, False, existente["id"]))
            uid = existente["id"]
            seguranca.encerrar_sessoes_do_usuario(uid)
        else:
            nome = nome.strip()[:TAM_NOME] or "Administrador"
            uid = db.inserir("INSERT INTO usuarios (nome, login, email, senha_hash, aprovado, admin, precisa_trocar_senha) "
                             "VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (nome, logins.login_livre(nome, logins_em_uso()), email, senhas.gerar_hash(senha),
                              True, True, False))
    u = db.consultar_um("SELECT id, login FROM usuarios WHERE id = ?", (uid,))
    zerar_tentativas(u)
    seguranca.auditar("admin_cli", autor=None, ip="terminal", alvo=f"usuario:{uid}",
                      detalhe="redefinido" if existente else "criado")
    click.echo(f"Administrador {'atualizado' if existente else 'criado'}: {email} (login: {u['login']})")


@bp.cli.command("desbloquear")
@click.argument("conta")
def desbloquear_cli(conta):
    """Zera as tentativas erradas de uma conta (login, e-mail ou o admin principal)."""
    seguranca.desbloquear_conta(conta)
    u = buscar_usuario(conta)
    if u:
        zerar_tentativas(u)
    click.echo(f"Tentativas zeradas para {conta.strip().lower()}.")
