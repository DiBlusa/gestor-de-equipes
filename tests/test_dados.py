"""M6/M7/B10: transações, chaves estrangeiras, backup com retenção, comandos de terminal e regressão."""
import os
import sqlite3
import unittest

from base import Base, PASTA_TEMP, SENHA_PADRAO, db

import backup  # noqa: E402  (depois da base, que coloca a pasta do projeto no caminho)


class TestBanco(Base):
    def test_chaves_estrangeiras_ligadas(self):
        with db.conectar() as conn:
            self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_transacao_e_tudo_ou_nada(self):
        with self.assertRaises(RuntimeError):
            with db.transacao():
                db.inserir("INSERT INTO funcionarios (nome, inicio_contrato, fim_contrato) VALUES (?, ?, ?)",
                           ("Meio", "2026-01-01", "2026-12-31"))
                raise RuntimeError("falha no meio")
        self.assertIsNone(db.consultar_um("SELECT id FROM funcionarios WHERE nome = 'Meio'"))

    def test_horario_invalido_em_um_dia_nao_grava_nenhum(self):
        fid = self.criar_funcionario()
        c = self.cliente()
        self.entrar(c)
        c.post(f"/horarios/{fid}", data={"csrf": self.token(c, "/consulta"), "entrada_0": "08:00", "saida_0": "12:00",
                                         "entrada_1": "99:00", "saida_1": "12:00"})
        self.assertEqual(db.consultar("SELECT * FROM horarios"), [])


class TestExcluirFuncionario(Base):
    def test_admin_exclui_funcionario_com_ferias_e_horarios(self):
        fid = self.criar_funcionario("Carlos Teste")
        outro = self.criar_funcionario("Outra Pessoa")
        c = self.cliente()
        self.entrar(c)
        token = self.token(c, "/funcionarios")
        c.post(f"/horarios/{fid}", data={"csrf": token, "entrada_0": "08:00", "saida_0": "14:00",
                                         "almoco_inicio_0": "12:00", "almoco_fim_0": "13:00"})
        self.assertTrue(db.consultar("SELECT id FROM ferias WHERE funcionario_id = ?", (fid,)))
        self.assertTrue(db.consultar("SELECT id FROM horarios WHERE funcionario_id = ?", (fid,)))

        r = c.post(f"/funcionarios/{fid}/excluir", data={"csrf": token}, follow_redirects=True)
        self.assertIn("Carlos Teste excluído(a).", self.texto(r))
        for tabela, coluna in (("funcionarios", "id"), ("ferias", "funcionario_id"), ("horarios", "funcionario_id")):
            self.assertEqual(db.consultar(f"SELECT * FROM {tabela} WHERE {coluna} = ?", (fid,)), [], tabela)
        self.assertIsNotNone(db.consultar_um("SELECT id FROM funcionarios WHERE id = ?", (outro,)))  # o resto fica

        evento = db.consultar_um("SELECT * FROM auditoria WHERE acao = 'funcionario_excluido'")
        self.assertEqual((evento["alvo"], evento["detalhe"]), (f"funcionario:{fid}", "Carlos Teste"))
        self.assertIn("Excluiu funcionário", self.texto(c.get("/auditoria")))

    def test_excluir_inexistente_da_404(self):
        c = self.cliente()
        self.entrar(c)
        self.assertEqual(c.post("/funcionarios/999/excluir", data={"csrf": self.token(c, "/funcionarios")}).status_code, 404)


class TestBackup(Base):
    def test_backup_consistente_com_data_e_retencao_de_14(self):
        self.criar_funcionario("Backup Teste")
        pasta = os.path.join(PASTA_TEMP, "bk-teste")
        os.makedirs(pasta, exist_ok=True)
        for i in range(16):  # backups "antigos"
            open(os.path.join(pasta, f"dados_2020-01-{i + 1:02d}_00-00-00.db"), "w").close()
        caminho = backup.fazer_backup(pasta)
        self.assertRegex(os.path.basename(caminho), r"^dados_\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d\.db$")
        self.assertEqual(len([f for f in os.listdir(pasta) if f.startswith("dados_")]), 14)
        self.assertTrue(os.path.exists(caminho))
        con = sqlite3.connect(caminho)
        self.assertEqual(con.execute("SELECT nome FROM funcionarios").fetchone()[0], "Backup Teste")
        self.assertEqual(con.execute("PRAGMA journal_mode").fetchone()[0], "delete")
        con.close()
        if os.name == "posix" and not caminho.startswith("/mnt/"):  # no /mnt/c do Windows o chmod não vale
            self.assertEqual(os.stat(caminho).st_mode & 0o777, 0o600)


