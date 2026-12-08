"""Gerenciador de Funcionários: monta o app Flask.

Aqui ficam só as peças que valem para TODAS as telas: configuração, sessão, cabeçalhos de
segurança, páginas de erro e a trava que confere a proteção das rotas. As telas em si
ficam na pasta rotas/ (um arquivo por assunto) e os ajudantes comuns, em web.py.

Rodar no PC:  python app.py   (modo debug, http://localhost:8080)
No servidor:  wsgi.py (PythonAnywhere) ou "gunicorn app:app" (Cloud Run)
"""
import os

import config  # primeiro: carrega o .env antes do db

from flask import Flask, flash, g, redirect, render_template, request, session, url_for  # noqa: E402
from flask_wtf.csrf import CSRFError, CSRFProtect, generate_csrf  # noqa: E402
from werkzeug.middleware.proxy_fix import ProxyFix  # noqa: E402

import db  # noqa: E402
import regras  # noqa: E402
import regras_ferias  # noqa: E402
import seguranca  # noqa: E402
from rotas import BLUEPRINTS, acesso  # noqa: E402
from web import usuario_principal  # noqa: E402

app = Flask(__name__)
app.secret_key = config.SECRET_KEY
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=config.COOKIE_SEGURO,
    PERMANENT_SESSION_LIFETIME=seguranca.DURACAO_MAXIMA,
    MAX_CONTENT_LENGTH=64 * 1024,          # nenhum formulário do app chega perto disso
    WTF_CSRF_FIELD_NAME="csrf",            # nome do campo oculto já usado nos formulários
    WTF_CSRF_TIME_LIMIT=None,              # o token vale enquanto a sessão valer
)
csrf = CSRFProtect(app)
if config.ATRAS_DE_PROXY:
    # PythonAnywhere/Cloud Run ficam atrás de um proxy HTTPS: usa o IP real e o esquema https.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

seguranca.configurar_log(config.LOG_DIR)
db.criar_tabelas()

for blueprint in BLUEPRINTS:
    app.register_blueprint(blueprint)
acesso.configurar_google(app)


# ---------- Usuário logado (vale para todas as telas) ----------

@app.before_request
def carregar_usuario():
    """Monta g.usuario a partir da sessão GUARDADA NO SERVIDOR.

    O cookie só leva um token aleatório. Se a sessão foi encerrada (logout, troca de
    senha, bloqueio), expirou por inatividade (30 min) ou passou de 8 h, o usuário sai.
    O usuário é relido do banco a cada requisição: bloqueio e rebaixamento valem na hora.
    """
    g.usuario = None
    if request.endpoint == "static":
        return
    token = session.get("sid")
    if not token:
        return
    sessao, motivo = seguranca.validar_sessao(token)
    if not sessao:
        session.clear()
        if motivo == "expirada":
            flash("Sua sessão expirou. Entre novamente.", "erro")
        return
    if sessao["principal"]:
        g.usuario = usuario_principal()
        return
    u = db.consultar_um("SELECT * FROM usuarios WHERE id = ?", (sessao["usuario_id"],))
    if not u or not u["aprovado"]:
        seguranca.encerrar_sessao(token)
        session.clear()
        return
    g.usuario = {"id": u["id"], "nome": u["nome"], "cargo": u["cargo"], "admin": bool(u["admin"]),
                 "principal": False, "precisa_trocar": bool(u["precisa_trocar_senha"]),
                 "tem_senha": bool(u["senha_hash"])}


@app.before_request
def exigir_troca_de_senha():
    """Quem está com senha temporária só acessa a troca de senha (e o Sair)."""
    if g.get("usuario") and g.usuario.get("precisa_trocar") and \
            request.endpoint not in ("acesso.minha_senha", "acesso.logout", "static"):
        return redirect(url_for("acesso.minha_senha"))


@app.after_request
def cabecalhos_de_seguranca(resposta):
    return seguranca.aplicar_cabecalhos(resposta, https=config.COOKIE_SEGURO)


# ---------- Variáveis e filtros dos templates ----------

@app.template_filter("iniciais")
def iniciais(nome: str) -> str:
    """'Carlos Eduardo Conceição' -> 'CC' (o círculo com as iniciais nas listas)."""
    partes = (nome or "").split()
    if not partes:
        return ""
    return (partes[0][0] + (partes[-1][0] if len(partes) > 1 else "")).upper()


