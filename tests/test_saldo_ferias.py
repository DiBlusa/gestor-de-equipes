"""Saldo de férias acumulado entre renovações (regras_ferias.py), migração dos contratos e telas."""
import sqlite3
import unittest
from datetime import date, timedelta

from base import Base, db

import regras
import regras_ferias as rf

C1 = {"id": 1, "numero": 1, "inicio": "2026-01-01", "fim": "2026-12-31"}
C2 = {"id": 2, "numero": 2, "inicio": "2027-01-01", "fim": "2027-12-31"}
C3 = {"id": 3, "numero": 3, "inicio": "2028-01-01", "fim": "2028-12-31"}
TIROU_15_NO_C1 = {"contrato_id": 1, "inicio": "2026-12-17", "fim": "2026-12-31", "status": "Tirada"}


class TestRegraDoSaldo(unittest.TestCase):
    """Funções puras: a data de "hoje" é passada como parâmetro."""

    def test_antes_de_6_meses_nao_ganha_nada(self):
        s = rf.saldo([C1], [], date(2026, 6, 30))
        self.assertEqual(s["restantes"], 0)
        self.assertEqual(s["proxima"], date(2026, 7, 1))

    def test_aos_6_meses_ganha_15(self):
        s = rf.saldo([C1], [], date(2026, 7, 1))
        self.assertEqual(s["restantes"], 15)
        self.assertEqual(s["proxima"], date(2027, 1, 1))

    def test_sobra_do_contrato_1_passa_para_o_2(self):
        s = rf.saldo([C1, C2], [TIROU_15_NO_C1], date(2027, 1, 1))
        self.assertEqual(s["restantes"], 15)
        c1, c2 = s["contratos"]
        self.assertEqual((c1["nome"], c1["ganhos"], c1["tirados"], c1["saldo_final"]), ("Contrato 1", 30, 15, 15))
        self.assertEqual((c2["nome"], c2["ganhos"], c2["saldo_final"]), ("Renovação 1", 0, 15))
        self.assertEqual(s["proxima"], date(2027, 7, 1))

    def test_contrato_2_com_6_meses_sem_tirar(self):
        self.assertEqual(rf.saldo([C1, C2], [TIROU_15_NO_C1], date(2027, 7, 1))["restantes"], 30)

    def test_contrato_2_terminou_sem_tirar(self):
        s = rf.saldo([C1, C2, C3], [TIROU_15_NO_C1], date(2028, 1, 1))
        self.assertEqual(s["restantes"], 45)
        self.assertEqual([c["saldo_final"] for c in s["contratos"]], [15, 45, 45])

    def test_contrato_de_6_meses(self):
        c = {"id": 1, "numero": 1, "inicio": "2026-08-01", "fim": "2027-01-31"}
        self.assertEqual(rf.saldo([c], [], date(2027, 1, 31))["restantes"], 0)
        s = rf.saldo([c], [], date(2027, 2, 1))
        self.assertEqual(s["restantes"], 15)
        self.assertIsNone(s["proxima"])  # o contrato acabou: não há outro marco

    def test_prevista_conta_como_agendado(self):
        prevista = {"contrato_id": 1, "inicio": "2026-08-01", "fim": "2026-08-10", "status": "Prevista"}
        s = rf.saldo([C1], [prevista], date(2026, 7, 1))
        self.assertEqual((s["restantes"], s["agendado"], s["disponivel"]), (15, 10, 5))

    def test_pendente_nao_conta_e_dias_incluem_o_ultimo(self):
        pendente = {"contrato_id": 1, "inicio": "2026-12-02", "fim": "2026-12-31", "status": "Pendente"}
        self.assertEqual(rf.saldo([C1], [pendente], date(2026, 7, 1))["agendado"], 0)
        self.assertEqual(rf.dias_ferias("2026-12-02", "2026-12-31"), 30)
        self.assertEqual(regras.periodos_padrao(date(2026, 12, 31), False), [(1, date(2026, 12, 2), date(2026, 12, 31))])


