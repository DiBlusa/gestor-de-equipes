"""Ajuste de horário (back-end): regras, simulação, troca com colega, decisão e permissões.

As verificações de tela (formulário, passos, modal) ficam em test_ajustes_tela.py, junto com o front-end.
"""
import unittest
from datetime import date

from base import Base, db

import regras_ajuste as ra

SEG, TER, QUA, QUI, SEX = "2027-03-01", "2027-03-02", "2027-03-03", "2027-03-04", "2027-03-05"


def dia(fid, data, *turnos):
    """Um dia do pedido "Trocar horário": turnos (inicio, fim[, almoco_inicio, almoco_fim]); nenhum = folga."""
    return {"funcionario_id": fid, "data": data,
            "turnos": [dict(zip(("inicio", "fim", "almoco_inicio", "almoco_fim"), t)) for t in turnos]}


class TestRegrasPuras(unittest.TestCase):
    SEG = date(2027, 3, 1)

    def test_textos_choque_e_horas(self):
        self.assertEqual(ra.texto_saldo(1080, 1200), "Semana: 18h / 20h — faltam 2h")
        self.assertEqual(ra.texto_saldo(1200, 1200), "Semana fechada ✓ (20h)")
        self.assertEqual(ra.validar_turnos_do_dia(self.SEG, [ra.turno("09:00", "13:00"), ra.turno("12:00", "15:00")]),
                         ["Choque em Seg 01/03: 12:00–15:00 já está ocupado (09:00–13:00)."])
        self.assertEqual(ra.validar_turnos_do_dia(self.SEG, [ra.turno("09:00", "13:00"), ra.turno("13:00", "17:00")]), [])
        self.assertIn("precisa ser depois da entrada", ra.validar_turnos_do_dia(self.SEG, [ra.turno("14:00", "10:00")])[0])
        t = ra.turno("08:00", "17:00", "12:00", "13:00")
        self.assertEqual((ra.minutos_turno("PSS", t), ra.minutos_turno("Estágio", t)), (480, 540))

    def test_dia_de_estagiario_tem_4h_ou_8h(self):
        for minutos in (0, 240, 480):
            self.assertEqual(ra.validar_dia_estagiario("Estágio", self.SEG, minutos), [], minutos)
        for minutos, txt in ((180, "3h"), (300, "5h"), (360, "6h"), (270, "4h30")):
            self.assertEqual(ra.validar_dia_estagiario("Estágio", self.SEG, minutos),
                             [f"Seg 01/03: Estagiário: o dia precisa ter 4h ou 8h (está com {txt})."])
        for vinculo in ("PSS", "Cargo"):
            self.assertEqual(ra.validar_dia_estagiario(vinculo, self.SEG, 300), [])

    def test_nomes_dos_tipos_antigos(self):
        self.assertEqual([ra.nome_tipo(t) for t in ("TROCAR_HORARIO", "TROCA_COLEGA", "REMANEJAR", "ESPECIAL", "TROCA")],
                         ["Trocar horário", "Trocar com colega", "Trocar horário", "Trocar horário", "Trocar com colega"])


