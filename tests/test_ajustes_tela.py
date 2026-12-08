"""Ajuste de horário (telas): a tela, a lista de pedidos, o detalhe, o modal de recusa e o perfil."""
import html
import json
import re
from datetime import timedelta

from base import db
from test_ajustes import QUA, QUI, SEG, BaseAjustes, dia

import regras
import regras_ajuste as ra


class TestTelaAjustes(BaseAjustes):
    def tela(self, c=None, **params):
        url = "/ajustes?" + "&".join(f"{k}={v}" for k, v in params.items())
        return self.texto((c or self.adm).get(url))

    def test_tela_tem_as_duas_opcoes_e_o_formulario_de_editar_horario(self):
        h = self.tela(fid=self.ana, data=QUA)
        self.assertIn("Trocar horário", h)
        self.assertIn("Trocar com colega", h)
        for antigo in ("Mover horas", "Horário especial", "Copiar segunda", "+ Turno", "Voltar ao horário normal"):
            self.assertNotIn(antigo, h)
        self.assertIn('id="form-ajuste" data-modo="ajuste"', h)
        self.assertIn('class="tabela-semana"', h)              # o partial da tela de editar horário
        self.assertIn('name="entrada_2" value="09:00"', h)    # preenchido com o horário efetivo
        self.assertIn('data-limpar="2"', h)                   # o ✕ "limpar dia"
        self.assertIn("01/03 a 05/03/2027", h)
        self.assertIn(f'href="/ajustes?fid={self.ana}&amp;data=2027-02-22"', h)  # semana anterior
        self.assertIn(f'href="/ajustes?fid={self.ana}&amp;data=2027-03-08"', h)  # próxima semana
        semana = json.loads(html.unescape(re.search(r'data-semana="([^"]+)"', h).group(1)))
        self.assertEqual((semana["segunda"], semana["total"], semana["carga"]), (SEG, 1200, 1200))
        self.assertNotIn("<script>", h)  # CSP: nada de script inline

    def test_dia_com_ajuste_aprovado_vem_pintado_e_preenchido(self):
        aid = self.trocar_horario(self.adm, self.mover_ana()).get_json()["id"]
        self.acao(self.adm, aid, "aprovar")
        h = self.tela(fid=self.ana, data=QUA)
        self.assertIn('<tbody class="dia origem-ajuste" data-dia="3">', h)
        self.assertIn('name="saida_3" value="17:00"', h)
        self.assertIn('name="entrada_2" value=""', h)  # quarta de folga

    def test_lista_detalhe_e_tipos_antigos(self):
        aid = self.trocar_com_colega(self.adm, {"data": QUA, "inicio": "09:00", "fim": "13:00"}, self.beto,
                                     compensa={"data": QUI, "inicio": "13:00", "fim": "17:00"}).get_json()["id"]
        antigo = db.inserir("INSERT INTO ajustes_horario (tipo, motivo, status, criado_por, criado_por_nome, criado_em) "
                            "VALUES (?, ?, ?, ?, ?, ?)", ("REMANEJAR", "teste antigo", "PENDENTE", "admin principal", "admin", "2026-12-01 10:00:00"))
        lista = self.tela()
        self.assertIn(f'href="/ajustes/{aid}"', lista)
        self.assertIn("Aguardando aprovação", lista)
        self.assertIn(f"#{antigo}</strong> Trocar horário", lista)  # tipo antigo com o nome novo
        detalhe = self.texto(self.adm.get(f"/ajustes/{aid}"))
        for trecho in ("Pedido #", "Trocar com colega", "Ana Manhã sai de qua 09:00–13:00.", "Antes", "Depois",
                       "Beto Tarde", "prova", "Aguardando aprovação"):
            self.assertIn(trecho, detalhe)
        self.assertEqual(self.adm.get("/ajustes/9999").status_code, 404)

    def test_recusa_tem_modal_e_formulario_sem_javascript(self):
        aid = self.trocar_horario(self.adm, self.mover_ana()).get_json()["id"]
        lista = self.tela()
        self.assertIn('<dialog id="modal-recusa"', lista)
        self.assertIn(f'data-recusar="/ajustes/{aid}/recusar"', lista)
        self.assertIn(f'href="/ajustes/{aid}#recusar"', lista)  # sem JavaScript: vai ao detalhe
        detalhe = self.texto(self.adm.get(f"/ajustes/{aid}"))
        self.assertIn('id="recusar"', detalhe)
        self.assertIn('name="motivo_recusa"', detalhe)

    def test_motivo_da_recusa_na_lista_e_no_detalhe(self):
        com = self.trocar_horario(self.adm, self.mover_ana()).get_json()["id"]
        sem = self.trocar_horario(self.adm, self.mover_ana()).get_json()["id"]
        self.acao(self.adm, com, "recusar", motivo_recusa="O setor fica sem ninguém")
        self.acao(self.adm, sem, "recusar")
        lista = self.tela()
        self.assertIn("Motivo da recusa: O setor fica sem ninguém", lista)
        self.assertIn("Motivo da recusa: Sem motivo informado", lista)
        self.assertIn("Sem motivo informado", self.texto(self.adm.get(f"/ajustes/{sem}")))
        self.assertIn("O setor fica sem ninguém", self.texto(self.adm.get(f"/ajustes/{com}")))

    def test_visualizador_ve_sem_aprovar_nem_recusar_e_so_cancela_o_seu(self):
        do_admin = self.trocar_horario(self.adm, self.mover_ana()).get_json()["id"]
        vis = self.visualizador()
        do_vis = self.trocar_horario(vis, self.mover_ana()).get_json()["id"]
        lista = self.tela(vis)
        self.assertIn("Trocar horário", lista)          # pode criar
        self.assertNotIn("/aprovar", lista)
        self.assertNotIn("data-recusar", lista)
        self.assertNotIn("modal-recusa", lista)
        self.assertIn(f"/ajustes/{do_vis}/cancelar", lista)
        self.assertNotIn(f"/ajustes/{do_admin}/cancelar", lista)
        detalhe = self.texto(vis.get(f"/ajustes/{do_admin}"))
        self.assertIn("Antes", detalhe)                 # o detalhe abre para qualquer usuário logado
        self.assertNotIn('id="recusar"', detalhe)

    def test_perfil_mostra_os_ajustes_aprovados_da_semana_atual(self):
        segunda = ra.segunda_da_semana(regras.hoje())
        qua, qui = (segunda + timedelta(days=2)).isoformat(), (segunda + timedelta(days=3)).isoformat()
        r = self.post_json(self.adm, "/ajustes", {"tipo": "TROCAR_HORARIO", "motivo": "prova", "semana": segunda.isoformat(),
                                                  "dias": [dia(self.ana, qua), dia(self.ana, qui, ("09:00", "17:00"))]})
        self.acao(self.adm, r.get_json()["id"], "aprovar")
        perfil = self.texto(self.adm.get(f"/funcionarios/{self.ana}"))
        self.assertIn('<span class="selo ajuste">ajuste</span> Esta semana:', perfil)
        self.assertIn("09:00–17:00", perfil)
        self.assertIn("Ajustar horário de um dia", perfil)

    def test_menu_tem_ajustar_horario_e_tela_sem_funcionarios(self):
        self.assertIn('href="/ajustes"', self.texto(self.adm.get("/consulta")))
        db.executar("UPDATE funcionarios SET ativo = ?", (False,))
        self.assertIn("Nenhum estagiário ou contratado ativo.", self.tela())


