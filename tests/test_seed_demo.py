"""O seed de demonstração (seed_demo.py) gera dados válidos e não apaga nada."""
from base import Base, db

import regras
import regras_horario as rh
import seed_demo


class TestSeedDemo(Base):
    def test_gera_dados_validos(self):
        seed_demo.main()
        self.assertEqual(db.consultar_um("SELECT COUNT(*) AS n FROM funcionarios")["n"], 25)
        self.assertEqual([u["login"] for u in db.consultar("SELECT login FROM usuarios ORDER BY id")],
                         ["admin.demo", "visualizador.demo"])
        # Todo horário passa nas regras da tela de horário; estagiário com 20h e os demais com 40h.
        for f in db.consultar("SELECT * FROM funcionarios"):
            vinc = rh.vinculo(f["cargo"])
            hs = db.consultar("SELECT * FROM horarios WHERE funcionario_id = ?", (f["id"],))
            for h in hs:
                self.assertEqual(rh.validar_dia(vinc, h["entrada"], h["saida"], h["almoco_inicio"], h["almoco_fim"]), [],
                                 (f["nome"], h["dia_semana"]))
            self.assertEqual(rh.carga_semanal(vinc, hs), 1200 if vinc == "Estágio" else 2400, f["nome"])
        status = sorted(p["status"] for p in db.consultar("SELECT status FROM ajustes_horario"))
        self.assertEqual(status, ["APROVADO", "PENDENTE", "PENDENTE", "RECUSADO"])
        self.assertEqual({fe["status"] for fe in db.consultar("SELECT status FROM ferias")},
                         set(regras.STATUS_FERIAS))
        # Entrar com a conta de demonstração funciona.
        c = self.cliente("10.0.0.7")
        r = self.entrar(c, usuario="admin.demo", senha=seed_demo.CONTAS[0][3])
        self.assertEqual(r.status_code, 302)

    def test_nao_mexe_em_banco_com_dados(self):
        self.criar_funcionario("Alguém Já Cadastrado")
        with self.assertRaises(SystemExit):
            seed_demo.main()
        self.assertEqual(db.consultar_um("SELECT COUNT(*) AS n FROM funcionarios")["n"], 1)
