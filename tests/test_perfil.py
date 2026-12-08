"""Perfil único do funcionário (/funcionarios/<id>): conteúdo, permissões, edição por seção e links."""
import re
import sqlite3
from datetime import timedelta

from base import Base, db

import regras


class TestPerfil(Base):
    def setUp(self):
        super().setUp()
        self.adm = self.cliente("10.0.0.2")
        self.entrar(self.adm)
        self.hoje = regras.hoje()
        # PSS com 7 meses de contrato (ganhou 15 dias), vencendo em 45 dias.
        self.inicio, self.fim = regras.somar_meses(self.hoje, -7), self.hoje + timedelta(days=45)
        self.fid = self.cadastrar_funcionario(self.adm, "Paula Perfil", self.inicio, self.fim)
        # Segunda a quinta, 08:00-17:00 com 1h de almoço (8h por dia); sexta de folga.
        self.salvar_horario({i: ("08:00", "17:00", "12:00", "13:00") for i in range(4)})

    def salvar_horario(self, dias, voltar=None, cliente=None):
        c = cliente or self.adm
        dados = {"csrf": self.token(c, "/consulta")}
        for i in range(5):
            for campo, valor in zip(("entrada", "saida", "almoco_inicio", "almoco_fim"), dias.get(i, ("",) * 4)):
                dados[f"{campo}_{i}"] = valor
        if voltar is not None:
            dados["voltar"] = voltar
        return c.post(f"/horarios/{self.fid}", data=dados)

    def perfil(self, cliente=None):
        return self.texto((cliente or self.adm).get(f"/funcionarios/{self.fid}"))

    def test_mostra_contrato_horario_e_saldo(self):
        html = self.perfil()
        texto = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
        self.assertIn("Paula Perfil", texto)
        self.assertIn("PSS · Atendimento · Ativo", texto)
        # Cartões: férias (15 ganhos, nada agendado), carga e contrato (vencendo -> amarelo).
        # O contrato acaba antes dos 12 meses: não há outra aquisição nele.
        self.assertIn("Férias 15 dias disponíveis 0 agendados · sem nova aquisição neste contrato", texto)
        self.assertIn("Carga semanal 32h seg a qui", texto)
        self.assertIn(f"Contrato 45 dias até {regras.formatar_data(self.fim)}", texto)
        self.assertIn("Contrato 1", texto)
        self.assertIn('class="destaque alerta-amarelo"', html)
        # Semana: 4 dias de 8h, sexta de folga, carga semanal.
        self.assertIn("Seg 08:00–17:00 almoço 12:00–13:00 8h 00min", texto)
        self.assertIn("Sex Folga", texto)
        self.assertIn("Carga horária semanal 32h 00min", texto)
        # A fazer: férias Pendentes sem data e contrato vencendo.
        self.assertIn("1º período: 30 dias Pendentes, sem data marcada", texto)
        self.assertIn(f"Contrato vence em {regras.formatar_data(self.fim)} (45 dias)", texto)
        # Férias: resumo e os expansores.
        for trecho in ("Próximas e últimas férias", "Ver todas as férias (1)", "Como o saldo foi calculado"):
            self.assertIn(trecho, texto)
        self.assertNotIn("Ver contratos anteriores", texto)  # só há um contrato

    def test_a_fazer_prevista_vencida_e_almoco_faltando(self):
        db.executar("UPDATE ferias SET status = 'Prevista', inicio = ?, fim = ?, datas_manuais = ? WHERE funcionario_id = ?",
                    ((self.hoje - timedelta(days=20)).isoformat(), (self.hoje - timedelta(days=6)).isoformat(),
                     True, self.fid))
        db.executar("UPDATE horarios SET almoco_inicio = NULL, almoco_fim = NULL WHERE funcionario_id = ? AND dia_semana = 0",
                    (self.fid,))
        texto = self.perfil()
        self.assertIn(f"1º período Prevista terminou em {regras.formatar_data(self.hoje - timedelta(days=6))}", texto)
        self.assertIn("marcar como Tirada", texto)
        self.assertIn("Segunda: almoço não informado", texto)

    def test_nada_pendente(self):
        db.executar("UPDATE funcionarios SET fim_contrato = ? WHERE id = ?",
                    ((self.hoje + timedelta(days=200)).isoformat(), self.fid))
        db.executar("UPDATE ferias SET status = 'Tirada' WHERE funcionario_id = ?", (self.fid,))
        self.assertIn("Nada pendente", self.perfil())

    def test_visualizador_ve_sem_editar_e_recebe_403_ao_salvar(self):
        c = self.visualizador()
        html = self.perfil(c)
        self.assertIn("Paula Perfil", html)
        self.assertNotIn("Editar", html)
        self.assertNotIn("data-bloco-editar", html)
        self.assertEqual(c.get(f"/funcionarios/{self.fid}/pdf").mimetype, "application/pdf")
        self.assertEqual(self.salvar_horario({0: ("09:00", "18:00", "12:00", "13:00")}, voltar="perfil", cliente=c)
                         .status_code, 403)
        r = c.post(f"/funcionarios/{self.fid}/editar", data={"csrf": self.token(c, "/consulta"), "nome": "X",
                                                              "voltar": "perfil"})
        self.assertEqual(r.status_code, 403)

    def test_admin_edita_horario_pelo_perfil_e_volta_para_a_secao(self):
        html = self.perfil()
        self.assertIn('data-bloco-editar="horario"', html)  # o formulário fica no próprio perfil
        r = self.salvar_horario({i: ("09:00", "18:00", "12:30", "13:30") for i in range(5)}, voltar="perfil")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.location.endswith(f"/funcionarios/{self.fid}#horario"), r.location)
        texto = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", self.perfil()))
        self.assertIn("Sex 09:00–18:00 almoço 12:30–13:30 8h 00min", texto)
        self.assertIn("Carga semanal 40h seg a sex", texto)

    def test_voltar_so_aceita_perfil(self):
        r = self.salvar_horario({0: ("08:00", "17:00", "12:00", "13:00")}, voltar="https://exemplo.com")
        self.assertTrue(r.location.endswith("/horarios"), r.location)
        # Erro de validação: volta ao formulário de sempre, que guarda o voltar=perfil.
        r = self.salvar_horario({0: ("08:00", "17:00", "", "")}, voltar="perfil")
        self.assertEqual(r.status_code, 400)
        self.assertIn('name="voltar" value="perfil"', self.texto(r))

    def test_editar_dados_e_ferias_voltam_para_o_perfil(self):
        r = self.adm.post(f"/funcionarios/{self.fid}/editar", data={
            "csrf": self.token(self.adm, "/consulta"), "nome": "Paula Perfil Souza", "cargo": "PSS", "setor": "Atendimento",
            "inicio_contrato": self.inicio.isoformat(), "fim_contrato": self.fim.isoformat(), "voltar": "perfil"})
        self.assertTrue(r.location.endswith(f"/funcionarios/{self.fid}#contrato"), r.location)
        feid = db.consultar_um("SELECT id FROM ferias WHERE funcionario_id = ?", (self.fid,))["id"]
        r = self.adm.post(f"/ferias/{feid}/status", data={"csrf": self.token(self.adm, "/consulta"), "status": "Tirada",
                                                           "voltar": "perfil"})
        self.assertTrue(r.location.endswith(f"/funcionarios/{self.fid}#ferias"), r.location)

    def test_url_antiga_de_saldo_redireciona_para_o_perfil(self):
        r = self.adm.get(f"/ferias/funcionario/{self.fid}")
        self.assertEqual(r.status_code, 301)
        self.assertTrue(r.location.endswith(f"/funcionarios/{self.fid}#ferias"), r.location)
        r = self.adm.get(f"/ferias/funcionario/{self.fid}/pdf")
        self.assertEqual(r.status_code, 301)
        self.assertTrue(r.location.endswith(f"/funcionarios/{self.fid}/pdf"), r.location)

    def test_nome_e_foto_sao_links_nas_telas_principais(self):
        link_com_avatar = re.compile(rf'<a class="pessoa link-pessoa" href="/funcionarios/{self.fid}(#\w+)?"><span class="avatar')
        for url in ("/funcionarios", "/ferias", "/horarios"):
            with self.subTest(url=url):
                self.assertRegex(self.texto(self.adm.get(url)), link_com_avatar)
        for url in ("/consulta", "/horarios/escala/0"):
            with self.subTest(url=url):
                self.assertRegex(self.texto(self.adm.get(url)),
                                 rf'<a class="link-pessoa" href="/funcionarios/{self.fid}(#\w+)?">Paula Perfil</a>')

    def test_marca_estimado_na_migracao(self):
        cid = db.consultar_um("SELECT id FROM contratos WHERE funcionario_id = ?", (self.fid,))["id"]
        db.inserir("INSERT INTO ferias (funcionario_id, contrato_id, periodo, inicio, fim, status, datas_manuais, estimado) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (self.fid, cid, 2, "2020-01-01", "2020-01-15", "Tirada", True, True))
        self.assertIn("Estimado na migração", self.perfil())
        self.assertEqual(self.adm.get(f"/funcionarios/{self.fid}/pdf").status_code, 200)


class TestMarcarEstimados(Base):
    def test_banco_ja_migrado_ganha_a_marca_nos_periodos_criados_pela_migracao(self):
        conn = sqlite3.connect(db.SQLITE_PATH)
        conn.executescript("""
            ALTER TABLE ferias DROP COLUMN estimado;
            INSERT INTO funcionarios (id, nome, inicio_contrato, fim_contrato) VALUES (1, 'Velha', '2024-01-01', '2024-12-31');
            INSERT INTO contratos (id, funcionario_id, numero, inicio, fim) VALUES
                (1, 1, 1, '2023-01-01', '2023-12-31'), (2, 1, 2, '2024-01-01', '2024-12-31');
            INSERT INTO renovacoes (funcionario_id, inicio_anterior, fim_anterior, inicio_novo, fim_novo,
                ferias_transferidas, criado_em) VALUES (1, '2023-01-01', '2023-12-31', '2024-01-01', '2024-12-31', 0, 'x');
            INSERT INTO ferias (funcionario_id, contrato_id, periodo, inicio, fim, status, datas_manuais) VALUES
                (1, 1, 1, '2023-12-02', '2023-12-31', 'Tirada', 1),
                (1, 2, 1, '2024-12-02', '2024-12-31', 'Tirada', 1);
        """)
        conn.close()
        db.criar_tabelas()
        marcas = [(f["contrato_id"], bool(f["estimado"])) for f in db.consultar("SELECT * FROM ferias ORDER BY contrato_id")]
        # Só o do contrato 1 (renovado com "já tiradas"); o do contrato atual é de verdade.
        self.assertEqual(marcas, [(1, True), (2, False)])