class TestMigracaoDosContratos(Base):
    def test_banco_antigo_vira_historico_de_contratos_sem_perder_dados(self):
        conn = sqlite3.connect(db.SQLITE_PATH)
        conn.executescript("""
            PRAGMA foreign_keys = OFF;
            DROP TABLE renovacoes; DROP TABLE ferias; DROP TABLE contratos; DROP TABLE horarios; DROP TABLE funcionarios;
            CREATE TABLE funcionarios (id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, cargo TEXT, setor TEXT,
                inicio_contrato DATE NOT NULL, fim_contrato DATE NOT NULL, inicio_aquisitivo DATE,
                ativo BOOLEAN NOT NULL DEFAULT TRUE, criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE ferias (id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL REFERENCES funcionarios(id) ON DELETE CASCADE,
                periodo INTEGER NOT NULL DEFAULT 1, inicio DATE NOT NULL, fim DATE NOT NULL,
                status TEXT NOT NULL DEFAULT 'Aguardando', datas_manuais BOOLEAN NOT NULL DEFAULT FALSE,
                UNIQUE (funcionario_id, periodo));
            CREATE TABLE renovacoes (id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL REFERENCES funcionarios(id) ON DELETE CASCADE,
                inicio_anterior DATE NOT NULL, fim_anterior DATE NOT NULL, inicio_novo DATE NOT NULL,
                fim_novo DATE NOT NULL, ferias_transferidas BOOLEAN NOT NULL, autor TEXT, criado_em TEXT NOT NULL);
            -- Velha: contrato 1 renovado com tudo tirado (registro apagado); contrato 2 renovado com
            -- o 1º período tirado (ficou) e o 2º pendente (foi para o contrato 3, o atual).
            INSERT INTO funcionarios (id, nome, inicio_contrato, fim_contrato, inicio_aquisitivo)
                VALUES (1, 'Velha', '2025-01-01', '2026-12-31', '2024-01-01');
            INSERT INTO renovacoes (funcionario_id, inicio_anterior, fim_anterior, inicio_novo, fim_novo,
                ferias_transferidas, criado_em) VALUES
                (1, '2023-01-01', '2023-12-31', '2024-01-01', '2024-12-31', 0, '2023-12-20 10:00:00'),
                (1, '2024-01-01', '2024-12-31', '2025-01-01', '2026-12-31', 1, '2024-12-20 10:00:00');
            INSERT INTO ferias (funcionario_id, periodo, inicio, fim, status, datas_manuais) VALUES
                (1, 1, '2024-12-01', '2024-12-16', 'Tirada', 1),
                (1, 2, '2026-12-17', '2026-12-31', 'Pendente', 0);
            -- Simples: sem renovação, com o período padrão antigo (1 mês antes do fim).
            INSERT INTO funcionarios (id, nome, inicio_contrato, fim_contrato) VALUES (2, 'Simples', '2026-01-01', '2026-12-31');
            INSERT INTO ferias (funcionario_id, periodo, inicio, fim, status) VALUES (2, 1, '2026-11-30', '2026-12-31', 'Pendente');
        """)
        conn.close()
        db.criar_tabelas()
        db.criar_tabelas()  # rodar de novo não duplica nada

        contratos = db.consultar("SELECT * FROM contratos WHERE funcionario_id = 1 ORDER BY numero")
        self.assertEqual([(c["numero"], str(c["inicio"]), str(c["fim"])) for c in contratos],
                         [(1, "2023-01-01", "2023-12-31"), (2, "2024-01-01", "2024-12-31"), (3, "2025-01-01", "2026-12-31")])
        por_contrato = {c["numero"]: [(str(fe["inicio"]), str(fe["fim"]), fe["status"]) for fe in db.consultar(
            "SELECT * FROM ferias WHERE contrato_id = ? ORDER BY periodo", (c["id"],))] for c in contratos}
        self.assertEqual(por_contrato, {
            1: [("2023-12-02", "2023-12-31", "Tirada")],   # dias perdidos: considera os 30 ganhos como tirados
            2: [("2024-12-01", "2024-12-16", "Tirada")],
            3: [("2026-12-17", "2026-12-31", "Pendente")],
        })
        ferias = db.consultar("SELECT * FROM ferias WHERE funcionario_id = 1")
        s = rf.saldo(contratos, ferias, date(2027, 1, 1))
        self.assertEqual([(c["ganhos"], c["tirados"], c["saldo_final"]) for c in s["contratos"]],
                         [(30, 30, 0), (30, 16, 14), (60, 0, 74)])

        simples = db.consultar_um("SELECT * FROM ferias WHERE funcionario_id = 2")
        self.assertEqual((str(simples["inicio"]), simples["contrato_id"] is not None), ("2026-12-02", True))
        self.assertEqual(db.consultar_um("SELECT COUNT(*) AS n FROM contratos")["n"], 4)
        # UNIQUE novo: o mesmo funcionário pode ter um 1º período em cada contrato.
        db.inserir("INSERT INTO ferias (funcionario_id, contrato_id, periodo, inicio, fim, status) VALUES (?, ?, ?, ?, ?, ?)",
                   (1, contratos[1]["id"], 2, "2024-12-17", "2024-12-31", "Tirada"))
        with self.assertRaises(sqlite3.IntegrityError):
            db.inserir("INSERT INTO ferias (funcionario_id, contrato_id, periodo, inicio, fim) VALUES (?, ?, ?, ?, ?)",
                       (1, contratos[1]["id"], 2, "2024-12-17", "2024-12-31"))


