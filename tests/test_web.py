"""A2/M4/XSS/A3/M3: cabeçalhos, escape, validação de entrada, Google só para cadastrados, auditoria."""
import glob
import os
import re
import types
import unittest

from base import Base, RAIZ, SENHA_PADRAO, config, db, seguranca
from rotas import acesso


def ler(arquivo):
    with open(arquivo, encoding="utf-8") as f:
        return f.read()


class TestCabecalhos(Base):
    def test_cabecalhos_em_todas_as_paginas(self):
        c = self.cliente()
        for url in ("/login", "/esqueci-senha", "/nao-existe"):
            h = c.get(url).headers
            self.assertIn("default-src 'self'", h["Content-Security-Policy"])
            self.assertIn("frame-ancestors 'none'", h["Content-Security-Policy"])
            self.assertNotIn("unsafe-inline", h["Content-Security-Policy"])
            self.assertEqual(h["X-Content-Type-Options"], "nosniff")
            self.assertEqual(h["X-Frame-Options"], "DENY")
            self.assertEqual(h["Referrer-Policy"], "strict-origin-when-cross-origin")
            self.assertIn("camera=()", h["Permissions-Policy"])
            self.assertEqual(h["Cache-Control"], "no-store")
            self.assertNotIn("Access-Control-Allow-Origin", h)

    def test_hsts_quando_https(self):
        self.assertNotIn("Strict-Transport-Security", self.cliente().get("/login").headers)
        original = config.COOKIE_SEGURO
        config.COOKIE_SEGURO = True
        try:
            self.assertIn("max-age=31536000", self.cliente().get("/login").headers["Strict-Transport-Security"])
        finally:
            config.COOKIE_SEGURO = original

    def test_pdf_nao_fica_em_cache(self):
        c = self.cliente()
        self.entrar(c)
        self.assertEqual(c.get("/consulta/pdf").headers["Cache-Control"], "no-store")

    def test_templates_sem_script_inline_nem_handlers(self):
        for arquivo in glob.glob(os.path.join(RAIZ, "templates", "*.html")):
            html = ler(arquivo)
            self.assertIsNone(re.search(r"<script>|<script\s+(?!src)|\son[a-z]+=|style=\"", html), arquivo)

    def test_sem_recursos_de_terceiros(self):
        for arquivo in glob.glob(os.path.join(RAIZ, "templates", "*.html")) + [os.path.join(RAIZ, "static/css/tema.css")]:
            self.assertNotIn("googleapis", ler(arquivo), arquivo)


class TestXSSeValidacao(Base):
    def test_nome_com_html_e_escapado(self):
        fid = self.criar_funcionario('<script>alert("x")</script>')
        c = self.cliente()
        self.entrar(c)
        for url in ("/funcionarios", "/ferias", "/horarios", "/consulta", f"/funcionarios/{fid}/editar"):
            html = self.texto(c.get(url))
            self.assertNotIn('<script>alert("x")</script>', html, url)
            self.assertIn("&lt;script&gt;", html, url)

    def test_horarios_validados(self):
        fid = self.criar_funcionario()
        c = self.cliente()
        self.entrar(c)
        for e, s in (("25:00", "26:00"), ("abc", "18:00"), ("18:00", "08:00"), ("08:00", "")):
            r = c.post(f"/horarios/{fid}", data={"csrf": self.token(c, "/consulta"), "entrada_0": e, "saida_0": s})
            self.assertEqual(r.status_code, 400, (e, s))
        self.assertEqual(db.consultar("SELECT * FROM horarios"), [])
        # PSS: almoço de 1h obrigatório (regras_horario.py)
        c.post(f"/horarios/{fid}", data={"csrf": self.token(c, "/consulta"), "entrada_0": "08:00", "saida_0": "13:00",
                                         "almoco_inicio_0": "12:00", "almoco_fim_0": "13:00"})
        self.assertEqual(len(db.consultar("SELECT * FROM horarios")), 1)

    def test_tamanhos_e_valores_permitidos(self):
        c = self.cliente()
        self.entrar(c)
        base = {"csrf": self.token(c, "/consulta"), "cargo": "PSS", "setor": "Atendimento",
                "inicio_contrato": "2026-01-01", "fim_contrato": "2026-12-31"}
        self.assertEqual(c.post("/funcionarios/novo", data={**base, "nome": "x" * 121}).status_code, 400)
        self.assertEqual(c.post("/funcionarios/novo", data={**base, "nome": "Ok", "cargo": "Diretor"}).status_code, 400)
        self.assertEqual(c.post("/funcionarios/novo", data={**base, "nome": "Ok", "inicio_contrato": "31/12/2026"}).status_code, 400)
        fid = self.criar_funcionario()
        self.assertEqual(c.post(f"/ferias/funcionario/{fid}/quinze", data={"csrf": base["csrf"], "dividir": "talvez"}).status_code, 400)
        self.assertEqual(c.post("/ferias/1/status", data={"csrf": base["csrf"], "status": "Inventado"}).status_code, 400)

    def test_requisicao_grande_demais(self):
        c = self.cliente()
        self.entrar(c)
        r = c.post("/funcionarios/novo", data={"csrf": self.token(c, "/consulta"), "nome": "x" * 100_000})
        self.assertEqual(r.status_code, 413)


