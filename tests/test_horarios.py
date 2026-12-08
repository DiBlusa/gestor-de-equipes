"""Almoço, carga horária, cobertura por setor e sugestão de escala (regras_horario.py) e as telas de Horários."""
import sqlite3
import unittest
from collections import Counter

from base import Base, db

import regras_horario as rh


def pessoa(i, setor="Financeiro", cargo="PSS", entrada="08:00", saida="17:00", almoco=None):
    ai, af = almoco or ("", "")
    return {"id": i, "nome": f"Pessoa {i:02d}", "cargo": cargo, "setor": setor, "entrada": entrada, "saida": saida,
            "almoco_inicio": ai, "almoco_fim": af}


def com_sugestao(pessoas, sugestao):
    return [dict(p, almoco_inicio=sugestao.get(p["id"], ("", ""))[0], almoco_fim=sugestao.get(p["id"], ("", ""))[1])
            for p in pessoas]


def menor_atendendo(pessoas, setor):
    return min(f["atendendo"] for f in rh.cobertura(pessoas)[setor]["faixas"])


def cenario_no_minimo():
    """Cada setor fica exatamente no mínimo em alguma faixa e nunca abaixo."""
    emissao = [pessoa(1, "Administrativo", almoco=("12:00", "13:00")),
               pessoa(2, "Administrativo", almoco=("13:00", "14:00"))]
    balcao = [pessoa(10 + i, "Atendimento", almoco=(ini, fim)) for i, (ini, fim) in
              enumerate([("11:30", "12:30")] * 2 + [("12:30", "13:30")] * 2 + [("13:30", "14:30")] * 2)]
    divida = [pessoa(20 + i, "Financeiro", almoco=(ini, fim)) for i, (ini, fim) in
              enumerate([("12:00", "13:00")] * 2 + [("13:30", "14:30")] * 2)]
    return emissao + balcao + divida


class TestCargaHoraria(unittest.TestCase):
    def test_pss_desconta_almoco(self):
        self.assertEqual(rh.minutos_trabalhados("PSS", "08:00", "17:00", "12:00", "13:00"), 480)
        dia = {"entrada": "08:00", "saida": "17:00", "almoco_inicio": "12:00", "almoco_fim": "13:00"}
        self.assertEqual(rh.carga_semanal("PSS", [dia] * 5), 40 * 60)
        self.assertEqual(rh.formatar_duracao(40 * 60), "40h 00min")

    def test_estagiario_nao_desconta_almoco(self):
        self.assertEqual(rh.minutos_trabalhados("Estágio", "08:00", "16:00", "11:30", "12:00"), 480)
        self.assertEqual(rh.minutos_trabalhados("Estágio", "08:00", "12:00"), 240)
        dobra = {"entrada": "08:00", "saida": "16:00", "almoco_inicio": "11:30", "almoco_fim": "12:00"}
        meio = {"entrada": "08:00", "saida": "12:00"}
        self.assertEqual(rh.carga_semanal("Estágio", [dobra, meio, dobra, meio, dobra]), 32 * 60)

    def test_vinculo_vem_do_cargo(self):
        self.assertEqual([rh.vinculo(c) for c in ("Estagiário", "PSS", "Contratado", "Outro", None)],
                         ["Estágio", "PSS", "Cargo", None, None])
        self.assertEqual(rh.minutos_trabalhados("Cargo", "08:00", "17:00", "12:00", "13:00"), 480)


class TestValidacao(unittest.TestCase):
    def erros(self, vinc, entrada, saida, ai="", af=""):
        return rh.validar_dia(vinc, entrada, saida, ai, af)

    def test_dias_validos(self):
        self.assertEqual(self.erros("PSS", "08:00", "17:00", "12:00", "13:00"), [])
        self.assertEqual(self.erros("Estágio", "08:00", "16:00", "11:30", "12:00"), [])
        self.assertEqual(self.erros("Estágio", "08:00", "12:00"), [])
        self.assertEqual(self.erros("PSS", "", ""), [])  # folga

    def test_almoco_fora_da_janela(self):
        fora = "o almoço precisa ficar entre 11:00 e 15:30."
        self.assertIn(fora, self.erros("PSS", "07:00", "17:00", "10:30", "11:30"))  # começa antes
        self.assertIn(fora, self.erros("PSS", "08:00", "17:00", "15:00", "16:00"))  # termina depois
        # Os limites da janela valem
        self.assertNotIn(fora, self.erros("PSS", "07:00", "17:00", "11:00", "12:00"))
        self.assertNotIn(fora, self.erros("PSS", "08:00", "17:00", "14:30", "15:30"))

    def test_regras_de_almoco(self):
        casos = [
            ("PSS", "08:00", "17:00", "", ""),               # PSS sem almoço
            ("Cargo", "08:00", "17:00", "12:00", "12:30"),   # duração errada
            ("Estágio", "08:00", "16:00", "", ""),           # estagiário dobrando sem almoço
            ("Estágio", "08:00", "12:00", "11:30", "12:00"), # estagiário de 4h com almoço
            ("PSS", "08:00", "17:00", "12:00", ""),          # só o início
            ("PSS", "08:00", "17:00", "", "13:00"),          # só o fim
            ("PSS", "13:00", "17:00", "12:00", "13:00"),     # fora do expediente
            ("PSS", "", "", "12:00", "13:00"),               # folga com almoço
            (None, "08:00", "17:00", "12:00", "13:00"),      # cargo fora da lista
        ]
        for caso in casos:
            with self.subTest(caso=caso):
                self.assertTrue(self.erros(*caso))