class TestTelasDoSaldo(Base):
    def setUp(self):
        super().setUp()
        self.adm = self.cliente("10.0.0.2")
        self.entrar(self.adm)
        hoje = regras.hoje()
        # 7 meses de contrato: já ganhou 15 dias; o período padrão tem 30.
        self.fid = self.cadastrar(regras.somar_meses(hoje, -7), hoje + timedelta(days=100))

    def cadastrar(self, inicio, fim, nome="Rita Saldo"):
        return self.cadastrar_funcionario(self.adm, nome, inicio, fim)

    def periodo_atual(self):
        return db.consultar_um("SELECT fe.* FROM ferias fe WHERE fe.funcionario_id = ? AND " + regras.SO_CONTRATO_ATUAL,
                               (self.fid,))

    def test_lista_mostra_dias_restantes_e_tela_do_funcionario(self):
        texto = self.texto(self.adm.get("/ferias"))
        self.assertIn("Dias restantes", texto)
        self.assertIn(f'href="/funcionarios/{self.fid}#ferias"', texto)  # nome e dias restantes levam ao perfil
        texto = self.texto(self.adm.get(f"/funcionarios/{self.fid}"))
        for trecho in ("disponíveis", "agendado", "Como o saldo foi calculado", "Contrato 1", "Editar"):
            self.assertIn(trecho, texto)
        self.assertEqual(self.adm.get("/funcionarios/999").status_code, 404)

    def test_quem_nao_e_admin_ve_e_exporta_mas_nao_edita(self):
        self.criar_usuario()
        c = self.cliente("10.0.0.3")
        self.entrar(c, usuario="bia", senha="Usuario#Forte2026")
        r = c.get(f"/funcionarios/{self.fid}")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("/editar", self.texto(r))
        for url in (f"/funcionarios/{self.fid}/pdf", "/ferias/pdf"):
            r = c.get(url)
            self.assertEqual((r.status_code, r.mimetype), (200, "application/pdf"))
        feid = self.periodo_atual()["id"]
        r = c.post(f"/ferias/{feid}/status", data={"csrf": self.token(c, "/ferias"), "status": "Tirada"})
        self.assertEqual(r.status_code, 403)

    def test_agendar_mais_que_o_disponivel_avisa_sem_bloquear(self):
        fe = self.periodo_atual()  # 30 dias, saldo 15
        r = self.adm.post(f"/ferias/{fe['id']}/status", data={"csrf": self.token(self.adm, "/ferias"),
                                                              "status": "Prevista"}, follow_redirects=True)
        self.assertIn("passa do saldo (15 dias) em 15 dias", self.texto(r))
        self.assertEqual(self.periodo_atual()["status"], "Prevista")  # salvou mesmo assim
        # Com 10 dias cabe no saldo: sem aviso.
        ini = regras.hoje() + timedelta(days=5)
        r = self.adm.post(f"/ferias/{fe['id']}/editar", data={
            "csrf": self.token(self.adm, f"/ferias/{fe['id']}/editar"), "inicio": ini.isoformat(),
            "fim": (ini + timedelta(days=9)).isoformat(), "status": "Prevista"}, follow_redirects=True)
        self.assertNotIn("passa do saldo", self.texto(r))
        self.assertIn("disponível para agendar <strong", self.texto(self.adm.get(f"/ferias/{fe['id']}/editar")))

    def test_editar_o_cadastro_muda_o_contrato_atual(self):
        r = self.adm.post(f"/funcionarios/{self.fid}/editar", data={
            "csrf": self.token(self.adm, f"/funcionarios/{self.fid}/editar"), "nome": "Rita Saldo", "cargo": "PSS",
            "setor": "Atendimento", "inicio_contrato": "2026-01-01", "fim_contrato": "2026-12-31"})
        self.assertEqual(r.status_code, 302)
        c = db.consultar("SELECT * FROM contratos WHERE funcionario_id = ?", (self.fid,))
        self.assertEqual([(x["numero"], str(x["inicio"]), str(x["fim"])) for x in c], [(1, "2026-01-01", "2026-12-31")])

    def test_renovar_acumula_o_saldo(self):
        f = db.consultar_um("SELECT * FROM funcionarios WHERE id = ?", (self.fid,))
        novo_fim = regras.somar_meses(regras.para_data(f["fim_contrato"]), 12)
        self.adm.post(f"/funcionarios/{self.fid}/renovar", data={
            "csrf": self.token(self.adm, f"/funcionarios/{self.fid}/renovar"), "fim_contrato": novo_fim.isoformat()})
        texto = self.texto(self.adm.get(f"/funcionarios/{self.fid}"))
        self.assertIn("Renovação 1", texto)
        self.assertIn("Ver contratos anteriores (1)", texto)
        self.assertEqual(db.consultar_um("SELECT COUNT(*) AS n FROM contratos WHERE funcionario_id = ?", (self.fid,))["n"], 2)