class TestTelaQuemPode(BaseAjustes):
    def test_pss_fora_da_lista_e_sem_link_no_perfil(self):
        pss = self.cadastrar("Paula PSS", ("08:00", "17:00"), cargo="PSS", almoco=("12:00", "13:00"))
        h = self.texto(self.adm.get(f"/ajustes?fid={pss}"))
        self.assertNotIn(f'<option value="{pss}"', h)
        self.assertIn("Só estagiários e contratados.", h)
        self.assertNotIn("Ajustar horário de um dia", self.texto(self.adm.get(f"/funcionarios/{pss}")))
        self.assertIn("Ajustar horário de um dia", self.texto(self.adm.get(f"/funcionarios/{self.ana}")))


class TestBuscaPedidos(BaseAjustes):
    """Busca na lista de pedidos pelo nome do funcionário do ajuste (na troca, também pelo colega)."""

    def setUp(self):
        super().setUp()
        self.joao = self.cadastrar("João Mário Silva", ("09:00", "13:00"))
        self.marcela = self.cadastrar("Marcela Dias", ("09:00", "13:00"))
        self.p_ana = self.trocar_horario(self.adm, self.mover_ana()).get_json()["id"]
        self.p_troca = self.trocar_com_colega(self.adm, {"data": QUA, "inicio": "09:00", "fim": "13:00"}, self.beto,
                                              para={"inicio": "13:00", "fim": "17:00"}).get_json()["id"]
        self.p_joao = self.trocar_horario(self.adm, [dia(self.joao, QUA), dia(self.joao, QUI, ("09:00", "17:00"))]).get_json()["id"]
        self.p_marcela = self.trocar_horario(self.adm, [dia(self.marcela, QUA), dia(self.marcela, QUI, ("09:00", "17:00"))]).get_json()["id"]

    def buscar(self, termo, c=None):
        from urllib.parse import quote
        h = self.texto((c or self.adm).get("/ajustes?busca=" + quote(termo)))
        lista = h.split("data-pedidos-lista>", 1)[1].split("</main>", 1)[0]
        ids = []
        for i in re.findall(r'href="/ajustes/(\d+)"', lista):
            if int(i) not in ids:
                ids.append(int(i))
        return h, lista, ids

    def test_nome_completo_parte_sem_acento_e_maiusculas(self):
        for termo in ("Ana Manhã", "manh", "ANA MANHÃ", "ana manha"):
            with self.subTest(termo=termo):
                self.assertEqual(self.buscar(termo)[2], [self.p_troca, self.p_ana])
        self.assertEqual(self.buscar("joao")[2], [self.p_joao])
        self.assertEqual(self.buscar("JOÃO")[2], [self.p_joao])
        self.assertEqual(self.buscar("mar")[2], [self.p_marcela, self.p_joao])  # Marcela e João Mário

    def test_troca_aparece_pelo_nome_do_colega(self):
        self.assertEqual(self.buscar("beto")[2], [self.p_troca])

    def test_contagem_e_sem_resultado(self):
        _, lista, _ = self.buscar("Ana")
        self.assertIn("2 pedidos encontrados", lista)
        self.assertIn("1 pedido encontrado", self.buscar("Marcela")[1])
        h, lista, ids = self.buscar("zzz")
        self.assertEqual(ids, [])
        self.assertIn("Nenhum pedido encontrado para 'zzz'", lista)
        self.assertNotIn("Nenhum pedido ainda.", lista)
        self.assertIn('value="zzz"', h)                      # o campo continua com o texto
        self.assertRegex(h, r'data-busca-limpar\s*>Limpar')  # "Limpar" aparece com busca ativa

    def test_sem_busca_mostra_tudo_na_mesma_ordem(self):
        h, lista, ids = self.buscar("")
        self.assertEqual(ids, [self.p_marcela, self.p_joao, self.p_troca, self.p_ana])
        self.assertNotIn("encontrado", lista)
        self.assertRegex(h, r'data-busca-limpar\s+hidden')

    def test_status_nao_muda_e_busca_so_filtra(self):
        self.acao(self.adm, self.p_ana, "recusar", motivo_recusa="não")
        _, lista, ids = self.buscar("ana")
        self.assertEqual(ids, [self.p_troca, self.p_ana])
        self.assertIn("Recusado", lista)
        self.assertIn("Aguardando aprovação", lista)

    def test_caracteres_especiais_nao_quebram(self):
        for termo in ("'", "%", "_", "Ana%", "'; DROP TABLE ajustes_horario; --", '"<b>'):
            with self.subTest(termo=termo):
                h, lista, ids = self.buscar(termo)
                self.assertEqual(ids, [])
                self.assertIn("Nenhum pedido encontrado para", lista)
        self.assertNotIn("<b>", self.buscar('"<b>')[1])  # o texto da busca aparece escapado
        self.assertEqual(len(db.consultar("SELECT * FROM ajustes_horario")), 4)

    def test_visualizador_tambem_busca(self):
        vis = self.visualizador()
        self.assertEqual(self.buscar("joao", vis)[2], [self.p_joao])
