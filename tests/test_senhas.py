"""Senhas: política, troca obrigatória, redefinição pelo admin, "esqueci minha senha", nunca em texto puro."""
import os
import re
import unittest

from base import Base, SENHA_PADRAO, PASTA_TEMP, db, senhas

ESQUECI = "Se a conta existir, o administrador foi avisado e vai redefinir sua senha."


def senha_da_tela(html):
    achado = re.search(r'id="senha-temporaria">([^<]+)<', html)
    return achado.group(1) if achado else None


class TestPolitica(unittest.TestCase):
    def test_regras(self):
        self.assertTrue(senhas.problemas_na_senha("curta1"))
        self.assertTrue(senhas.problemas_na_senha("12345678"))
        self.assertTrue(senhas.problemas_na_senha("Senha123"))      # comum (sem diferenciar maiúsculas)
        self.assertTrue(senhas.problemas_na_senha("aaaaaaaaaa"))
        self.assertTrue(senhas.problemas_na_senha("x" * 129))
        self.assertTrue(senhas.problemas_na_senha("Igual#Senha2026", atual="Igual#Senha2026"))
        self.assertEqual(senhas.problemas_na_senha("cavalo bateria grampo"), [])  # sem símbolo obrigatório

    def test_temporaria_forte_e_aleatoria(self):
        a, b = senhas.gerar_temporaria(), senhas.gerar_temporaria()
        self.assertNotEqual(a, b)
        self.assertGreaterEqual(len(a), 14)
        self.assertEqual(senhas.problemas_na_senha(a), [])

    def test_hash_argon2id(self):
        h = senhas.gerar_hash("Teste#Senha2026")
        self.assertTrue(h.startswith("$argon2id$"))
        self.assertEqual(senhas.conferir(h, "Teste#Senha2026"), (True, False))
        self.assertEqual(senhas.conferir(h, "errada"), (False, False))


class TestAlterarSenha(Base):
    def test_valida_e_troca(self):
        self.criar_usuario("bia@ex.com")
        c = self.cliente()
        self.entrar(c, "bia@ex.com", SENHA_PADRAO)
        casos = [({"atual": "errada!!", "nova": "Nova#Senha2026", "confirmacao": "Nova#Senha2026"}, "atual está incorreta"),
                 ({"atual": SENHA_PADRAO, "nova": "curta", "confirmacao": "curta"}, "pelo menos 8"),
                 ({"atual": SENHA_PADRAO, "nova": "senha123", "confirmacao": "senha123"}, "muito comum"),
                 ({"atual": SENHA_PADRAO, "nova": SENHA_PADRAO, "confirmacao": SENHA_PADRAO}, "diferente da atual"),
                 ({"atual": SENHA_PADRAO, "nova": "Nova#Senha2026", "confirmacao": "Outra#Senha2026"}, "confirmação")]
        for dados, msg in casos:
            r = c.post("/conta/senha", data={"csrf": self.token(c, "/conta/senha"), **dados})
            self.assertIn(msg, self.texto(r))
        r = c.post("/conta/senha", data={"csrf": self.token(c, "/conta/senha"), "atual": SENHA_PADRAO,
                                         "nova": "Nova#Senha2026", "confirmacao": "Nova#Senha2026"}, follow_redirects=True)
        self.assertIn("Senha alterada com sucesso", self.texto(r))
        self.assertEqual(self.entrar(self.cliente("10.7.0.1"), "bia@ex.com", "Nova#Senha2026").status_code, 302)

    def test_senha_atual_errada_tem_limite(self):
        self.criar_usuario("bia@ex.com")
        c = self.cliente()
        self.entrar(c, "bia@ex.com", SENHA_PADRAO)
        for _ in range(5):
            c.post("/conta/senha", data={"csrf": self.token(c, "/conta/senha"), "atual": "errada!!",
                                         "nova": "Nova#Senha2026", "confirmacao": "Nova#Senha2026"})
        r = c.post("/conta/senha", data={"csrf": self.token(c, "/conta/senha"), "atual": SENHA_PADRAO,
                                         "nova": "Nova#Senha2026", "confirmacao": "Nova#Senha2026"})
        self.assertEqual(r.status_code, 429)

    def test_admin_principal_ve_instrucoes(self):
        c = self.cliente()
        self.entrar(c)
        self.assertIn("gerar_hash.py", self.texto(c.get("/conta/senha")))