class BaseAjustes(Base):
    def setUp(self):
        super().setUp()
        self.adm = self.cliente("10.0.0.2")
        self.entrar(self.adm)
        # Dois estagiários de 20h: Ana de manhã (9h-13h) e Beto à tarde (13h-17h), de segunda a sexta.
        self.ana = self.cadastrar("Ana Manhã", ("09:00", "13:00"))
        self.beto = self.cadastrar("Beto Tarde", ("13:00", "17:00"))

    def cadastrar(self, nome, horario, cargo="Estagiário", almoco=("", ""), dias=range(5)):
        fid = self.cadastrar_funcionario(self.adm, nome, "2026-01-01", "2027-12-31", cargo=cargo)
        dados = {"csrf": self.token(self.adm, "/consulta")}
        for i in dias:
            dados.update({f"entrada_{i}": horario[0], f"saida_{i}": horario[1], f"almoco_inicio_{i}": almoco[0],
                          f"almoco_fim_{i}": almoco[1]})
        r = self.adm.post(f"/horarios/{fid}", data=dados)
        assert r.status_code == 302, self.texto(r)
        return fid

    def post_json(self, c, url, corpo):
        return c.post(url, json=corpo, headers={"X-CSRFToken": self.token(c, "/consulta")})

    def simular(self, dias, c=None):
        return self.post_json(c or self.adm, "/ajustes/simular", {"tipo": "TROCAR_HORARIO", "semana": SEG, "dias": dias}).get_json()

    def trocar_horario(self, c, dias, motivo="prova"):
        return self.post_json(c, "/ajustes", {"tipo": "TROCAR_HORARIO", "motivo": motivo, "semana": SEG, "dias": dias})

    def mover_ana(self):
        """Ana folga na quarta e faz 8h na quinta: a semana continua com 20h."""
        return [dia(self.ana, QUA), dia(self.ana, QUI, ("09:00", "17:00"))]

    def opcoes(self, de, para=None, fid=None):
        corpo = {"funcionario_id": fid or self.ana, "de": de, "para": para}
        return self.post_json(self.adm, "/ajustes/troca/opcoes", corpo).get_json()["colegas"]

    def trocar_com_colega(self, c, de, colega, para=None, compensa=None, motivo="prova", fid=None):
        return self.post_json(c, "/ajustes", {"tipo": "TROCA_COLEGA", "motivo": motivo, "troca": {
            "funcionario_id": fid or self.ana, "de": de, "para": para, "colega_id": colega, "compensa": compensa}})

    def acao(self, c, aid, qual, **dados):
        return c.post(f"/ajustes/{aid}/{qual}", data={"csrf": self.token(c, "/consulta"), **dados})

    def pedido(self, aid):
        return db.consultar_um("SELECT * FROM ajustes_horario WHERE id = ?", (aid,))

    def semana(self, fid, data):
        return self.adm.get(f"/horarios/{fid}/semana?data={data}").get_json()