class TestComandos(Base):
    def test_criar_admin_e_redefinir_pelo_terminal(self):
        runner = self.app.test_cli_runner()
        r = runner.invoke(args=["criar-admin", "--email", "Chefe@Ex.com", "--nome", "Chefe"],
                          input="Chefe#Forte2026\nChefe#Forte2026\n")
        self.assertEqual(r.exit_code, 0, r.output)
        u = db.consultar_um("SELECT * FROM usuarios WHERE email = 'chefe@ex.com'")
        self.assertEqual((u["admin"], u["aprovado"], u["precisa_trocar_senha"]), (1, 1, 0))
        self.assertEqual(self.entrar(self.cliente(), "chefe@ex.com", "Chefe#Forte2026").status_code, 302)
        r = runner.invoke(args=["criar-admin", "--email", "chefe@ex.com", "--nome", "Chefe"], input="12345678\n12345678\n")
        self.assertNotEqual(r.exit_code, 0)  # senha comum recusada
        r = runner.invoke(args=["criar-admin", "--email", "chefe@ex.com", "--nome", "Chefe"],
                          input="Outra#Forte2026\nOutra#Forte2026\n")
        self.assertIn("atualizado", r.output)
        self.assertEqual(self.entrar(self.cliente("10.5.0.1"), "chefe@ex.com", "Outra#Forte2026").status_code, 302)

    def test_desbloquear_pelo_terminal(self):
        self.criar_usuario("bia@ex.com")
        c = self.cliente()
        for _ in range(5):
            self.entrar(c, "bia@ex.com", "errada-123")
        self.app.test_cli_runner().invoke(args=["desbloquear", "bia@ex.com"])
        self.assertEqual(self.entrar(c, "bia@ex.com", SENHA_PADRAO).status_code, 302)


class TestRegressao(Base):
    """O que já funcionava continua funcionando."""

    def test_fluxo_do_admin_e_pdfs(self):
        fid = self.criar_funcionario("Regressão")
        c = self.cliente()
        self.entrar(c)
        t = self.token(c, "/consulta")
        feid = db.consultar_um("SELECT id FROM ferias WHERE funcionario_id = ?", (fid,))["id"]
        self.assertEqual(c.post(f"/ferias/{feid}/editar", data={"csrf": t, "inicio": "2026-07-01", "fim": "2026-07-30",
                                                                "status": "Prevista"}).status_code, 302)
        c.post(f"/funcionarios/{fid}/editar", data={"csrf": t, "nome": "Regressão", "cargo": "PSS", "setor": "Atendimento",
                                                    "inicio_contrato": "2026-01-01", "fim_contrato": "2027-03-31"})
        self.assertEqual(db.consultar_um("SELECT inicio FROM ferias WHERE id = ?", (feid,))["inicio"], "2026-07-01")  # datas protegidas
        c.post(f"/ferias/funcionario/{fid}/quinze", data={"csrf": t, "dividir": "1"})
        self.assertIsNotNone(db.consultar_um("SELECT id FROM ferias WHERE funcionario_id = ? AND periodo = 2", (fid,)))
        c.post(f"/horarios/{fid}", data={"csrf": t, "entrada_0": "08:00", "saida_0": "17:00",
                                         "almoco_inicio_0": "12:00", "almoco_fim_0": "13:00"})
        self.assertIn("08:00", self.texto(c.get("/horarios")))
        for url in ("/consulta/pdf", "/funcionarios/pdf?filtro=todos", "/ferias/pdf", "/horarios/pdf"):
            r = c.get(url)
            self.assertEqual((r.status_code, r.mimetype), (200, "application/pdf"), url)
            self.assertGreater(len(r.data), 2000, url)

    def test_rodape_do_pdf_tem_gerado_por(self):
        import pdf
        rel = pdf.Relatorio("Teste", "Fulana")
        rel.set_compression(False)
        self.assertIn(b"Gerado por Fulana em", rel.bytes())

    def test_visualizador_nao_ve_botoes_de_edicao(self):
        self.criar_funcionario()
        self.criar_usuario("vis@ex.com")
        c = self.cliente()
        self.entrar(c, "vis@ex.com", SENHA_PADRAO)
        html = self.texto(c.get("/funcionarios")) + self.texto(c.get("/ferias")) + self.texto(c.get("/horarios"))
        for x in ("Adicionar", "Editar", "Desativar", "Alterar horário", "data-auto-enviar"):
            self.assertNotIn(x, html)


if __name__ == "__main__":
    unittest.main()