class TestCobertura(unittest.TestCase):
    def test_tres_almocando_juntos_e_so_elas_no_dia(self):
        pessoas = [pessoa(i, "Administrativo", almoco=("12:00", "13:00")) for i in range(3)]
        faixas = {f["inicio"]: f["atendendo"] for f in rh.cobertura(pessoas)["Administrativo"]["faixas"]}
        self.assertEqual((faixas["12:00"], faixas["12:30"], faixas["13:00"]), (0, 0, 3))
        alertas = rh.alertas_de_cobertura(pessoas, "Segunda")
        self.assertTrue(any("Administrativo na segunda" in a and "sobram 0" in a for a in alertas))

    def test_cada_setor_exatamente_no_minimo_e_valido(self):
        pessoas = cenario_no_minimo()
        cob = rh.cobertura(pessoas)
        for setor, minimo in rh.MIN_ATENDENDO_POR_SETOR.items():
            with self.subTest(setor=setor):
                self.assertTrue(cob[setor]["ok"])
                self.assertEqual(menor_atendendo(pessoas, setor), minimo)
        self.assertEqual(rh.alertas_de_cobertura(pessoas, "Segunda"), [])

    def test_balcao_com_3_numa_faixa_alerta_so_o_balcao(self):
        pessoas = cenario_no_minimo()
        for p in pessoas:
            if p["id"] == 12:  # um terceiro do Atendimento vai almoçar com a turma das 11:30
                p["almoco_inicio"], p["almoco_fim"] = "11:30", "12:30"
        cob = rh.cobertura(pessoas)
        self.assertFalse(cob["Atendimento"]["ok"])
        self.assertTrue(cob["Administrativo"]["ok"] and cob["Financeiro"]["ok"])
        alertas = rh.alertas_de_cobertura(pessoas, "Terça")
        self.assertEqual(len(alertas), 1)
        self.assertIn("Atendimento na terça", alertas[0])
        self.assertIn("sobram 3", alertas[0])

    def test_estagiario_meio_periodo_conta_no_expediente_e_sem_setor_nao_conta(self):
        pessoas = [pessoa(1, "Administrativo", "Estagiário", "08:00", "12:00"),
                   pessoa(2, None, almoco=("12:00", "13:00"))]
        faixas = {f["inicio"]: f["atendendo"] for f in rh.cobertura(pessoas)["Administrativo"]["faixas"]}
        self.assertEqual((faixas["11:30"], faixas["12:00"]), (1, 0))