class TestTrocarHorario(BaseAjustes):
    def test_que_fecha_e_aceito(self):
        j = self.simular(self.mover_ana())
        self.assertTrue(j["ok"], j["erros"])
        semana = j["funcionarios"][0]["semanas"][0]
        self.assertEqual((semana["total"], semana["carga"], semana["texto"]), (1200, 1200, "Semana fechada ✓ (20h)"))
        r = self.trocar_horario(self.adm, self.mover_ana())
        self.assertEqual(r.status_code, 200, r.get_json())
        p = self.pedido(r.get_json()["id"])
        self.assertEqual((p["status"], p["tipo"]), ("PENDENTE", "TROCAR_HORARIO"))
        self.assertEqual(p["resumo"], "Ana Manhã muda o horário desta semana. Qua 03/03: 09:00–13:00 → folga; "
                                      "Qui 04/03: 09:00–13:00 → 09:00–17:00.")

    def test_que_nao_fecha_e_rejeitado(self):
        r = self.trocar_horario(self.adm, [dia(self.ana, QUA)])
        self.assertEqual(r.status_code, 400)
        self.assertIn("Ana Manhã — Semana de 01/03 a 05/03: faltam 4h para fechar a carga de 20h.", r.get_json()["erros"])
        self.assertEqual(db.consultar("SELECT * FROM ajustes_horario"), [])

    def test_estagiario_4h_ou_8h_por_dia(self):
        # 8h + folga fecha; 6h + 2h fecha o saldo, mas os dias não são de 4h/8h.
        self.assertTrue(self.simular(self.mover_ana())["ok"])
        j = self.simular([dia(self.ana, QUA, ("09:00", "11:00")), dia(self.ana, QUI, ("09:00", "15:00"))])
        self.assertFalse(j["ok"])
        self.assertIn("Ana Manhã — Qua 03/03: Estagiário: o dia precisa ter 4h ou 8h (está com 2h).", j["erros"])
        self.assertIn("Ana Manhã — Qui 04/03: Estagiário: o dia precisa ter 4h ou 8h (está com 6h).", j["erros"])
        dias = j["funcionarios"][0]["semanas"][0]["dias"]
        self.assertEqual(dias[2]["choque"], "Estagiário: o dia precisa ter 4h ou 8h (está com 2h).")
        j = self.simular([dia(self.ana, QUA, ("09:00", "13:30")), dia(self.ana, QUI, ("09:00", "12:30"))])
        self.assertIn("Ana Manhã — Qua 03/03: Estagiário: o dia precisa ter 4h ou 8h (está com 4h30).", j["erros"])

    def test_regra_4h_8h_nao_vale_para_contratado(self):
        fid = self.cadastrar("Caio Contratado", ("08:00", "17:00"), cargo="Contratado", almoco=("12:00", "13:00"))
        # 5h na quarta e 11h na quinta: a semana fecha e não há regra de 4h/8h para contratado.
        j = self.simular([dia(fid, QUA, ("08:00", "14:00", "12:00", "13:00")),
                          dia(fid, QUI, ("07:00", "19:00", "12:00", "13:00"))])
        self.assertTrue(j["ok"], j["erros"])

    def test_grava_so_a_semana_e_nao_mexe_na_escala_base(self):
        dias = self.mover_ana() + [dia(self.ana, SEX), dia(self.ana, TER, ("09:00", "17:00"))]
        aid = self.trocar_horario(self.adm, dias).get_json()["id"]
        datas = {str(e["data"]) for e in db.consultar("SELECT data FROM horario_excecoes WHERE ajuste_id = ?", (aid,))}
        self.assertEqual(datas, {TER, QUA, QUI, SEX})
        self.acao(self.adm, aid, "aprovar")
        self.assertEqual(self.pedido(aid)["status"], "APROVADO")
        self.assertEqual([d["origem"] for d in self.semana(self.ana, SEG)["dias"]], ["base", "ajuste", "ajuste", "ajuste", "ajuste"])
        self.assertEqual({(h["entrada"], h["saida"]) for h in db.consultar(
            "SELECT * FROM horarios WHERE funcionario_id = ?", (self.ana,))}, {("09:00", "13:00")})

    def test_semana_seguinte_volta_a_escala_base(self):
        aid = self.trocar_horario(self.adm, self.mover_ana()).get_json()["id"]
        self.assertEqual({d["origem"] for d in self.semana(self.ana, SEG)["dias"]}, {"base"})  # pendente não vale
        self.acao(self.adm, aid, "aprovar")
        self.assertEqual(self.semana(self.ana, SEG)["dias"][3]["turnos"][0]["fim"], "17:00")
        seguinte = self.semana(self.ana, "2027-03-08")
        self.assertEqual(({d["origem"] for d in seguinte["dias"]}, seguinte["total"]), ({"base"}, 1200))

    def test_dia_de_estagiario_com_almoco_nao_gera_saldo_falso(self):
        carla = self.cadastrar("Carla Estágio", ("08:00", "16:00"), almoco=("12:00", "12:30"))
        paulo = self.cadastrar("Paulo Contratado", ("08:00", "17:00"), cargo="Contratado", almoco=("12:00", "13:00"))
        for fid, t in ((carla, ("08:00", "16:00", "12:00", "12:30")), (paulo, ("08:00", "17:00", "12:00", "13:00"))):
            j = self.simular([dia(fid, QUA, t)])
            self.assertTrue(j["ok"], j["erros"])
            self.assertEqual(j["funcionarios"][0]["semanas"][0]["dias"][2]["horas"], "8h")

    def test_simular_nao_grava_nada(self):
        self.simular(self.mover_ana())
        self.assertEqual(db.consultar("SELECT * FROM ajustes_horario"), [])
        self.assertEqual(db.consultar("SELECT * FROM horario_excecoes"), [])

    def test_motivo_obrigatorio_choque_e_fim_de_semana(self):
        self.assertIn("Escreva o motivo (ex.: prova).", self.trocar_horario(self.adm, self.mover_ana(), motivo=" ").get_json()["erros"])
        r = self.trocar_horario(self.adm, [dia(self.ana, SEG, ("09:00", "13:00"), ("12:00", "16:00")), dia(self.ana, TER)])
        self.assertIn("Ana Manhã — Choque em Seg 01/03: 12:00–16:00 já está ocupado (09:00–13:00).", r.get_json()["erros"])
        r = self.trocar_horario(self.adm, [dia(self.ana, "2027-03-06", ("09:00", "13:00"))])
        self.assertIn("Sáb 06/03: ajustes só de segunda a sexta.", r.get_json()["erros"])


