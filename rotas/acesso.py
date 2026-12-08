"""Entrar e sair: login, logout, "esqueci minha senha", login com Google e troca da própria senha."""
import secrets
from datetime import timedelta
from urllib.parse import urlsplit

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, session, url_for

import config
import db
import notificacoes
import senhas
import seguranca
from web import (TAM_EMAIL, auditar, buscar_usuario, buscar_usuario_por_email, ip_atual, login_obrigatorio,
                 mostrar_erros, texto_do_form, usuario_principal)

bp = Blueprint("acesso", __name__)

MSG_INVALIDO = "Usuário ou senha inválidos."
MSG_BLOQUEIO = "Muitas tentativas. Tente novamente em alguns minutos."
MSG_ESQUECI = "Se a conta existir, o administrador foi avisado e vai redefinir sua senha."
MSG_CONTA_BLOQUEADA = "Sua conta está bloqueada. Fale com um administrador."
GOOGLE_INDISPONIVEL = "Login com Google indisponível no momento. Use o login e a senha."
SOLICITACOES_POR_HORA = 3


# ---------- Sessão ----------

def entrar(principal=False, uid=None):
    """Abre uma sessão NOVA (novo token a cada login: evita fixação de sessão)."""
    seguranca.encerrar_sessao(session.get("sid"))
    session.clear()
    session.permanent = True
    session["sid"] = seguranca.criar_sessao(usuario_id=uid, principal=principal)
    seguranca.limpar_sessoes_vencidas()
    seguranca.limpar_tentativas_antigas()


def destino_seguro():
    """Para onde ir depois do login: só caminhos DENTRO do app (evita redirecionamento aberto)."""
    destino = request.args.get("proximo", "")
    partes = urlsplit(destino)
    if (not destino.startswith("/") or destino.startswith("//") or "\\" in destino
            or partes.scheme or partes.netloc or any(c in destino for c in "\r\n\t")):
        return url_for("consulta.painel")
    return destino


def admin_principal_confere(senha: str) -> bool:
    """Confere a senha do admin principal (do .env). Sempre roda exatamente um hash."""
    if config.ADMIN_PASSWORD_HASH:
        return senhas.conferir(config.ADMIN_PASSWORD_HASH, senha)[0]
    senhas.gastar_tempo_igual(senha)
    return bool(config.ADMIN_PASSWORD) and secrets.compare_digest(senha.encode(), config.ADMIN_PASSWORD.encode())


# ---------- Login e logout ----------

@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.usuario:
        return redirect(url_for("consulta.painel"))
    if request.method == "GET":
        return render_template("login.html")

    identificador = texto_do_form("usuario", TAM_EMAIL)
    senha = request.form.get("senha", "")[:senhas.SENHA_MAXIMA * 4]
    ip = ip_atual()

    principal = bool(config.ADMIN_USER) and secrets.compare_digest(identificador.encode(), config.ADMIN_USER.encode())
    u = None if principal else buscar_usuario(identificador)
    # Chave do limite de tentativas: o login da conta (entrar pelo e-mail conta igual).
    if u:
        identificador = u["login"]

    if seguranca.ip_bloqueado("login", ip) or seguranca.bloqueio_da_conta("login", identificador):
        senhas.gastar_tempo_igual(senha)  # mesmo tempo de resposta de uma tentativa normal
        auditar("login_bloqueado", detalhe="tentativa durante bloqueio", autor={})
        flash(MSG_BLOQUEIO, "erro")
        return render_template("login.html"), 429

    # Exatamente UM cálculo de hash, exista a conta ou não (tempo de resposta parecido).
    refazer_hash = False
    if principal:
        ok = admin_principal_confere(senha)
    elif u and u["senha_hash"]:
        ok, refazer_hash = senhas.conferir(u["senha_hash"], senha)
    else:
        senhas.gastar_tempo_igual(senha)
        ok = False

    seguranca.registrar_tentativa("login", identificador, ip, ok)
    alvo = "admin principal" if principal else (f"usuario:{u['id']}" if u else None)
    autor = usuario_principal() if principal else ({"id": u["id"]} if u else {})
    if not ok:
        # Não registra o texto digitado se a conta não existir (pode ser a senha no campo errado).
        auditar("login_falha", alvo=alvo, detalhe=None if (u or principal) else "conta inexistente", autor=autor)
        if seguranca.bloqueio_da_conta("login", identificador):
            auditar("conta_bloqueada_por_tentativas", alvo=alvo, autor=autor)
            flash(MSG_BLOQUEIO, "erro")
            return render_template("login.html"), 429
        flash(MSG_INVALIDO, "erro")
        return render_template("login.html"), 401

    if u and not u["aprovado"]:
        auditar("login_recusado_conta_bloqueada", alvo=alvo, autor=autor)
        flash(MSG_CONTA_BLOQUEADA, "erro")
        return render_template("login.html"), 403
    if refazer_hash:  # migração transparente para argon2id
        db.executar("UPDATE usuarios SET senha_hash = ? WHERE id = ?", (senhas.gerar_hash(senha), u["id"]))
    entrar(principal=principal, uid=None if principal else u["id"])
    auditar("login_ok", alvo=alvo, autor=autor)
    return redirect(destino_seguro())


