"""Seção 3: TODA rota exige login (menos as públicas) e toda rota de admin dá 403 para o visualizador."""
import re
import unittest

from base import Base, app_mod, config, db

PUBLICAS = app_mod.ROTAS_PUBLICAS


def montar_url(regra):
    return re.sub(r"<(?:int:)?([a-z_]+)>", lambda m: "aprovar" if m.group(1) == "acao" else "1", regra.rule)


class TestTodasAsRotas(Base):
    def regras(self):
        return [r for r in self.app.url_map.iter_rules() if r.endpoint not in PUBLICAS]

    def test_sem_login_redireciona_para_o_login(self):
        c = self.cliente()
        token = self.token(c)
        for regra in self.regras():
            url = montar_url(regra)
            if "GET" in regra.methods:
                r = c.get(url)
                self.assertEqual(r.status_code, 302, f"GET {url}")
                self.assertIn("/login", r.location, f"GET {url}")
            if "POST" in regra.methods:
                r = c.post(url, data={"csrf": token})
                self.assertEqual(r.status_code, 302, f"POST {url}")
                self.assertIn("/login", r.location, f"POST {url}")

    def test_visualizador_recebe_403_em_todas_as_rotas_de_admin(self):
        self.criar_funcionario()
        self.criar_usuario("vis@ex.com")
        c = self.cliente()
        self.entrar(c, "vis@ex.com", "Usuario#Forte2026")
        token = self.token(c, "/consulta")
        antes = [db.consultar(f"SELECT * FROM {t}") for t in ("funcionarios", "ferias", "horarios", "usuarios")]
        rotas_admin = [r for r in self.regras() if getattr(self.app.view_functions[r.endpoint], "so_admin", False)]
        self.assertEqual({r.endpoint for r in rotas_admin}, {
            "usuarios.lista", "usuarios.novo", "usuarios.redefinir_senha", "usuarios.acao", "usuarios.backup",
            "auditoria.lista", "funcionarios.novo", "funcionarios.editar", "funcionarios.renovar", "funcionarios.alternar",
            "funcionarios.excluir",
            "ferias.mudar_status", "ferias.editar", "ferias.restaurar", "ferias.quinze_dias", "horarios.editar",
            "horarios.sugerir", "horarios.salvar_escala", "ajustes.aprovar", "ajustes.recusar"})
        for regra in rotas_admin:
            url = montar_url(regra)
            if "GET" in regra.methods:
                self.assertEqual(c.get(url).status_code, 403, f"GET {url}")
            if "POST" in regra.methods:
                self.assertEqual(c.post(url, data={"csrf": token, "nome": "X"}).status_code, 403, f"POST {url}")
        depois = [db.consultar(f"SELECT * FROM {t}") for t in ("funcionarios", "ferias", "horarios", "usuarios")]
        self.assertEqual(antes, depois, "o visualizador conseguiu alterar dados")

    def test_visualizador_ve_as_telas_e_exporta_pdf(self):
        self.criar_usuario("vis@ex.com")
        c = self.cliente()
        self.entrar(c, "vis@ex.com", "Usuario#Forte2026")
        for url in ["/consulta", "/funcionarios", "/ferias", "/horarios", "/horarios/escala/0", "/conta/senha"]:
            self.assertEqual(c.get(url).status_code, 200, url)
        for url in ["/consulta/pdf", "/funcionarios/pdf", "/ferias/pdf", "/horarios/pdf"]:
            r = c.get(url)
            self.assertEqual((r.status_code, r.mimetype), (200, "application/pdf"), url)

    def test_post_sem_token_csrf_e_recusado(self):
        c = self.cliente()
        self.entrar(c)
        self.assertEqual(c.post("/funcionarios/novo", data={"nome": "X"}).status_code, 400)
        self.assertEqual(c.post("/logout").status_code, 400)

    def test_nenhuma_acao_que_altera_dados_aceita_get(self):
        for regra in self.app.url_map.iter_rules():
            view = self.app.view_functions[regra.endpoint]
            if getattr(view, "so_admin", False) and regra.methods & {"GET"} and regra.methods & {"POST"}:
                continue  # telas de formulário: GET só mostra, POST grava
            nome = regra.endpoint
            if any(p in nome for p in ("alternar", "excluir", "status", "restaurar", "quinze", "acao", "logout")):
                self.assertNotIn("GET", regra.methods, nome)

    def test_trava_impede_subir_com_rota_desprotegida(self):
        view = self.app.view_functions["consulta.painel"]
        del view.exige_login
        try:
            with self.assertRaises(RuntimeError):
                app_mod.conferir_rotas_protegidas()
        finally:
            view.exige_login = True

    def test_ultimo_admin_nao_pode_ser_rebaixado_bloqueado_nem_excluido(self):
        uid = self.criar_usuario("unico@ex.com", admin=True)
        c = self.cliente()
        self.entrar(c)  # admin principal
        original = config.ADMIN_PASSWORD_HASH
        config.ADMIN_PASSWORD_HASH = ""  # simula servidor sem admin principal configurado
        try:
            for acao in ("rebaixar", "bloquear", "excluir"):
                r = c.post(f"/usuarios/{uid}/{acao}", data={"csrf": self.token(c, "/usuarios")}, follow_redirects=True)
                self.assertIn("último administrador", self.texto(r))
            u = db.consultar_um("SELECT admin, aprovado FROM usuarios WHERE id = ?", (uid,))
            self.assertEqual((u["admin"], u["aprovado"]), (1, 1))
        finally:
            config.ADMIN_PASSWORD_HASH = original


if __name__ == "__main__":
    unittest.main()
