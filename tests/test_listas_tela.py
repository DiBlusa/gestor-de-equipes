"""Telas de lista: quadro largo (Funcionários, Férias, Horários, Auditoria; a Consulta não muda)
e o menu de ações "⋮" de cada funcionário (o mesmo abre pelo botão direito, em app.js)."""
import re
import unittest

from base import Base, db


class TestQuadroLargo(Base):
    def test_listas_usam_o_quadro_largo_e_a_consulta_nao(self):
        c = self.cliente()
        self.entrar(c)
        self.cadastrar_funcionario(c, "Ana Teste")
        for url in ("/funcionarios", "/ferias", "/horarios", "/auditoria"):
            self.assertIn('<main class="container-largo">', self.texto(c.get(url)), url)
        self.assertIn("<main>", self.texto(c.get("/consulta")))


class TestMenuDeAcoes(Base):
    def setUp(self):
        super().setUp()
        self.adm = self.cliente()
        self.entrar(self.adm)
        self.ana = self.cadastrar_funcionario(self.adm, "Ana Teste")
        self.beto = self.cadastrar_funcionario(self.adm, "Beto Teste")

    def menu(self, html, fid):
        achado = re.search(rf'<div class="menu-acoes" id="menu-funcionario-{fid}" role="menu"[^>]*hidden>(.*?)</div>\s*</td>',
                           html, re.S)
        self.assertIsNotNone(achado, f"sem menu do funcionário {fid}")
        return achado.group(1)

    def test_cada_linha_tem_um_botao_que_controla_o_proprio_menu(self):
        html = self.texto(self.adm.get("/funcionarios"))
        for fid, nome in ((self.ana, "Ana Teste"), (self.beto, "Beto Teste")):
            self.assertIn(f'aria-haspopup="menu" aria-expanded="false"\n                aria-controls="menu-funcionario-{fid}" '
                          f'aria-label="Ações de {nome}"', html)
            self.menu(html, fid)
        # Os links soltos na linha sumiram: as ações só existem dentro dos menus
        self.assertNotIn('class="acao"', html)

    def test_menu_tem_as_acoes_na_ordem_com_separador_csrf_e_confirmacao(self):
        menu = self.menu(self.texto(self.adm.get("/funcionarios")), self.ana)
        rotulos = re.findall(r'role="menuitem"[^>]*>(?:<svg.*?</svg>)?([^<]+)<', menu, re.S)
        self.assertEqual([r.strip() for r in rotulos], ["Editar", "Renovar", "Desativar", "Excluir"])
        self.assertLess(menu.index("Renovar"), menu.index('role="separator"'))
        self.assertLess(menu.index('role="separator"'), menu.index("Desativar"))
        self.assertIn(f'href="/funcionarios/{self.ana}/editar"', menu)
        self.assertIn(f'href="/funcionarios/{self.ana}/renovar"', menu)
        self.assertEqual(menu.count('name="csrf"'), 2)
        self.assertIn('data-confirmar="Desativar Ana Teste?"', menu)
        self.assertIn('data-confirmar="Excluir Ana Teste de vez?', menu)
        self.assertEqual(menu.count('class="perigo"'), 2)

    def test_inativo_mostra_reativar_sem_vermelho_e_sem_renovar(self):
        db.executar("UPDATE funcionarios SET ativo = 0 WHERE id = ?", (self.beto,))
        menu = self.menu(self.texto(self.adm.get("/funcionarios?filtro=todos")), self.beto)
        self.assertNotIn("Renovar", menu)
        self.assertIn("Reativar", menu)
        self.assertEqual(menu.count('class="perigo"'), 1)  # só o Excluir

    def enviar_do_menu(self, fid, rotulo):
        """Envia o formulário do menu cujo botão tem esse rótulo, como o navegador faria."""
        menu = self.menu(self.texto(self.adm.get("/funcionarios")), fid)
        for form in re.findall(r"<form .*?</form>", menu, re.S):
            if rotulo in form:
                action = re.search(r'action="([^"]+)"', form).group(1).replace("&amp;", "&")
                csrf = re.search(r'name="csrf" value="([^"]+)"', form).group(1)
                return self.adm.post(action, data={"csrf": csrf})
        self.fail(f"sem formulário {rotulo}")

    def test_acoes_do_menu_continuam_funcionando(self):
        self.assertEqual(self.enviar_do_menu(self.ana, "Desativar").status_code, 302)
        self.assertEqual(db.consultar_um("SELECT ativo FROM funcionarios WHERE id = ?", (self.ana,))["ativo"], 0)
        self.assertEqual(self.enviar_do_menu(self.beto, "Excluir").status_code, 302)
        self.assertIsNone(db.consultar_um("SELECT id FROM funcionarios WHERE id = ?", (self.beto,)))

    def test_visualizador_nao_ve_o_menu(self):
        html = self.texto(self.visualizador().get("/funcionarios"))
        self.assertIn("Ana Teste", html)
        for x in ("data-menu-botao", 'role="menu"', "menuitem", "Renovar", "Excluir"):
            self.assertNotIn(x, html)


if __name__ == "__main__":
    unittest.main()