# Versão do CSS/JS (data de modificação): muda a cada deploy, então o navegador não usa um arquivo
# antigo do cache com o HTML novo (isso desalinhava a tela de horário).
VERSAO_ESTATICO = str(int(max(os.path.getmtime(os.path.join(app.static_folder, f))
                              for f in ("css/tema.css", "js/app.js"))))


@app.context_processor
def variaveis_globais():
    usuario = g.get("usuario")
    pedidos_de_senha = 0
    if usuario and usuario["admin"]:
        pedidos_de_senha = db.consultar_um("SELECT COUNT(*) AS n FROM solicitacoes_senha WHERE status = ?",
                                           ("pendente",))["n"]
    return {"csrf": generate_csrf(), "fmt": regras.formatar_data, "dias": regras.dias,
            "dias_ferias": regras_ferias.dias_ferias,
            "quando": seguranca.para_brasilia, "usuario": usuario, "pedidos_de_senha": pedidos_de_senha,
            "google_ativo": acesso.GOOGLE_ATIVO, "versao_estatico": VERSAO_ESTATICO,
            "nome_sistema": config.NOME_SISTEMA, "nome_organizacao": config.NOME_ORGANIZACAO}


# ---------- Páginas de erro (sem detalhes internos) ----------

@app.errorhandler(403)
def sem_permissao(_erro):
    return render_template("403.html"), 403


PAGINAS_DE_ERRO = {
    CSRFError: (400, "Sessão expirada", "Recarregue a página e tente de novo."),
    400: (400, "Pedido inválido", "Confira os dados e tente de novo."),
    404: (404, "Página não encontrada", "O endereço não existe ou foi removido."),
    405: (405, "Ação não permitida", "Esta ação não pode ser feita desse jeito."),
    413: (413, "Dados grandes demais", "O formulário enviado é maior do que o permitido."),
    500: (500, "Erro inesperado", "Algo deu errado. Tente de novo em instantes."),
}


def _registrar_pagina_de_erro(erro, codigo, titulo, texto):
    @app.errorhandler(erro)
    def pagina_de_erro(_erro):
        return render_template("erro.html", codigo=codigo, titulo=titulo, texto=texto), codigo


for _erro, _pagina in PAGINAS_DE_ERRO.items():
    _registrar_pagina_de_erro(_erro, *_pagina)


# ---------- Trava de segurança ----------

# Rotas abertas (sem login). Todas as outras precisam de @login_obrigatorio ou @admin_obrigatorio.
ROTAS_PUBLICAS = {"static", "acesso.login", "acesso.esqueci_senha", "acesso.login_google",
                  "acesso.google_callback", "acesso.logout"}
# Rotas POST que um usuário logado (não admin) pode usar. As outras POST exigem admin.
# Ajuste de horário: o visualizador também simula, cria e cancela os próprios pedidos (só o admin aprova/recusa).
POST_DE_QUALQUER_LOGADO = {"acesso.minha_senha", "acesso.logout", "ajustes.simular", "ajustes.troca_opcoes",
                           "ajustes.salvar", "ajustes.cancelar"}


def conferir_rotas_protegidas():
    """Impede o app de subir se alguma rota ficou sem a proteção certa."""
    sem_login, post_sem_admin = [], []
    for regra in app.url_map.iter_rules():
        view = app.view_functions[regra.endpoint]
        if regra.endpoint not in ROTAS_PUBLICAS and not getattr(view, "exige_login", False):
            sem_login.append(regra.endpoint)
        if "POST" in regra.methods and regra.endpoint not in ROTAS_PUBLICAS | POST_DE_QUALQUER_LOGADO \
                and not getattr(view, "so_admin", False):
            post_sem_admin.append(regra.endpoint)
    if sem_login:
        raise RuntimeError(f"Rotas sem @login_obrigatorio: {', '.join(sorted(sem_login))}")
    if post_sem_admin:
        raise RuntimeError(f"Rotas POST sem @admin_obrigatorio: {', '.join(sorted(post_sem_admin))}")


conferir_rotas_protegidas()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)), debug=config.MODO_DEBUG)
