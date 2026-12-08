"""Renovação de contrato (cria o contrato seguinte; o saldo de férias passa adiante) e aviso de 60 dias."""
import sqlite3
from datetime import timedelta

from base import Base, db

import regras


class TestRenovacao(Base):
    def setUp(self):
        super().setUp()
        self.adm = self.cliente("10.0.0.2")
        self.entrar(self.adm)

    def cadastrar(self, inicio, fim, nome="Ana Teste"):
        return self.cadastrar_funcionario(self.adm, nome, inicio, fim)

    def renovar(self, fid, fim):
        return self.adm.post(f"/funcionarios/{fid}/renovar",
                             data={"csrf": self.token(self.adm, f"/funcionarios/{fid}/renovar"), "fim_contrato": fim})

    def funcionario(self, fid):
        return db.consultar_um("SELECT * FROM funcionarios WHERE id = ?", (fid,))

    def ferias(self, fid):
        """Períodos do contrato atual, por número do período."""
        return {p["periodo"]: p for p in db.consultar(
            "SELECT fe.* FROM ferias fe WHERE fe.funcionario_id = ? AND " + regras.SO_CONTRATO_ATUAL, (fid,))}

    def contratos(self, fid):
        return [(c["numero"], str(c["inicio"]), str(c["fim"])) for c in db.consultar(
            "SELECT * FROM contratos WHERE funcionario_id = ? ORDER BY numero", (fid,))]

    def test_ferias_pendentes_passam_para_o_novo_contrato(self):
        fid = self.cadastrar("2025-01-01", "2026-12-31")
        self.assertEqual(self.ferias(fid)[1]["status"], "Pendente")
        self.assertIn('value="2028-12-31"', self.texto(self.adm.get(f"/funcionarios/{fid}/renovar")))  # mesma duração (2 anos)
        r = self.renovar(fid, "2027-12-31")
        self.assertEqual(r.status_code, 302)
        f = self.funcionario(fid)
        self.assertEqual((str(f["inicio_contrato"]), str(f["fim_contrato"])), ("2027-01-01", "2027-12-31"))
        self.assertEqual(str(f["inicio_aquisitivo"]), "2025-01-01")
        fe = self.ferias(fid)[1]
        self.assertEqual((str(fe["inicio"]), str(fe["fim"]), fe["status"]), ("2027-12-02", "2027-12-31", "Pendente"))  # últimos 30 dias
        self.assertEqual(self.contratos(fid), [(1, "2025-01-01", "2026-12-31"), (2, "2027-01-01", "2027-12-31")])
        h = db.consultar("SELECT * FROM renovacoes WHERE funcionario_id = ?", (fid,))
        self.assertEqual(len(h), 1)
        self.assertEqual((str(h[0]["fim_anterior"]), str(h[0]["fim_novo"]), bool(h[0]["ferias_transferidas"])),
                         ("2026-12-31", "2027-12-31", True))
        self.assertEqual(db.consultar_um("SELECT acao FROM auditoria ORDER BY id DESC")["acao"], "contrato_renovado")
        # O histórico aparece na tela de editar e a contagem na lista.
        self.assertIn("Renovações (1)", self.texto(self.adm.get(f"/funcionarios/{fid}/editar")))
        self.assertIn("1 renovação", self.texto(self.adm.get("/funcionarios")))

    def test_aguardando_continua_contando_do_contrato_anterior(self):
        hoje = regras.hoje()
        inicio = regras.somar_meses(hoje, -4)
        fid = self.cadastrar(inicio.isoformat(), (hoje + timedelta(days=10)).isoformat())
        self.assertEqual(self.ferias(fid)[1]["status"], "Aguardando")
        self.renovar(fid, regras.somar_meses(hoje, 12).isoformat())
        f = self.funcionario(fid)
        self.assertEqual(str(f["inicio_aquisitivo"]), inicio.isoformat())
        self.assertEqual(self.ferias(fid)[1]["status"], "Aguardando")
        # 6 meses contados do contrato anterior, não do novo.
        self.assertEqual(regras.inicio_das_ferias(f), inicio)

    def test_ferias_tiradas_comecam_ciclo_novo(self):
        fid = self.cadastrar("2025-01-01", "2026-12-31")
        db.executar("UPDATE ferias SET status = 'Tirada' WHERE funcionario_id = ?", (fid,))
        self.renovar(fid, "2027-12-31")
        f = self.funcionario(fid)
        self.assertIsNone(f["inicio_aquisitivo"])
        fe = self.ferias(fid)
        self.assertEqual(list(fe), [1])
        self.assertEqual((str(fe[1]["inicio"]), fe[1]["status"]), ("2027-12-02", "Aguardando"))
        self.assertFalse(db.consultar_um("SELECT ferias_transferidas FROM renovacoes")["ferias_transferidas"])

    def test_prevista_com_datas_manuais_volta_ao_automatico(self):
        fid = self.cadastrar("2025-01-01", "2026-12-31")
        db.executar("UPDATE ferias SET status = 'Prevista', inicio = '2026-07-01', fim = '2026-07-30', "
                    "datas_manuais = ? WHERE funcionario_id = ?", (True, fid))
        self.renovar(fid, "2027-12-31")
        fe = self.ferias(fid)[1]
        self.assertEqual((str(fe["inicio"]), fe["status"], bool(fe["datas_manuais"])),
                         ("2027-12-02", "Pendente", False))

    def test_quinze_dias_com_um_periodo_tirado(self):
        fid = self.cadastrar("2025-01-01", "2026-12-31")
        regras.recalcular_periodos(fid, True)
        db.executar("UPDATE ferias SET status = 'Tirada' WHERE funcionario_id = ? AND periodo = 1", (fid,))
        antes = self.ferias(fid)[1]
        self.renovar(fid, "2027-12-31")
        # O período tirado fica no contrato antigo, com as mesmas datas (conta no saldo).
        tirada = db.consultar("SELECT fe.* FROM ferias fe JOIN contratos c ON c.id = fe.contrato_id "
                              "WHERE fe.funcionario_id = ? AND c.numero = 1", (fid,))
        self.assertEqual([(str(t["inicio"]), t["status"]) for t in tirada], [(str(antes["inicio"]), "Tirada")])
        # O contrato novo continua dividido em 15 + 15.
        fe = self.ferias(fid)
        self.assertEqual([(str(fe[p]["inicio"]), str(fe[p]["fim"]), fe[p]["status"]) for p in (1, 2)],
                         [("2027-12-02", "2027-12-16", "Pendente"), ("2027-12-17", "2027-12-31", "Pendente")])

    def test_datas_invalidas_e_inativo(self):
        fid = self.cadastrar("2025-01-01", "2026-12-31")
        for fim in ("2026-12-15", "2027-01-01", "2032-06-01", "", "31/12/2027"):
            with self.subTest(fim=fim):
                self.assertEqual(self.renovar(fid, fim).status_code, 400)
        self.assertEqual(str(self.funcionario(fid)["fim_contrato"]), "2026-12-31")
        self.assertEqual(db.consultar("SELECT * FROM renovacoes"), [])
        self.adm.post(f"/funcionarios/{fid}/ativo", data={"csrf": self.token(self.adm, "/funcionarios")})
        r = self.adm.post(f"/funcionarios/{fid}/renovar",
                          data={"csrf": self.token(self.adm, "/funcionarios"), "fim_contrato": "2027-12-31"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(str(self.funcionario(fid)["fim_contrato"]), "2026-12-31")
        self.assertEqual(self.adm.get("/funcionarios/999/renovar").status_code, 404)

    def test_excluir_apaga_o_historico(self):
        fid = self.cadastrar("2025-01-01", "2026-12-31")
        self.renovar(fid, "2027-12-31")
        self.adm.post(f"/funcionarios/{fid}/excluir", data={"csrf": self.token(self.adm, "/funcionarios")})
        self.assertEqual(db.consultar("SELECT * FROM renovacoes"), [])
        self.assertEqual(db.consultar("SELECT * FROM contratos"), [])

    def test_aviso_de_contrato_vencendo_em_60_dias(self):
        hoje = regras.hoje()
        self.cadastrar("2025-01-01", (hoje + timedelta(days=45)).isoformat(), nome="Vence Logo")
        self.cadastrar("2025-01-01", (hoje + timedelta(days=75)).isoformat(), nome="Vence Depois")
        texto = self.texto(self.adm.get("/consulta"))
        self.assertIn("Contratos vencem em 60 dias", texto)
        self.assertIn("Vence Logo", texto.split("Contratos a vencer")[1])
        self.assertNotIn("Vence Depois", texto.split("Contratos a vencer")[1])
        self.assertEqual(self.adm.get("/consulta/pdf").status_code, 200)

    def test_banco_antigo_ganha_coluna_inicio_aquisitivo(self):
        conn = sqlite3.connect(db.SQLITE_PATH)
        conn.executescript("""
            PRAGMA foreign_keys = OFF;
            DROP TABLE renovacoes; DROP TABLE ferias; DROP TABLE horarios; DROP TABLE funcionarios;
            CREATE TABLE funcionarios (id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, cargo TEXT, setor TEXT,
                inicio_contrato DATE NOT NULL, fim_contrato DATE NOT NULL, ativo BOOLEAN NOT NULL DEFAULT TRUE,
                criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
            INSERT INTO funcionarios (nome, inicio_contrato, fim_contrato) VALUES ('Velho', '2025-01-01', '2026-12-31');
        """)
        conn.close()
        db.criar_tabelas()
        f = db.consultar_um("SELECT * FROM funcionarios")
        self.assertIn("inicio_aquisitivo", f)
        self.assertIsNone(f["inicio_aquisitivo"])
        self.assertEqual(self.adm.get("/funcionarios").status_code, 200)