class TestSugestao(unittest.TestCase):
    def test_seis_pessoas_em_turmas_de_2_a_3(self):
        pessoas = ([pessoa(i, "Financeiro") for i in range(1, 4)]
                   + [pessoa(i, "Financeiro", "Estagiário", "08:00", "16:00") for i in range(4, 7)])
        sugestao, avisos = rh.sugerir_almocos(pessoas, "Segunda")
        self.assertEqual(sorted(sugestao), [1, 2, 3, 4, 5, 6])
        resultado = com_sugestao(pessoas, sugestao)
        for p in resultado:
            self.assertEqual(rh.validar_dia(rh.vinculo(p["cargo"]), p["entrada"], p["saida"],
                                            p["almoco_inicio"], p["almoco_fim"]), [], p)
        turmas = Counter(ini for ini, _ in sugestao.values())
        self.assertTrue(all(rh.TURMA_MIN <= n <= rh.TURMA_MAX for n in turmas.values()), turmas)
        self.assertGreaterEqual(menor_atendendo(resultado, "Financeiro"), rh.MIN_ATENDENDO_POR_SETOR["Financeiro"])
        self.assertEqual(avisos, [])
        self.assertEqual(rh.sugerir_almocos(pessoas, "Segunda"), (sugestao, avisos))  # determinística

    def test_duas_pessoas_no_dia_nao_esvazia_e_avisa_turma_menor(self):
        pessoas = [pessoa(1, "Administrativo"), pessoa(2, "Administrativo")]
        sugestao, avisos = rh.sugerir_almocos(pessoas, "Quarta")
        self.assertEqual(sorted(sugestao), [1, 2])
        self.assertGreaterEqual(menor_atendendo(com_sugestao(pessoas, sugestao), "Administrativo"), 1)
        self.assertTrue(any("Administrativo na quarta" in a and "1 pessoa" in a for a in avisos), avisos)

    def test_turmas_nao_misturam_setores_e_cada_setor_fica_no_minimo(self):
        pessoas = ([pessoa(i, "Atendimento") for i in range(1, 9)] + [pessoa(i, "Financeiro") for i in range(11, 16)]
                   + [pessoa(i, "Administrativo") for i in range(21, 24)])
        sugestao, _ = rh.sugerir_almocos(pessoas, "Quinta")
        resultado = com_sugestao(pessoas, sugestao)
        self.assertEqual(len(sugestao), len(pessoas))
        for setor, minimo in rh.MIN_ATENDENDO_POR_SETOR.items():
            self.assertGreaterEqual(menor_atendendo(resultado, setor), minimo, setor)
        setores_por_horario = {}
        for p in resultado:
            setores_por_horario.setdefault(p["almoco_inicio"], set()).add(p["setor"])
        # Turmas são por setor: o mesmo horário pode aparecer em setores diferentes, mas nunca passa de TURMA_MAX por setor.
        for setor in rh.MIN_ATENDENDO_POR_SETOR:
            contagem = Counter(p["almoco_inicio"] for p in resultado if p["setor"] == setor)
            self.assertLessEqual(max(contagem.values()), rh.TURMA_MAX, setor)

    def test_setor_com_gente_de_menos_avisa_e_nao_esvazia(self):
        pessoas = [pessoa(i, "Atendimento") for i in range(1, 6)]
        sugestao, avisos = rh.sugerir_almocos(pessoas, "Segunda")
        resultado = com_sugestao(pessoas, sugestao)
        self.assertTrue(any(a.startswith("Atendimento na segunda: 5 pessoas e mínimo de 4, só 1 pode almoçar por vez; "
                                         "não cabe todo mundo na janela") for a in avisos), avisos)
        self.assertGreaterEqual(menor_atendendo(resultado, "Atendimento"), 1)
        self.assertEqual(len(sugestao), 5)  # todo mundo almoça, mesmo com o setor abaixo do mínimo

    def test_uma_pessoa_sozinha_no_setor_fica_sem_sugestao_para_nao_esvaziar(self):
        sugestao, avisos = rh.sugerir_almocos([pessoa(1, "Administrativo")], "Sexta")
        self.assertEqual(sugestao, {})
        self.assertTrue(any("ficaria vazio" in a for a in avisos), avisos)

    def test_sem_setor_recebe_almoco_e_aviso(self):
        sugestao, avisos = rh.sugerir_almocos([pessoa(1, "Outro setor")], "Sexta")
        self.assertIn(1, sugestao)
        self.assertTrue(any("sem setor válido" in a for a in avisos))


