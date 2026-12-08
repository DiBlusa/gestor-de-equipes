"""Base dos testes: configura um ambiente isolado (banco e logs temporários) ANTES de importar o app.

Rodar todos os testes (na pasta do projeto):
    python -m unittest discover -s tests -v
"""
import os
import re
import secrets
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

PASTA_TEMP = tempfile.mkdtemp(prefix="ephen-testes-")
os.environ.update({
    "SECRET_KEY": secrets.token_hex(32),
    "SESSION_COOKIE_SECURE": "false",          # o cliente de teste usa http
    "SQLITE_PATH": os.path.join(PASTA_TEMP, "teste.db"),
    "LOG_DIR": os.path.join(PASTA_TEMP, "logs"),
    "BACKUP_DIR": os.path.join(PASTA_TEMP, "backups"),
    "ADMIN_USER": "admin",
    "GOOGLE_CLIENT_ID": "",
    "GOOGLE_CLIENT_SECRET": "",
})
os.environ.pop("DATABASE_URL", None)

import senhas  # noqa: E402

SENHA_ADMIN = "Principal#Forte2026"
os.environ["ADMIN_PASSWORD_HASH"] = senhas.gerar_hash(SENHA_ADMIN)

import app as app_mod  # noqa: E402
import config  # noqa: E402
import db  # noqa: E402
import logins  # noqa: E402
import seguranca  # noqa: E402

SENHA_PADRAO = "Usuario#Forte2026"


class Base(unittest.TestCase):
    def setUp(self):
        for sufixo in ("", "-wal", "-shm"):
            caminho = db.SQLITE_PATH + sufixo
            if os.path.exists(caminho):
                os.remove(caminho)
        db.criar_tabelas()
        self.app = app_mod.app
        self.app.config["TESTING"] = True  # (o CSRF continua LIGADO nos testes, de propósito)

    # ---------- ajudantes ----------
    def cliente(self, ip="10.0.0.1"):
        c = self.app.test_client()
        c.environ_base["REMOTE_ADDR"] = ip
        return c

    @staticmethod
    def token(cliente, url="/login"):
        achado = re.search(r'name="csrf" value="([^"]+)', cliente.get(url).get_data(as_text=True))
        assert achado, f"sem token CSRF em {url}"
        return achado.group(1)

    def entrar(self, cliente, usuario="admin", senha=SENHA_ADMIN):
        return cliente.post("/login", data={"csrf": self.token(cliente), "usuario": usuario, "senha": senha})

    def criar_usuario(self, email="bia@ex.com", senha=SENHA_PADRAO, *, nome="Bia", admin=False,
                      aprovado=True, precisa_trocar=False, hash_pronto=None, login=None):
        usados = {u["login"] for u in db.consultar("SELECT login FROM usuarios WHERE login IS NOT NULL")}
        return db.inserir(
            "INSERT INTO usuarios (nome, login, email, cargo, senha_hash, aprovado, admin, precisa_trocar_senha) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (nome, login or logins.login_livre(nome, usados), email, "Estagiário",
             hash_pronto or (senhas.gerar_hash(senha) if senha else None), aprovado, admin, precisa_trocar))

    def cadastrar_funcionario(self, cliente, nome, inicio="2026-01-01", fim="2026-12-31", cargo="PSS", setor="Atendimento"):
        """Cadastra pela tela (POST /funcionarios/novo, cliente admin) e devolve o id. inicio/fim: date ou "AAAA-MM-DD"."""
        r = cliente.post("/funcionarios/novo", data={
            "csrf": self.token(cliente, "/consulta"), "nome": nome, "cargo": cargo, "setor": setor,
            "inicio_contrato": str(inicio), "fim_contrato": str(fim)})
        assert r.status_code == 302, self.texto(r)
        return db.consultar_um("SELECT id FROM funcionarios WHERE nome = ?", (nome,))["id"]

    def criar_funcionario(self, nome="Ana Teste"):
        c = self.cliente("10.9.9.9")
        self.entrar(c)
        return self.cadastrar_funcionario(c, nome)

    def visualizador(self, email="vis@ex.com", nome="Vera", ip="10.0.0.3"):
        """Cria uma conta de visualizador e devolve um cliente já logado com ela."""
        self.criar_usuario(email, nome=nome)
        c = self.cliente(ip)
        login = db.consultar_um("SELECT login FROM usuarios WHERE email = ?", (email,))["login"]
        self.entrar(c, usuario=login, senha=SENHA_PADRAO)
        return c

    def texto(self, resposta):
        return resposta.get_data(as_text=True)