class TestTrocaComColega(BaseAjustes):
    DE_QUA = {"data": QUA, "inicio": "09:00", "fim": "13:00"}

    def test_passo_2_so_colegas_sem_choque(self):
        carla = self.cadastrar("Carla Manhã", ("09:00", "13:00"))
        ids = [c["id"] for c in self.opcoes(self.DE_QUA)]
        self.assertIn(self.beto, ids)
        self.assertNotIn(carla, ids)
        self.assertNotIn(self.ana, ids)

    def test_caso_a_mesmo_dia(self):
        [beto] = self.opcoes(self.DE_QUA, para={"inicio": "13:00", "fim": "17:00"})
        self.assertTrue(beto["fecha_no_dia"])
        self.assertEqual(beto["compensacoes"], [])
        texto = "Ana Manhã troca qua 09:00–13:00 por qua 13:00–17:00, com Beto Tarde. Beto Tarde fica com qua 09:00–13:00."
        self.assertEqual(beto["resumo"], texto)
        r = self.trocar_com_colega(self.adm, self.DE_QUA, self.beto, para={"inicio": "13:00", "fim": "17:00"})
        self.assertEqual(r.status_code, 200, r.get_json())
        aid = r.get_json()["id"]
        self.assertEqual((self.pedido(aid)["tipo"], self.pedido(aid)["resumo"]), ("TROCA_COLEGA", texto))
        self.acao(self.adm, aid, "aprovar")
        self.assertEqual(self.semana(self.ana, SEG)["dias"][2]["turnos"][0]["inicio"], "13:00")
        self.assertEqual(self.semana(self.beto, SEG)["dias"][2]["turnos"][0]["inicio"], "09:00")

    def test_caso_a_com_duracoes_diferentes_nao_existe(self):
        dani = self.cadastrar("Dani Tarde Longa", ("13:00", "21:00"), almoco=("14:00", "14:30"))  # 8h à tarde
        self.assertEqual(self.opcoes(self.DE_QUA, para={"inicio": "13:00", "fim": "21:00"}), [])
        r = self.trocar_com_colega(self.adm, self.DE_QUA, dani, para={"inicio": "13:00", "fim": "21:00"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Na troca no mesmo dia, os dois horários precisam ter a mesma duração.", r.get_json()["erros"])
        r = self.trocar_com_colega(self.adm, self.DE_QUA, self.beto, para={"inicio": "13:00", "fim": "17:00"},
                                   compensa={"data": QUI, "inicio": "13:00", "fim": "17:00"})
        self.assertIn("A troca no mesmo dia não tem compensação em outro dia.", r.get_json()["erros"])

    def test_caso_b_dois_dias(self):
        [beto] = self.opcoes(self.DE_QUA)
        self.assertFalse(beto["fecha_no_dia"])
        self.assertEqual([o["texto"] for o in beto["compensacoes"]],
                         ["Seg 01/03 13:00–17:00", "Ter 02/03 13:00–17:00", "Qui 04/03 13:00–17:00", "Sex 05/03 13:00–17:00"])
        comp = {"data": QUI, "inicio": "13:00", "fim": "17:00"}
        r = self.trocar_com_colega(self.adm, self.DE_QUA, self.beto, compensa=comp)
        self.assertEqual(r.status_code, 200, r.get_json())
        aid = r.get_json()["id"]
        self.assertEqual(self.pedido(aid)["resumo"], "Ana Manhã sai de qua 09:00–13:00. Beto Tarde cobre esse horário. "
                                                     "Em troca, Ana Manhã faz qui 13:00–17:00 no lugar de Beto Tarde.")
        self.assertEqual({e["funcionario_id"] for e in db.consultar(
            "SELECT * FROM horario_excecoes WHERE ajuste_id = ?", (aid,))}, {self.ana, self.beto})

    def test_passo_3_so_dias_com_4h_8h_e_saldo_zero(self):
        # Beto faz só 2h na quinta: assumir esse horário deixa a quinta da Ana com 6h e não fecha ninguém.
        db.executar("UPDATE horarios SET saida = '15:00' WHERE funcionario_id = ? AND dia_semana = 3", (self.beto,))
        [beto] = self.opcoes(self.DE_QUA)
        self.assertEqual([o["data"] for o in beto["compensacoes"]], [SEG, TER, SEX])
        r = self.trocar_com_colega(self.adm, self.DE_QUA, self.beto, compensa={"data": QUI, "inicio": "13:00", "fim": "15:00"})
        self.assertEqual(r.status_code, 400)
        erros = r.get_json()["erros"]
        self.assertIn("Ana Manhã — Semana de 01/03 a 05/03: faltam 2h para fechar a carga de 20h.", erros)
        self.assertIn("Beto Tarde — Semana de 01/03 a 05/03: passam 2h da carga de 18h.", erros)
        self.assertIn("Ana Manhã — Qui 04/03: Estagiário: o dia precisa ter 4h ou 8h (está com 6h).", erros)

    def test_recusar_derruba_as_duas_metades(self):
        aid = self.trocar_com_colega(self.adm, self.DE_QUA, self.beto,
                                     compensa={"data": QUI, "inicio": "13:00", "fim": "17:00"}).get_json()["id"]
        self.acao(self.adm, aid, "recusar")
        for fid in (self.ana, self.beto):
            self.assertEqual({d["origem"] for d in self.semana(fid, SEG)["dias"]}, {"base"})


class TestDecisaoEPermissoes(BaseAjustes):
    def test_aprovar_revalida_a_semana(self):
        aid = self.trocar_horario(self.adm, [dia(self.ana, SEG), dia(self.ana, TER, ("09:00", "17:00"))]).get_json()["id"]
        db.executar("UPDATE horarios SET saida = '14:00' WHERE funcionario_id = ? AND dia_semana = 0", (self.ana,))
        self.acao(self.adm, aid, "aprovar")
        self.assertEqual(self.pedido(aid)["status"], "PENDENTE")

    def test_recusar_com_e_sem_motivo(self):
        com = self.trocar_horario(self.adm, self.mover_ana()).get_json()["id"]
        self.assertEqual(self.acao(self.adm, com, "recusar", motivo_recusa="O setor fica sem ninguém").status_code, 302)
        self.assertEqual((self.pedido(com)["status"], self.pedido(com)["motivo_recusa"]), ("RECUSADO", "O setor fica sem ninguém"))
        sem = self.trocar_horario(self.adm, self.mover_ana()).get_json()["id"]
        self.acao(self.adm, sem, "recusar")
        self.assertEqual((self.pedido(sem)["status"], self.pedido(sem)["motivo_recusa"]), ("RECUSADO", None))

    def test_visualizador_cria_mas_nao_aprova_nem_recusa(self):
        vis = self.visualizador()
        r = self.trocar_horario(vis, self.mover_ana())
        self.assertEqual(r.status_code, 200, r.get_json())
        aid = r.get_json()["id"]
        self.assertEqual(self.pedido(aid)["criado_por_nome"], "Vera")
        self.assertEqual(self.acao(vis, aid, "aprovar").status_code, 403)
        self.assertEqual(self.acao(vis, aid, "recusar", motivo_recusa="não").status_code, 403)
        self.assertEqual(self.pedido(aid)["status"], "PENDENTE")

    def test_visualizador_so_cancela_o_que_criou(self):
        do_admin = self.trocar_horario(self.adm, self.mover_ana()).get_json()["id"]
        vis = self.visualizador()
        outro = self.visualizador("ze@ex.com", nome="Zé", ip="10.0.0.4")
        do_vis = self.trocar_com_colega(vis, TestTrocaComColega.DE_QUA, self.beto,
                                        para={"inicio": "13:00", "fim": "17:00"}).get_json()["id"]
        self.assertEqual(self.acao(vis, do_admin, "cancelar").status_code, 403)
        self.assertEqual(self.acao(outro, do_vis, "cancelar").status_code, 403)
        self.assertEqual(self.acao(self.adm, do_vis, "cancelar").status_code, 403)
        self.assertEqual(self.acao(vis, do_vis, "cancelar").status_code, 302)
        self.assertEqual(self.pedido(do_vis)["status"], "CANCELADO")
        self.acao(self.adm, do_admin, "aprovar")
        self.acao(self.adm, do_admin, "recusar")  # depois de decidido, não muda mais
        self.assertEqual((self.pedido(do_admin)["status"], self.pedido(do_vis)["status"]), ("APROVADO", "CANCELADO"))

    def test_visualizador_continua_so_leitura_no_resto(self):
        vis = self.visualizador()
        r = vis.post(f"/horarios/{self.ana}", data={"csrf": self.token(vis, "/consulta"), "entrada_0": "08:00"})
        self.assertEqual(r.status_code, 403)


class TestQuemPodeTrocar(BaseAjustes):
    """Só estagiário e contratado têm ajuste; a troca é só entre o mesmo vínculo."""
    DE_QUA = {"data": QUA, "inicio": "09:00", "fim": "13:00"}

    def setUp(self):
        super().setUp()
        self.pss = self.cadastrar("Paula PSS", ("08:00", "17:00"), cargo="PSS", almoco=("12:00", "13:00"))
        # Dois contratados que se completam na quarta: um de manhã, outro à tarde (4h cada, almoço de 1h).
        self.carlos = self.cadastrar("Carlos Contratado", ("08:00", "13:00"), cargo="Contratado", almoco=("12:00", "13:00"))
        self.dora = self.cadastrar("Dora Contratada", ("13:00", "18:00"), cargo="Contratado", almoco=("13:00", "14:00"))

    def test_regras_puras(self):
        self.assertEqual([ra.pode_ajustar(v) for v in ("Estágio", "Cargo", "PSS", None)], [True, True, False, False])
        self.assertTrue(ra.troca_permitida("Estágio", "Estágio"))
        self.assertTrue(ra.troca_permitida("Cargo", "Cargo"))
        self.assertFalse(ra.troca_permitida("Estágio", "Cargo"))
        self.assertFalse(ra.troca_permitida("PSS", "PSS"))
        self.assertEqual(ra.validar_vinculos("TROCA_COLEGA", [("Ana", "Estágio"), ("Caio", "Cargo")]),
                         ["A troca é só entre estagiários ou entre contratados."])

    def test_pss_nao_tem_ajuste(self):
        dias = [dia(self.pss, QUA, ("08:00", "13:00", "12:00", "13:00")), dia(self.pss, QUI, ("07:00", "21:00", "12:00", "13:00"))]
        erro = "Paula PSS: só estagiário e contratado podem ter ajuste de horário."
        self.assertIn(erro, self.simular(dias)["erros"])
        r = self.trocar_horario(self.adm, dias)
        self.assertEqual(r.status_code, 400)
        self.assertIn(erro, r.get_json()["erros"])
        self.assertEqual(self.opcoes({"data": QUA, "inicio": "08:00", "fim": "17:00"}, fid=self.pss), [])
        self.assertEqual(db.consultar("SELECT * FROM ajustes_horario"), [])

    def test_estagiario_nao_troca_com_contratado(self):
        # Carlos e Dora estão livres em outros horários, mas não aparecem para a Ana (estagiária).
        ids = [c["id"] for c in self.opcoes(self.DE_QUA)]
        self.assertEqual(ids, [self.beto])
        r = self.trocar_com_colega(self.adm, {"data": QUA, "inicio": "13:00", "fim": "18:00"}, self.carlos,
                                   fid=self.dora, para={"inicio": "08:00", "fim": "13:00"})
        self.assertEqual(r.status_code, 200, r.get_json())  # contratado com contratado: pode
        r = self.trocar_com_colega(self.adm, self.DE_QUA, self.dora, para={"inicio": "13:00", "fim": "18:00"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("A troca é só entre estagiários ou entre contratados.", r.get_json()["erros"])
        r = self.trocar_com_colega(self.adm, {"data": QUA, "inicio": "08:00", "fim": "17:00"}, self.carlos, fid=self.pss)
        self.assertIn("Paula PSS: só estagiário e contratado podem ter ajuste de horário.", r.get_json()["erros"])

    def test_contratado_troca_com_contratado_no_mesmo_dia(self):
        de = {"data": QUA, "inicio": "08:00", "fim": "13:00"}
        [dora] = self.opcoes(de, para={"inicio": "13:00", "fim": "18:00"}, fid=self.carlos)
        self.assertEqual((dora["id"], dora["fecha_no_dia"]), (self.dora, True))
        r = self.trocar_com_colega(self.adm, de, self.dora, fid=self.carlos, para={"inicio": "13:00", "fim": "18:00"})
        self.assertEqual(r.status_code, 200, r.get_json())
        ids = [c["id"] for c in self.adm.get(f"/funcionarios/compativeis?funcionario_id={self.carlos}&data={QUA}"
                                             f"&inicio=08:00&fim=13:00").get_json()]
        self.assertEqual(ids, [self.dora])  # nem estagiário nem PSS

    def test_aprovar_revalida_o_vinculo(self):
        aid = self.trocar_horario(self.adm, self.mover_ana()).get_json()["id"]
        db.executar("UPDATE funcionarios SET cargo = 'PSS' WHERE id = ?", (self.ana,))
        self.acao(self.adm, aid, "aprovar")
        self.assertEqual(self.pedido(aid)["status"], "PENDENTE")