class TestTelasDeHorario(Base):
    def setUp(self):
        super().setUp()
        self.adm = self.cliente("10.0.0.2")
        self.entrar(self.adm)

    def novo(self, nome, cargo="PSS", setor="Administrativo"):
        self.adm.post("/funcionarios/novo", data={
            "csrf": self.token(self.adm, "/funcionarios/novo"), "nome": nome, "cargo": cargo, "setor": setor,
            "inicio_contrato": "2026-01-01", "fim_contrato": "2026-12-31"})
        return db.consultar_um("SELECT id FROM funcionarios WHERE nome = ?", (nome,))["id"]

    def salvar_horario(self, fid, dias):
        dados = {"csrf": self.token(self.adm, f"/horarios/{fid}")}
        for i, (entrada, saida, ai, af) in dias.items():
            dados.update({f"entrada_{i}": entrada, f"saida_{i}": saida, f"almoco_inicio_{i}": ai, f"almoco_fim_{i}": af})
        return self.adm.post(f"/horarios/{fid}", data=dados)

    def test_salva_almoco_e_mostra_carga_semanal(self):
        fid = self.novo("Paula PSS")
        r = self.salvar_horario(fid, {i: ("08:00", "17:00", "12:00", "13:00") for i in range(5)})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(len(db.consultar("SELECT * FROM horarios WHERE almoco_inicio = '12:00'")), 5)
        texto = self.texto(self.adm.get("/horarios"))
        self.assertIn("40h 00min", texto)
        self.assertIn("almoço 12:00–13:00", texto)
        self.assertIn("Total na semana: 40h 00min", self.texto(self.adm.get(f"/horarios/{fid}")))

    def test_almoco_invalido_nao_grava(self):
        fid = self.novo("Paula PSS")
        for dia in [("08:00", "17:00", "", ""), ("08:00", "17:00", "10:30", "11:30"), ("08:00", "17:00", "12:00", "")]:
            with self.subTest(dia=dia):
                self.assertEqual(self.salvar_horario(fid, {0: dia}).status_code, 400)
        self.assertEqual(db.consultar("SELECT * FROM horarios"), [])

    def test_erro_aparece_embaixo_do_dia_certo(self):
        fid = self.novo("Paula PSS")
        r = self.salvar_horario(fid, {0: ("08:00", "17:00", "12:00", "13:00"), 2: ("08:00", "17:00", "", "")})
        texto = self.texto(r)
        self.assertEqual(r.status_code, 400)
        self.assertIn("Confira o horário de: Quarta", texto)
        self.assertRegex(texto, r'id="erro-dia-2"[^>]*data-servidor="1">PSS precisa de 60 min de almoço\.')
        self.assertRegex(texto, r'id="erro-dia-0"[^>]*></span>')  # segunda sem erro
        self.assertIn('value="12:00"', texto)  # o que foi digitado volta para a tela

    def test_cargo_fora_da_lista_nao_salva(self):
        fid = self.novo("Antigo")
        db.executar("UPDATE funcionarios SET cargo = 'Terceirizado' WHERE id = ?", (fid,))
        self.assertIn("não está na lista", self.texto(self.adm.get(f"/horarios/{fid}")))
        self.assertEqual(self.salvar_horario(fid, {0: ("08:00", "17:00", "12:00", "13:00")}).status_code, 400)

    def test_sugerir_e_rascunho_e_salvar_escala(self):
        ids = [self.novo(f"Emissor {n}") for n in "AB"]
        for fid in ids:
            db.inserir("INSERT INTO horarios (funcionario_id, dia_semana, entrada, saida) VALUES (?, 0, '08:00', '17:00')",
                       (fid,))
        texto = self.texto(self.adm.get("/horarios"))
        self.assertIn("almoço não informado", texto)
        self.assertIn("Atendimento na segunda", self.texto(self.adm.get("/horarios/escala/0")))  # setor sem ninguém no dia
        r = self.adm.get("/horarios/escala/0/sugerir")
        self.assertIn("Rascunho", self.texto(r))
        self.assertEqual(db.consultar("SELECT * FROM horarios WHERE almoco_inicio IS NOT NULL"), [])  # nada gravado
        token = self.token(self.adm, "/horarios/escala/0")
        dados = {"csrf": token, f"almoco_inicio_{ids[0]}": "12:00", f"almoco_fim_{ids[0]}": "13:00",
                 f"almoco_inicio_{ids[1]}": "13:00", f"almoco_fim_{ids[1]}": "14:00"}
        r = self.adm.post("/horarios/escala/0", data={**dados, "acao": "conferir"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(db.consultar("SELECT * FROM horarios WHERE almoco_inicio IS NOT NULL"), [])
        r = self.adm.post("/horarios/escala/0", data={**dados, f"almoco_fim_{ids[1]}": "13:30", "acao": "salvar"})
        self.assertEqual(r.status_code, 400)
        r = self.adm.post("/horarios/escala/0", data={**dados, "acao": "salvar"})
        self.assertEqual(r.status_code, 302)
        salvos = {h["funcionario_id"]: h["almoco_inicio"] for h in db.consultar("SELECT * FROM horarios")}
        self.assertEqual(salvos, {ids[0]: "12:00", ids[1]: "13:00"})
        self.assertEqual(self.adm.get("/horarios/escala/7").status_code, 404)
        self.assertEqual(self.adm.get("/horarios/pdf").status_code, 200)

    def test_escala_agrupa_por_setor_e_mostra_minimo(self):
        fid = self.novo("Balconista", setor="Atendimento")
        self.salvar_horario(fid, {0: ("08:00", "17:00", "12:00", "13:00")})
        texto = self.texto(self.adm.get("/horarios/escala/0"))
        for setor in rh.MIN_ATENDENDO_POR_SETOR:
            self.assertIn(setor, texto)
        self.assertIn("0 / 4", texto)
        self.assertIn('class="faixa abaixo"', texto)

    def test_banco_antigo_ganha_colunas_de_almoco(self):
        conn = sqlite3.connect(db.SQLITE_PATH)
        conn.executescript("""
            DROP TABLE horarios;
            CREATE TABLE horarios (id INTEGER PRIMARY KEY AUTOINCREMENT, funcionario_id INTEGER NOT NULL,
                dia_semana INTEGER NOT NULL, entrada TEXT, saida TEXT, UNIQUE (funcionario_id, dia_semana));
        """)
        conn.close()
        db.criar_tabelas()
        colunas = [c[1] for c in sqlite3.connect(db.SQLITE_PATH).execute("PRAGMA table_info(horarios)")]
        self.assertIn("almoco_inicio", colunas)
        self.assertIn("almoco_fim", colunas)
