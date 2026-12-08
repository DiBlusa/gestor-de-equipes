"""Geração dos PDFs (Consulta, Funcionários, perfil do funcionário, Férias e Horários).

Usa fpdf2, que é 100% Python: funciona no PC, no PythonAnywhere e no Cloud Run sem
instalar nada no sistema. As fontes padrão do PDF (Helvetica) cobrem os acentos do
português; símbolos fora disso (—, ✓...) são trocados por equivalentes simples.
"""
import os

from fpdf import FPDF
from fpdf.fonts import FontFace

import config
import regras
import regras_ferias as rf
import regras_horario as rh
from regras import formatar_data as _data, para_data

CINZA_CABECALHO = (232, 238, 248)   # mesmo tom do cabeçalho das tabelas na tela (#E8EEF8)
AZUL_TITULO = (10, 45, 119)         # azul-profundo do tema (azul oficial misturado ao tom do texto)
AZUL_CLARO_LINHA = (21, 157, 215)   # azul-claro oficial (#159DD7)
LOGO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "img", "marca.svg")
LOGO_LARGURA = 14                   # mm (a marca é quadrada)
_TROCAS = {"—": "-", "–": "-", "✓": "Sim", "“": '"', "”": '"', "‘": "'", "’": "'", "…": "..."}


def _t(valor) -> str:
    """Texto seguro para as fontes padrão do PDF (latin-1)."""
    texto = "" if valor is None else str(valor)
    for de, para in _TROCAS.items():
        texto = texto.replace(de, para)
    return texto.encode("latin-1", "replace").decode("latin-1")


