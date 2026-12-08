"""A1/B1/B5/M1: limite de tentativas, mensagens genéricas, tempo igual, rehash e redirecionamento seguro."""
import unittest
from unittest import mock

from werkzeug.security import generate_password_hash

from base import Base, SENHA_PADRAO, db, senhas

INVALIDO = "Usuário ou senha inválidos."
BLOQUEIO = "Muitas tentativas. Tente novamente em alguns minutos."


class TestLogin(Base):
    def test_mensagem_generica_para_conta_existente_e_inexistente(self):
        self.criar_usuario("bia@ex.com")
        c = self.cliente()
        r1 = self.entrar(c, "bia@ex.com", "errada-123")
        r2 = self.entrar(c, "ninguem@ex.com", "errada-123")
        self.assertIn(INVALIDO, self.texto(r1))
        self.assertIn(INVALIDO, self.texto(r2))
        self.assertEqual(r1.status_code, r2.status_code)

    def test_cinco_erros_bloqueiam_a_conta_mesmo_com_a_senha_certa(self):
        self.criar_usuario("bia@ex.com")
        c = self.cliente()
        for _ in range(4):
            self.assertIn(INVALIDO, self.texto(self.entrar(c, "bia@ex.com", "errada-123")))
        self.assertIn(BLOQUEIO, self.texto(self.entrar(c, "bia@ex.com", "errada-123")))   # 5º erro
        r = self.entrar(c, "bia@ex.com", SENHA_PADRAO)                                    # certa, mas bloqueada
        self.assertEqual(r.status_code, 429)
        self.assertIn(BLOQUEIO, self.texto(r))
        self.assertEqual(c.get("/consulta").status_code, 302)

    def test_bloqueio_e_por_conta_e_fica_no_banco(self):
        self.criar_usuario("bia@ex.com")
        self.criar_usuario("caio@ex.com", nome="Caio")
        c = self.cliente()
        for _ in range(5):
            self.entrar(c, "bia@ex.com", "errada-123")
        # A chave do bloqueio é o login da conta ("bia"), mesmo quando a pessoa digitou o e-mail.
        self.assertEqual(db.consultar_um("SELECT COUNT(*) n FROM tentativas WHERE conta = ? AND sucesso = ?",
                                         ("bia", False))["n"], 5)
        self.assertEqual(self.entrar(c, "caio@ex.com", SENHA_PADRAO).status_code, 302)  # outra conta entra

    def test_acerto_zera_o_contador(self):
        self.criar_usuario("bia@ex.com")
        for _ in range(2):
            c = self.cliente()
            for _ in range(4):
                self.entrar(c, "bia@ex.com", "errada-123")
            self.assertEqual(self.entrar(c, "bia@ex.com", SENHA_PADRAO).status_code, 302)

    def test_admin_desbloqueia_a_conta(self):
        uid = self.criar_usuario("bia@ex.com")
        c = self.cliente()
        for _ in range(5):
            self.entrar(c, "bia@ex.com", "errada-123")
        adm = self.cliente("10.0.0.2")
        self.entrar(adm)
        self.assertIn("Bloqueado por tentativas", self.texto(adm.get("/usuarios")))
        adm.post(f"/usuarios/{uid}/desbloquear", data={"csrf": self.token(adm, "/usuarios")})
        self.assertEqual(self.entrar(self.cliente(), "bia@ex.com", SENHA_PADRAO).status_code, 302)

    def test_limite_por_ip(self):
        c = self.cliente("10.1.1.1")
        for i in range(20):
            self.entrar(c, f"pessoa{i}@ex.com", "errada-123")
        r = self.entrar(c, "outra@ex.com", "errada-123")
        self.assertEqual(r.status_code, 429)
        self.assertIn(BLOQUEIO, self.texto(r))
        self.assertIn(INVALIDO, self.texto(self.entrar(self.cliente("10.2.2.2"), "x@ex.com", "errada-123")))

    def test_sempre_um_unico_calculo_de_hash(self):
        self.criar_usuario("bia@ex.com")
        self.criar_usuario("google@ex.com", senha=None)
        original = senhas.conferir
        casos = [("bia@ex.com", "errada-123"), ("ninguem@ex.com", "errada-123"),
                 ("google@ex.com", "errada-123"), ("admin", "errada-123"), ("bia@ex.com", SENHA_PADRAO)]
        for usuario, senha in casos:
            with mock.patch.object(senhas, "conferir", side_effect=original) as espiao:
                self.entrar(self.cliente(f"10.3.0.{len(usuario)}"), usuario, senha)
            self.assertEqual(espiao.call_count, 1, usuario)

    def test_hash_antigo_vira_argon2_no_login_certo(self):
        uid = self.criar_usuario("velha@ex.com", hash_pronto=generate_password_hash(SENHA_PADRAO))
        self.assertTrue(db.consultar_um("SELECT senha_hash FROM usuarios WHERE id = ?", (uid,))["senha_hash"].startswith("scrypt:"))
        self.assertEqual(self.entrar(self.cliente(), "velha@ex.com", SENHA_PADRAO).status_code, 302)
        self.assertTrue(db.consultar_um("SELECT senha_hash FROM usuarios WHERE id = ?", (uid,))["senha_hash"].startswith("$argon2id$"))

    def test_conta_bloqueada_pelo_admin_nao_entra(self):
        self.criar_usuario("bia@ex.com", aprovado=False)
        c = self.cliente()
        r = self.entrar(c, "bia@ex.com", SENHA_PADRAO)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(c.get("/consulta").status_code, 302)

    def test_redirecionamento_so_para_rotas_internas(self):
        perigosos = ["https://mal.com", "//mal.com", "/\\mal.com", "\\\\mal.com", "javascript:alert(1)", "/ok%0d%0aX:%20y", "%2F%2Fmal.com"]
        for destino in perigosos:
            c = self.cliente(f"10.4.{len(destino)}.1")
            r = c.post("/login?proximo=" + destino, data={"csrf": self.token(c), "usuario": "admin", "senha": "Principal#Forte2026"})
            self.assertTrue(r.location.endswith("/consulta"), destino)
        c = self.cliente("10.4.0.9")
        r = c.post("/login?proximo=/ferias", data={"csrf": self.token(c), "usuario": "admin", "senha": "Principal#Forte2026"})
        self.assertTrue(r.location.endswith("/ferias"))

    def test_nao_existe_mais_cadastro_publico(self):
        self.assertEqual(self.cliente().get("/cadastro").status_code, 404)


if __name__ == "__main__":
    unittest.main()