@bp.post("/logout")
def logout():
    if g.usuario:
        auditar("logout")
    seguranca.encerrar_sessao(session.get("sid"))
    session.clear()
    return redirect(url_for("acesso.login"))


@bp.route("/esqueci-senha", methods=["GET", "POST"])
def esqueci_senha():
    if g.usuario:
        return redirect(url_for("consulta.painel"))
    if request.method == "GET":
        return render_template("esqueci_senha.html")
    identificador = texto_do_form("usuario", TAM_EMAIL)
    ip = ip_atual()
    if seguranca.ip_bloqueado("esqueci", ip):
        flash(MSG_BLOQUEIO, "erro")
        return render_template("esqueci_senha.html"), 429
    seguranca.registrar_tentativa("esqueci", identificador, ip, True)
    u = buscar_usuario(identificador)
    if u:
        desde = seguranca.para_texto(seguranca.agora_utc() - timedelta(hours=1))
        recentes = db.consultar_um("SELECT COUNT(*) AS n FROM solicitacoes_senha WHERE usuario_id = ? AND criado_em >= ?",
                                   (u["id"], desde))["n"]
        if recentes < SOLICITACOES_POR_HORA:
            db.inserir("INSERT INTO solicitacoes_senha (usuario_id, criado_em, status) VALUES (?, ?, ?)",
                       (u["id"], seguranca.para_texto(seguranca.agora_utc()), "pendente"))
            auditar("senha_solicitada", alvo=f"usuario:{u['id']}", autor={"id": u["id"]})
            notificacoes.avisar_admin_solicitacao(u["id"])
    # Mesma resposta exista a conta ou não (não revela quem está cadastrado).
    flash(MSG_ESQUECI, "ok")
    return redirect(url_for("acesso.login"))


# ---------- Minha conta: alterar a própria senha ----------

@bp.route("/conta/senha", methods=["GET", "POST"])
@login_obrigatorio
def minha_senha():
    u = g.usuario
    if u["principal"]:  # a senha do admin principal fica no .env (troca pelo gerar_hash.py)
        if request.method == "POST":
            abort(400)
        return render_template("minha_senha.html", principal=True)
    if request.method == "GET":
        return render_template("minha_senha.html")

    chave = f"uid:{u['id']}"
    if seguranca.bloqueio_da_conta("senha_atual", chave):
        flash(MSG_BLOQUEIO, "erro")
        return render_template("minha_senha.html"), 429
    atual = request.form.get("atual", "")[:senhas.SENHA_MAXIMA * 4]
    nova = request.form.get("nova", "")
    conta = db.consultar_um("SELECT senha_hash FROM usuarios WHERE id = ?", (u["id"],))
    if conta["senha_hash"]:
        if not senhas.conferir(conta["senha_hash"], atual)[0]:
            seguranca.registrar_tentativa("senha_atual", chave, ip_atual(), False)
            auditar("senha_atual_incorreta", alvo=f"usuario:{u['id']}")
            flash("A senha atual está incorreta.", "erro")
            return render_template("minha_senha.html"), 400
        erros = senhas.problemas_na_senha(nova, atual=atual)
    else:  # conta só com Google: está criando a primeira senha
        erros = senhas.problemas_na_senha(nova)
    if nova != request.form.get("confirmacao", ""):
        erros.append("A confirmação não é igual à nova senha.")
    if erros:
        mostrar_erros(erros)
        return render_template("minha_senha.html"), 400

    with db.transacao():
        db.executar("UPDATE usuarios SET senha_hash = ?, precisa_trocar_senha = ? WHERE id = ?",
                    (senhas.gerar_hash(nova), False, u["id"]))
        seguranca.encerrar_sessoes_do_usuario(u["id"])  # derruba TODAS as sessões (inclusive esta)
    seguranca.registrar_tentativa("senha_atual", chave, ip_atual(), True)
    entrar(uid=u["id"])                                 # ...e abre uma nova só para este navegador
    auditar("senha_trocada", alvo=f"usuario:{u['id']}", autor={"id": u["id"]})
    flash("Senha alterada com sucesso.", "ok")
    return redirect(url_for("consulta.painel"))


