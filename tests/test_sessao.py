"""A4: sessão no servidor, novo ID a cada login, logout que invalida, 30 min de inatividade, 8 h no máximo."""
import unittest
from datetime import timedelta

from base import Base, SENHA_PADRAO, db, seguranca


def cookie_sessao(cliente):
    return cliente.get_cookie("session").value


class TestSessao(Base):
    def test_token_guardado_so_como_hash(self):
        c = self.cliente()
        self.entrar(c)
        s = db.consultar_um("SELECT * FROM sessoes")
        self.assertEqual(len(s["token_hash"]), 64)
        with self.app.test_request_context():
            pass
        self.assertNotIn(s["token_hash"], cookie_sessao(c))

    def test_novo_id_de_sessao_a_cada_login(self):
        c = self.cliente()
        self.entrar(c)
        primeiro = db.consultar_um("SELECT token_hash FROM sessoes")["token_hash"]
        c.post("/logout", data={"csrf": self.token(c, "/consulta")})
        self.entrar(c)
        segundo = db.consultar_um("SELECT token_hash FROM sessoes")["token_hash"]
        self.assertNotEqual(primeiro, segundo)
        self.assertEqual(db.consultar_um("SELECT COUNT(*) n FROM sessoes")["n"], 1)

    def test_logout_invalida_no_servidor_mesmo_reusando_o_cookie(self):
        c = self.cliente()
        self.entrar(c)
        cookie_antigo = cookie_sessao(c)
        c.post("/logout", data={"csrf": self.token(c, "/consulta")})
        ladrao = self.cliente("10.6.6.6")
        ladrao.set_cookie("session", cookie_antigo)
        self.assertEqual(ladrao.get("/consulta").status_code, 302)

    def test_expira_com_30_minutos_sem_uso(self):
        c = self.cliente()
        self.entrar(c)
        velho = seguranca.para_texto(seguranca.agora_utc() - timedelta(minutes=31))
        db.executar("UPDATE sessoes SET ultimo_acesso = ?", (velho,))
        r = c.get("/consulta")
        self.assertEqual(r.status_code, 302)
        self.assertIn("expirou", self.texto(c.get("/login")))

    def test_expira_com_8_horas_mesmo_em_uso(self):
        c = self.cliente()
        self.entrar(c)
        db.executar("UPDATE sessoes SET criada_em = ?", (seguranca.para_texto(seguranca.agora_utc() - timedelta(hours=8, minutes=1)),))
        self.assertEqual(c.get("/consulta").status_code, 302)

    def test_trocar_senha_derruba_as_outras_sessoes(self):
        self.criar_usuario("bia@ex.com")
        a, b = self.cliente("10.0.0.1"), self.cliente("10.0.0.2")
        self.entrar(a, "bia@ex.com", SENHA_PADRAO)
        self.entrar(b, "bia@ex.com", SENHA_PADRAO)
        r = a.post("/conta/senha", data={"csrf": self.token(a, "/conta/senha"), "atual": SENHA_PADRAO,
                                         "nova": "Nova#Senha2026x", "confirmacao": "Nova#Senha2026x"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(a.get("/consulta").status_code, 200)   # quem trocou continua
        self.assertEqual(b.get("/consulta").status_code, 302)   # o outro navegador caiu

    def test_redefinir_e_bloquear_derrubam_as_sessoes_do_usuario(self):
        for acao in ("redefinir", "bloquear"):
            self.setUp()
            uid = self.criar_usuario("bia@ex.com")
            bia = self.cliente("10.0.0.5")
            self.entrar(bia, "bia@ex.com", SENHA_PADRAO)
            adm = self.cliente("10.0.0.6")
            self.entrar(adm)
            url = f"/usuarios/{uid}/redefinir-senha" if acao == "redefinir" else f"/usuarios/{uid}/bloquear"
            adm.post(url, data={"csrf": self.token(adm, "/usuarios")})
            self.assertEqual(bia.get("/consulta").status_code, 302, acao)


if __name__ == "__main__":
    unittest.main()