class TestGoogle(Base):
    def simular(self, info):
        acesso.GOOGLE_ATIVO = True
        acesso.oauth = types.SimpleNamespace(google=types.SimpleNamespace(authorize_access_token=lambda: {"userinfo": info}))
        c = self.cliente()
        r = c.get("/login/google/callback?code=x&state=y", follow_redirects=True)
        return c, r

    def tearDown(self):
        acesso.GOOGLE_ATIVO, acesso.oauth = False, None

    def test_conta_google_desconhecida_nao_cria_usuario(self):
        c, r = self.simular({"sub": "g1", "email": "estranho@gmail.com", "email_verified": True, "name": "X"})
        self.assertIn("não está cadastrada", self.texto(r))
        self.assertIsNone(db.consultar_um("SELECT id FROM usuarios WHERE email = 'estranho@gmail.com'"))

    def test_conta_cadastrada_vincula_e_entra(self):
        uid = self.criar_usuario("bia@gmail.com")
        c, r = self.simular({"sub": "g2", "email": "bia@gmail.com", "email_verified": True})
        self.assertEqual(c.get("/consulta").status_code, 200)
        self.assertEqual(db.consultar_um("SELECT google_id FROM usuarios WHERE id = ?", (uid,))["google_id"], "g2")

    def test_email_nao_verificado_e_conta_bloqueada_recusados(self):
        self.criar_usuario("bia@gmail.com", aprovado=False)
        c, _ = self.simular({"sub": "g3", "email": "bia@gmail.com", "email_verified": True})
        self.assertEqual(c.get("/consulta").status_code, 302)
        c, _ = self.simular({"sub": "g4", "email": "bia@gmail.com", "email_verified": False})
        self.assertEqual(c.get("/consulta").status_code, 302)


class TestAuditoria(Base):
    def test_eventos_registrados_e_tela_so_do_admin(self):
        uid = self.criar_usuario("bia@ex.com")
        bia = self.cliente()
        self.entrar(bia, "bia@ex.com", "errada-123")
        self.entrar(bia, "bia@ex.com", SENHA_PADRAO)
        self.assertEqual(bia.get("/auditoria").status_code, 403)
        self.criar_funcionario()
        acoes = {e["acao"] for e in db.consultar("SELECT acao FROM auditoria")}
        self.assertTrue({"login_falha", "login_ok", "funcionario_criado"} <= acoes, acoes)
        evento = db.consultar_um("SELECT * FROM auditoria WHERE acao = 'login_falha'")
        self.assertEqual((evento["alvo"], evento["ip"]), (f"usuario:{uid}", "10.0.0.1"))

        adm = self.cliente("10.0.0.3")
        self.entrar(adm)
        html = self.texto(adm.get(f"/auditoria?usuario={uid}"))
        self.assertIn("Senha errada", html)
        self.assertNotIn("Cadastrou funcionário", html)  # foi o admin principal, não a Bia
        self.assertIn("Cadastrou funcionário", self.texto(adm.get("/auditoria?usuario=principal")))
        self.assertIn("Nenhum evento", self.texto(adm.get("/auditoria?de=2000-01-01&ate=2000-01-02")))

    def test_horario_de_brasilia(self):
        self.assertEqual(seguranca.para_brasilia("2026-11-29 18:05:00"), "29/11/2026 15:05")

    def test_falha_com_conta_inexistente_nao_grava_o_texto_digitado(self):
        self.entrar(self.cliente(), "talvez-uma-senha-digitada-no-campo-errado", "x")
        dump = str(db.consultar("SELECT * FROM auditoria"))
        self.assertNotIn("talvez-uma-senha", dump)


if __name__ == "__main__":
    unittest.main()