# ---------- Login com Google (só para contas já cadastradas pelo admin) ----------

oauth = None          # preenchido por configurar_google()
GOOGLE_ATIVO = False


def configurar_google(app):
    """Liga o "Entrar com Google" se GOOGLE_CLIENT_ID e GOOGLE_CLIENT_SECRET estiverem no .env."""
    global oauth, GOOGLE_ATIVO
    if not (config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET):
        return
    try:
        from authlib.integrations.flask_client import OAuth
    except ImportError:
        app.logger.warning("Authlib não instalado: login com Google desativado.")
        return
    oauth = OAuth(app)
    oauth.register(
        "google",
        client_id=config.GOOGLE_CLIENT_ID,
        client_secret=config.GOOGLE_CLIENT_SECRET,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        # timeout: se a rede bloquear o Google, falha rápido em vez de travar a página.
        client_kwargs={"scope": "openid email profile", "default_timeout": 10},
    )
    GOOGLE_ATIVO = True


def url_retorno_google():
    extra = {"_scheme": "https"} if config.COOKIE_SEGURO else {}
    return url_for("acesso.google_callback", _external=True, **extra)


@bp.get("/login/google")
def login_google():
    if not GOOGLE_ATIVO:
        abort(404)
    if g.usuario:
        return redirect(url_for("consulta.painel"))
    try:
        return oauth.google.authorize_redirect(url_retorno_google())
    except Exception:  # rede bloqueada, Google fora do ar, etc.
        current_app.logger.exception("Falha ao iniciar o login com Google")
        flash(GOOGLE_INDISPONIVEL, "erro")
        return redirect(url_for("acesso.login"))


@bp.get("/login/google/callback")
def google_callback():
    if not GOOGLE_ATIVO:
        abort(404)
    if request.args.get("error"):  # a pessoa cancelou na tela do Google
        flash("Login com Google cancelado.", "erro")
        return redirect(url_for("acesso.login"))
    try:
        # O Authlib confere o "state" (contra CSRF) e valida o ID token do Google.
        token = oauth.google.authorize_access_token()
        info = token.get("userinfo") or oauth.google.userinfo(token=token)
    except Exception:
        current_app.logger.exception("Falha ao concluir o login com Google")
        flash(GOOGLE_INDISPONIVEL, "erro")
        return redirect(url_for("acesso.login"))

    email = (info.get("email") or "").strip().lower()
    google_id = str(info.get("sub") or "")
    if not email or not google_id or not info.get("email_verified"):
        flash("Sua conta Google não tem um e-mail verificado.", "erro")
        return redirect(url_for("acesso.login"))

    u = db.consultar_um("SELECT * FROM usuarios WHERE google_id = ?", (google_id,)) or buscar_usuario_por_email(email)
    if not u:  # conta Google desconhecida NÃO cria usuário sozinha
        auditar("login_google_recusado", detalhe="e-mail não cadastrado", autor={})
        flash("Esta conta Google não está cadastrada. Peça acesso a um administrador.", "erro")
        return redirect(url_for("acesso.login"))
    if u["google_id"] and u["google_id"] != google_id:
        flash("Este e-mail já está vinculado a outra conta Google.", "erro")
        return redirect(url_for("acesso.login"))
    if not u["aprovado"]:
        flash(MSG_CONTA_BLOQUEADA, "erro")
        return redirect(url_for("acesso.login"))
    if not u["google_id"]:
        db.executar("UPDATE usuarios SET google_id = ? WHERE id = ?", (google_id, u["id"]))
        auditar("google_vinculado", alvo=f"usuario:{u['id']}", autor={"id": u["id"]})
    entrar(uid=u["id"])
    auditar("login_ok", alvo=f"usuario:{u['id']}", detalhe="via Google", autor={"id": u["id"]})
    return redirect(url_for("consulta.painel"))