class TestContasPeloAdmin(Base):
    def test_criar_conta_mostra_senha_uma_vez_e_obriga_troca(self):
        adm = self.cliente()
        self.entrar(adm)
        r = adm.post("/usuarios/novo", data={"csrf": self.token(adm, "/usuarios/novo"), "nome": "Carla",
                                              "email": "carla@ex.com", "cargo": "PSS", "nivel": "visualizador"})
        temporaria = senha_da_tela(self.texto(r))
        self.assertTrue(temporaria)
        self.assertIsNone(senha_da_tela(self.texto(adm.get("/usuarios"))), "a senha apareceu de novo")
        u = db.consultar_um("SELECT * FROM usuarios WHERE email = 'carla@ex.com'")
        self.assertEqual((u["aprovado"], u["admin"], u["precisa_trocar_senha"]), (1, 0, 1))

        carla = self.cliente("10.8.0.1")
        self.entrar(carla, "carla@ex.com", temporaria)
        for url in ("/consulta", "/funcionarios", "/consulta/pdf"):
            r = carla.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertIn("/conta/senha", r.location)
        carla.post("/conta/senha", data={"csrf": self.token(carla, "/conta/senha"), "atual": temporaria,
                                         "nova": "Carla#Nova2026", "confirmacao": "Carla#Nova2026"})
        self.assertEqual(carla.get("/consulta").status_code, 200)

    def test_redefinir_senha(self):
        uid = self.criar_usuario("bia@ex.com")
        adm = self.cliente()
        self.entrar(adm)
        self.assertIn("Redefinir a senha de Bia?", self.texto(adm.get(f"/usuarios/{uid}/redefinir-senha")))
        r = adm.post(f"/usuarios/{uid}/redefinir-senha", data={"csrf": self.token(adm, "/usuarios"), "senha_manual": "123"})
        self.assertIn("pelo menos 8", self.texto(r))
        r = adm.post(f"/usuarios/{uid}/redefinir-senha", data={"csrf": self.token(adm, "/usuarios")})
        temporaria = senha_da_tela(self.texto(r))
        self.assertTrue(temporaria)
        self.assertEqual(self.entrar(self.cliente("10.8.0.2"), "bia@ex.com", SENHA_PADRAO).status_code, 401)
        self.assertEqual(self.entrar(self.cliente("10.8.0.3"), "bia@ex.com", temporaria).status_code, 302)

    def test_admin_nao_redefine_a_propria_senha_por_essa_tela(self):
        uid = self.criar_usuario("chefe@ex.com", admin=True)
        c = self.cliente()
        self.entrar(c, "chefe@ex.com", SENHA_PADRAO)
        r = c.post(f"/usuarios/{uid}/redefinir-senha", data={"csrf": self.token(c, "/usuarios")}, follow_redirects=True)
        self.assertIn("Minha conta", self.texto(r))
        self.assertIsNone(senha_da_tela(self.texto(r)))


class TestEsqueciSenha(Base):
    def test_mesma_mensagem_e_limite_de_3_por_hora(self):
        uid = self.criar_usuario("bia@ex.com")
        for email in ("bia@ex.com", "ninguem@ex.com", "admin"):
            c = self.cliente()
            r = c.post("/esqueci-senha", data={"csrf": self.token(c, "/esqueci-senha"), "usuario": email}, follow_redirects=True)
            self.assertIn(ESQUECI, self.texto(r))
        for _ in range(5):
            c = self.cliente()
            c.post("/esqueci-senha", data={"csrf": self.token(c, "/esqueci-senha"), "usuario": "bia@ex.com"})
        n = db.consultar_um("SELECT COUNT(*) n FROM solicitacoes_senha WHERE usuario_id = ?", (uid,))["n"]
        self.assertEqual(n, 3)
        self.assertEqual(db.consultar_um("SELECT COUNT(*) n FROM solicitacoes_senha")["n"], 3)  # inexistente não gera nada

    def test_admin_ve_o_pedido_e_ao_redefinir_vira_atendida(self):
        uid = self.criar_usuario("bia@ex.com")
        c = self.cliente()
        c.post("/esqueci-senha", data={"csrf": self.token(c, "/esqueci-senha"), "usuario": "bia@ex.com"})
        adm = self.cliente("10.0.0.9")
        self.entrar(adm)
        html = self.texto(adm.get("/usuarios"))
        self.assertIn("Pedidos de redefinição de senha", html)
        self.assertIn('class="contador"', html)
        adm.post(f"/usuarios/{uid}/redefinir-senha", data={"csrf": self.token(adm, "/usuarios")})
        self.assertEqual(db.consultar_um("SELECT status FROM solicitacoes_senha")["status"], "atendida")


class TestContadorDoMenu(Base):
    def contador(self, adm):
        achado = re.search(r'class="contador"[^>]*>(\d+)<', self.texto(adm.get("/consulta")))
        return int(achado.group(1)) if achado else 0

    def test_conta_so_pedidos_de_senha_e_nao_contas_bloqueadas(self):
        self.criar_usuario("bloq@ex.com", nome="Bloq", aprovado=False)
        self.criar_usuario("bia@ex.com")
        adm = self.cliente("10.0.0.9")
        self.entrar(adm)
        self.assertEqual(self.contador(adm), 0, "conta bloqueada não é pendência")
        c = self.cliente()
        c.post("/esqueci-senha", data={"csrf": self.token(c, "/esqueci-senha"), "usuario": "bia"})
        self.assertEqual(self.contador(adm), 1)


class TestSenhaNuncaEmTextoPuro(Base):
    def test_banco_e_log_nao_tem_as_senhas(self):
        usadas = [SENHA_PADRAO, "Nova#Senha2026", "errada-123", "Manual#Senha2026"]
        uid = self.criar_usuario("bia@ex.com")
        c = self.cliente()
        self.entrar(c, "bia@ex.com", "errada-123")
        self.entrar(c, "bia@ex.com", SENHA_PADRAO)
        c.post("/conta/senha", data={"csrf": self.token(c, "/conta/senha"), "atual": SENHA_PADRAO,
                                     "nova": "Nova#Senha2026", "confirmacao": "Nova#Senha2026"})
        adm = self.cliente("10.0.0.8")
        self.entrar(adm)
        adm.post(f"/usuarios/{uid}/redefinir-senha", data={"csrf": self.token(adm, "/usuarios"), "senha_manual": "Manual#Senha2026"})
        dump = "\n".join(str(l) for t in ("usuarios", "auditoria", "tentativas", "sessoes", "solicitacoes_senha")
                         for l in db.consultar(f"SELECT * FROM {t}"))
        with open(os.path.join(PASTA_TEMP, "logs", "app.log"), encoding="utf-8") as f:
            log = f.read()
        for s in usadas:
            self.assertNotIn(s, dump, s)
            self.assertNotIn(s, log, s)


if __name__ == "__main__":
    unittest.main()