class Relatorio(FPDF):
    def __init__(self, titulo: str, autor: str, paisagem: bool = False):
        super().__init__(orientation="L" if paisagem else "P", unit="mm", format="A4")
        self.titulo = titulo
        self.autor = autor
        self.gerado_em = regras.agora().strftime("%d/%m/%Y às %H:%M")
        self.set_title(_t(titulo))
        self.set_author(_t(autor))
        self.set_creator("Gerenciador de Funcionários")
        self.set_auto_page_break(True, margin=16)
        self.add_page()

    def header(self):
        topo = self.t_margin
        altura_logo = LOGO_LARGURA
        texto_x = self.l_margin
        if os.path.exists(LOGO):  # sem o arquivo, o PDF sai igual, só sem o logo
            self.image(LOGO, x=self.l_margin, y=topo, w=LOGO_LARGURA)
            texto_x = self.l_margin + LOGO_LARGURA + 6
        # Título e "gerado em" alinhados à direita do logo
        self.set_xy(texto_x, topo + 1)
        self.set_font("Helvetica", "B", 15)
        self.set_text_color(*AZUL_TITULO)
        self.cell(0, 8, _t(self.titulo), new_x="LEFT", new_y="NEXT")
        self.set_font("Helvetica", "", 9)
        self.set_text_color(100)
        self.cell(0, 5, _t(f"Gerado em {self.gerado_em} por {self.autor}"), new_x="LEFT", new_y="NEXT")
        self.cell(0, 4, _t(config.NOME_ORGANIZACAO), new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0)
        y_linha = max(self.get_y(), topo + altura_logo) + 2
        self.set_draw_color(*AZUL_CLARO_LINHA)
        self.set_line_width(0.4)
        self.line(self.l_margin, y_linha, self.w - self.r_margin, y_linha)
        self.set_line_width(0.2)
        self.set_draw_color(200)
        self.set_y(y_linha + 5)

    def footer(self):
        self.set_y(-12)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(120)
        self.cell(0, 5, _t(f"Gerado por {self.autor} em {self.gerado_em} · Gerenciador de Funcionários · "
                           f"página {self.page_no()} de {{nb}}"), align="C")
        self.set_text_color(0)

    def secao(self, texto: str):
        if self.get_y() > self.h - 40:  # não deixa o título sozinho no pé da página
            self.add_page()
        self.set_font("Helvetica", "B", 12)
        self.cell(0, 7, _t(texto), new_x="LMARGIN", new_y="NEXT")
        self.ln(1)

    def texto(self, texto: str, tamanho: int = 10):
        self.set_font("Helvetica", "", tamanho)
        self.multi_cell(0, 5, _t(texto), new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def tabela(self, cabecalho, linhas, larguras=None, alinhamento=None, vazio="Sem dados."):
        if not linhas:
            self.texto(vazio)
            return
        self.set_font("Helvetica", "", 9)
        with self.table(
            col_widths=larguras,
            text_align=alinhamento or "LEFT",
            line_height=6,
            headings_style=FontFace(emphasis="BOLD", fill_color=CINZA_CABECALHO),
            borders_layout="HORIZONTAL_LINES",
            first_row_as_headings=True,
        ) as tab:
            for linha in [cabecalho, *linhas]:
                row = tab.row()
                for celula in linha:
                    row.cell(_t(celula))
        self.ln(4)

    def bytes(self) -> bytes:
        return bytes(self.output())


# ---------- Os 4 relatórios ----------

def consulta(d: dict, autor: str) -> bytes:
    r = Relatorio("Consulta - Painel geral", autor)

    r.secao("Indicadores")
    status = d["status_ferias"]
    r.tabela(["Indicador", "Valor"], [
        ["Funcionários ativos", d["ativos"]],
        ["Funcionários inativos", d["inativos"]],
        ["Total cadastrado", d["total"]],
        [f"Contratos que vencem em {d['dias_aviso']} dias", len(d["vencendo"])],
        *[[f"Férias - {s}", status.get(s, 0)] for s in d["status_lista"]],
    ], larguras=(4, 1), alinhamento=("LEFT", "RIGHT"))

    r.secao("Distribuição por setor (ativos)")
    r.tabela(["Setor", "Funcionários"], [[n, q] for n, q in d["por_setor"]],
             larguras=(4, 1), alinhamento=("LEFT", "RIGHT"))
    r.secao("Distribuição por cargo (ativos)")
    r.tabela(["Cargo", "Funcionários"], [[n, q] for n, q in d["por_cargo"]],
             larguras=(4, 1), alinhamento=("LEFT", "RIGHT"))

    r.secao(f"Contratos que vencem nos próximos {d['dias_aviso']} dias")
    r.tabela(["Nome", "Cargo", "Setor", "Fim do contrato", "Faltam (dias)"], [
        [f["nome"], f["cargo"] or "-", f["setor"] or "-", _data(f["fim_contrato"]),
         (para_data(f["fim_contrato"]) - d["hoje"]).days]
        for f in d["vencendo"]
    ], larguras=(3, 2, 2, 2, 1.5), alinhamento=("LEFT", "LEFT", "LEFT", "LEFT", "RIGHT"),
        vazio=f"Nenhum contrato vence nos próximos {d['dias_aviso']} dias.")

    r.secao("Calendário de férias - próximos 12 meses")
    linhas = []
    for m in d["meses"]:
        if not m["itens"]:
            linhas.append([m["nome"], "Ninguém de férias", "", "", "", ""])
        for fe in m["itens"]:
            linhas.append([m["nome"], fe["nome"], f"{fe['periodo']}º", _data(fe["inicio"]),
                           _data(fe["fim"]), fe["status"]])
    r.tabela(["Mês", "Funcionário", "Período", "Início", "Fim", "Status"], linhas,
             larguras=(2.2, 3, 1.2, 1.6, 1.6, 1.6))
    return r.bytes()


def funcionarios(lista, filtro: str, autor: str) -> bytes:
    r = Relatorio("Funcionários", autor, paisagem=True)
    r.texto(f"Filtro: {filtro} · {len(lista)} funcionário(s)")
    r.tabela(["Nome", "Cargo", "Setor", "Início do contrato", "Fim do contrato", "Situação"], [
        [f["nome"], f["cargo"] or "-", f["setor"] or "-", _data(f["inicio_contrato"]),
         _data(f["fim_contrato"]), "Ativo" if f["ativo"] else "Inativo"]
        for f in lista
    ], larguras=(4, 3, 3, 2, 2, 1.5), vazio="Nenhum funcionário neste filtro.")
    return r.bytes()


def _proxima(saldo) -> str:
    return f"+15 dias em {_data(saldo['proxima'])}" if saldo["proxima"] else "-"


def _quadro_saldo(r, saldo):
    r.tabela(["Dias restantes", "Agendado", "Disponível para agendar", "Próxima aquisição"], [
        [f"{saldo['restantes']} dias", f"{saldo['agendado']} dias", f"{saldo['disponivel']} dias", _proxima(saldo)],
    ], larguras=(1, 1, 1.4, 1.6), alinhamento=("RIGHT", "RIGHT", "RIGHT", "LEFT"))
    r.tabela(["Contrato", "Período do contrato", "Dias ganhos", "Dias tirados", "Saldo que passou para o seguinte"], [
        [c["nome"] + (" (atual)" if i == len(saldo["contratos"]) - 1 else ""),
         f"{_data(c['inicio'])} a {_data(c['fim'])}", c["ganhos"], c["tirados"],
         f"{c['saldo_final']} até hoje" if i == len(saldo["contratos"]) - 1 else c["saldo_final"]]
        for i, c in enumerate(saldo["contratos"])
    ], larguras=(1.6, 2.4, 1, 1, 2), alinhamento=("LEFT", "LEFT", "RIGHT", "RIGHT", "RIGHT"))


def ferias(lista, divididos, saldos, autor: str) -> bytes:
    r = Relatorio("Férias", autor, paisagem=True)
    r.texto('"Aguardando": ainda não completou 6 meses · "Pendente": já pode tirar · '
            '"editada": datas definidas à mão.', tamanho=9)
    r.tabela(["Nome", "Setor", "Período", "Início", "Fim", "Dias", "Status", "Deseja os 15 dias"], [
        [fe["nome"], fe["setor"] or "-",
         f"{fe['periodo']}º" + (" (editada)" if fe.get("datas_manuais") else ""),
         _data(fe["inicio"]), _data(fe["fim"]), rf.dias_ferias(fe["inicio"], fe["fim"]), fe["status"],
         ("Sim" if fe["funcionario_id"] in divididos else "Não") if fe["periodo"] == 1 else ""]
        for fe in lista
    ], larguras=(4, 2.5, 2, 2, 2, 1, 2, 2.2),
        alinhamento=("LEFT", "LEFT", "LEFT", "LEFT", "LEFT", "RIGHT", "LEFT", "CENTER"),
        vazio="Nenhum funcionário ativo cadastrado.")

    r.secao("Saldo de férias")
    r.texto("15 dias a cada 6 meses completos de contrato, somando todos os contratos, menos os dias tirados. "
            'Férias "Prevista" contam como agendado.', tamanho=9)
    pessoas = [(fe["funcionario_id"], fe["nome"]) for fe in lista if fe["periodo"] == 1]
    r.tabela(["Nome", "Dias restantes", "Agendado", "Disponível para agendar", "Próxima aquisição"], [
        [nome, s["restantes"], s["agendado"], s["disponivel"], _proxima(s)]
        for fid, nome in pessoas if (s := saldos.get(fid))
    ], larguras=(4, 1.6, 1.4, 2, 2.4), alinhamento=("LEFT", "RIGHT", "RIGHT", "RIGHT", "LEFT"),
        vazio="Nenhum funcionário ativo cadastrado.")
    return r.bytes()


def perfil(d: dict, autor: str) -> bytes:
    """Perfil do funcionário (rotas/funcionarios.py, dados_perfil): dados e contrato, horário e férias."""
    f, c = d["f"], d["contrato"]
    r = Relatorio(f["nome"], autor)

    r.secao("Dados e contrato")
    r.tabela(["Vínculo", "Setor", "Situação", "Contrato atual", "Faltam"], [[
        f["cargo"] or "-", f["setor"] or "-", "Ativo" if f["ativo"] else "Inativo",
        f"{c['nome']}: {_data(c['inicio'])} a {_data(c['fim'])}",
        "vencido" if c["vencido"] else f"{c['faltam']} dias ({c['progresso']}% cumprido)",
    ]], larguras=(1.5, 1.8, 1.2, 3, 2))
    r.tabela(["Contrato", "Período", "Férias na renovação"], [
        [rf.nome_contrato(x["numero"]), f"{_data(x['inicio'])} a {_data(x['fim'])}",
         ("Não tiradas passaram adiante" if x["renovacao"]["ferias_transferidas"] else "Já tiradas")
         if x.get("renovacao") else "atual" if x["id"] == d["atual"]["id"] else "-"]
        for x in d["contratos"]
    ], larguras=(1.5, 2.5, 2.5))

    r.secao("Horário semanal")
    r.tabela(["Dia", "Entrada", "Saída", "Almoço", "Horas"], [
        [x["nome"], x["h"]["entrada"], x["h"]["saida"],
         f"{x['h']['almoco_inicio']} - {x['h']['almoco_fim']}" if x["h"]["almoco_inicio"]
         else ("não informado" if x["falta_almoco"] else "-"), rh.formatar_duracao(x["minutos"])]
        if x["h"] else [x["nome"], "Folga", "", "", "-"]
        for x in d["semana"]
    ], larguras=(1.5, 1, 1, 1.6, 1.2), alinhamento=("LEFT", "LEFT", "LEFT", "LEFT", "RIGHT"))
    r.texto(f"Carga horária semanal: {rh.formatar_duracao(d['carga'])}")

    r.secao("Férias")
    _quadro_saldo(r, d["saldo"])
    if d["afazer"]:
        r.texto("A fazer: " + "; ".join(f"{a['texto']} ({a['acao']})" for a in d["afazer"]) + ".", tamanho=9)
    r.tabela(["Contrato", "Período", "Início", "Fim", "Dias", "Status"], [
        [rf.nome_contrato(p["numero"]), f"{p['periodo']}º", _data(p["inicio"]), _data(p["fim"]),
         rf.dias_ferias(p["inicio"], p["fim"]), p["status"] + (" (estimado na migração)" if p.get("estimado") else "")]
        for p in d["periodos"]
    ], larguras=(1.6, 0.9, 1.4, 1.4, 0.8, 2.4), alinhamento=("LEFT", "LEFT", "LEFT", "LEFT", "RIGHT", "LEFT"),
        vazio="Nenhum período de férias registrado.")
    return r.bytes()


def horarios(funcs, grade, cargas, escalas, autor: str) -> bytes:
    """Horários da semana (com almoço e carga semanal) e a escala de almoço de cada dia."""
    r = Relatorio("Horários", autor, paisagem=True)
    dias = regras.DIAS_SEMANA
    linhas = []
    for f in funcs:
        linha = [f["nome"], f["setor"] or "-"]
        for i in range(len(dias)):
            h = grade.get(f["id"], {}).get(i)
            if not h:
                linha.append("-")
                continue
            texto = f"{h['entrada'] or '?'} - {h['saida'] or '?'}"
            if h.get("almoco_inicio"):
                texto += f"\nalmoço {h['almoco_inicio']} - {h['almoco_fim']}"
            linha.append(texto)
        linha.append(rh.formatar_duracao(cargas[f["id"]]) if cargas[f["id"]] else "-")
        linhas.append(linha)
    r.tabela(["Nome", "Setor", *dias, "Carga semanal"], linhas, larguras=(3.2, 2.4, *([2.2] * len(dias)), 1.8),
             alinhamento=("LEFT", "LEFT", *(["CENTER"] * len(dias)), "RIGHT"),
             vazio="Nenhum funcionário ativo cadastrado.")

    faixas = [rh.hhmm(t) for t in rh.faixas()]
    for e in escalas:
        r.add_page()
        r.secao(f"Escala de almoço - {e['dia']} (janela {rh.JANELA_ALMOCO[0]} às {rh.JANELA_ALMOCO[1]})")
        linhas = []
        grupos = list(e["grupos"])
        if e["sem_setor"]:
            grupos.append({"setor": "Sem setor válido (não conta na cobertura)", "pessoas": e["sem_setor"],
                           "faixas": None})
        for g in grupos:
            if not g["pessoas"] and g["faixas"] is None:
                continue
            linhas.append([g["setor"], "", *([""] * len(faixas))])
            for p in g["pessoas"]:
                almoco = f"{p['almoco_inicio']} - {p['almoco_fim']}" if p.get("almoco_inicio") else "-"
                linhas.append([f"  {p['nome']} ({p['entrada']}-{p['saida']})", almoco,
                               *["ALMOÇO" if rh.almocando(p, rh.minutos(t)) else
                                 ("" if rh.atendendo(p, rh.minutos(t)) else "-") for t in faixas]])
            if g["faixas"] is not None:
                linhas.append([f"  Atendendo / mínimo {g['minimo']}", "",
                               *[f"{f['atendendo']}" + ("" if f["ok"] else " (abaixo)") for f in g["faixas"]]])
        r.tabela(["Pessoa", "Almoço", *faixas], linhas, larguras=(4.5, 2, *([1.3] * len(faixas))),
                 alinhamento=("LEFT", "CENTER", *(["CENTER"] * len(faixas))))
        alertas = [f"{g['setor']}: abaixo do mínimo de {g['minimo']} às "
                   + ", ".join(f["inicio"] for f in g["faixas"] if not f["ok"])
                   for g in e["grupos"] if not g["ok"]]
        if alertas:
            r.texto("Atenção - " + "; ".join(alertas) + ".")
    return r.bytes()
