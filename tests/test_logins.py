"""Login gerado a partir do nome (primeira letra + último sobrenome)."""
import sqlite3

from base import SENHA_PADRAO, Base, db, logins


class TestGerarLogin(Base):
    def test_exemplos(self):
        casos = {
            "Carlos Eduardo Conceição": "cconceicao",
            "carlos eduardo conceição": "cconceicao",
            "  Ana   Maria da Silva  ": "asilva",
            "João Pereira Filho": "jpereira",
            "José Santos Júnior": "jsantos",
            "Carlos": "carlos",
            "Maria D'Ávila": "mdavila",
            "Pedro Souza-Lima": "psouzalima",
            "": "usuario",
        }
        for nome, esperado in casos.items():
            with self.subTest(nome=nome):
                self.assertEqual(logins.base_do_login(nome), esperado)

    def test_repetido_ganha_numero_e_admin_e_reservado(self):
        self.assertEqual(logins.login_livre("Carlos Conceição", {"cconceicao"}), "cconceicao2")
        self.assertEqual(logins.login_livre("Carlos Conceição", {"cconceicao", "cconceicao2"}), "cconceicao3")
        self.assertEqual(logins.login_livre("Admin", set()), "admin2")  # "admin" é o admin principal


class TestLoginNaTela(Base):
    def test_entra_pelo_login_e_tambem_pelo_email(self):
        self.criar_usuario("carlos@ex.com", nome="Carlos Eduardo Conceição")
        self.assertEqual(db.consultar_um("SELECT login FROM usuarios")["login"], "cconceicao")
        self.assertEqual(self.entrar(self.cliente(), "cconceicao", SENHA_PADRAO).status_code, 302)
        self.assertEqual(self.entrar(self.cliente(), "CConceicao ", SENHA_PADRAO).status_code, 302)
        self.assertEqual(self.entrar(self.cliente(), "carlos@ex.com", SENHA_PADRAO).status_code, 302)
        self.assertEqual(self.entrar(self.cliente(), "cconceicao", "errada-123").status_code, 401)

    def test_admin_cria_conta_com_login_gerado_e_repetido(self):
        adm = self.cliente("10.0.0.2")
        self.entrar(adm)
        for email in ("m1@ex.com", "m2@ex.com"):
            r = adm.post("/usuarios/novo", data={"csrf": self.token(adm, "/usuarios/novo"), "nome": "Carlos Eduardo Conceição",
                                                 "email": email, "cargo": "PSS", "nivel": "visualizador"})
            self.assertEqual(r.status_code, 200)
        self.assertIn("cconceicao2", self.texto(r))  # login aparece junto com a senha temporária
        lista = [u["login"] for u in db.consultar("SELECT login FROM usuarios ORDER BY id")]
        self.assertEqual(lista, ["cconceicao", "cconceicao2"])

    def test_admin_pode_escolher_o_login(self):
        adm = self.cliente("10.0.0.2")
        self.entrar(adm)
        dados = {"nome": "Carlos Conceição", "email": "m@ex.com", "cargo": "", "nivel": "visualizador"}
        r = adm.post("/usuarios/novo", data={**dados, "csrf": self.token(adm, "/usuarios/novo"), "login": "Carlos.A"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(db.consultar_um("SELECT login FROM usuarios")["login"], "carlos.a")
        for ruim in ("carlos.a", "admin", "com espaço", "ç"):
            with self.subTest(login=ruim):
                r = adm.post("/usuarios/novo", data={**dados, "email": "outro@ex.com",
                                                     "csrf": self.token(adm, "/usuarios/novo"), "login": ruim})
                self.assertEqual(r.status_code, 400)

    def test_banco_antigo_ganha_login_na_migracao(self):
        # Simula um banco de antes da mudança: tabela sem a coluna login.
        conn = sqlite3.connect(db.SQLITE_PATH)
        conn.executescript("""
            DROP INDEX IF EXISTS idx_usuarios_login;
            DROP TABLE IF EXISTS solicitacoes_senha; DROP TABLE IF EXISTS sessoes; DROP TABLE usuarios;
            CREATE TABLE usuarios (id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
                cargo TEXT, senha_hash TEXT, google_id TEXT UNIQUE, aprovado BOOLEAN NOT NULL DEFAULT FALSE,
                admin BOOLEAN NOT NULL DEFAULT FALSE, criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
            INSERT INTO usuarios (nome, email) VALUES ('Carlos Eduardo Conceição', 'a@ex.com'),
                ('Cláudio Conceição', 'b@ex.com'), ('Bia', 'c@ex.com');
        """)
        conn.close()
        db.criar_tabelas()
        db.criar_tabelas()  # rodar de novo não muda nada
        lista = [u["login"] for u in db.consultar("SELECT login FROM usuarios ORDER BY id")]
        self.assertEqual(lista, ["cconceicao", "cconceicao2", "bia"])
