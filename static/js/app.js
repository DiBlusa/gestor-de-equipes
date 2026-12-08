/* Comportamentos da interface. Fica num arquivo (e não dentro do HTML) para a política
   de segurança (CSP) poder proibir scripts inline. Cada bloco só age se o elemento existir. */
(function () {
  'use strict';
  const $ = (sel, raiz) => (raiz || document).querySelector(sel);
  const $$ = (sel, raiz) => Array.from((raiz || document).querySelectorAll(sel));
  const normal = t => (t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

  /* Menu lateral no celular */
  const botaoMenu = $('#menu-botao');
  if (botaoMenu) {
    const alternar = abrir => {
      abrir = abrir ?? !document.body.classList.contains('menu-aberto');
      document.body.classList.toggle('menu-aberto', abrir);
      botaoMenu.setAttribute('aria-expanded', abrir);
    };
    botaoMenu.addEventListener('click', () => alternar());
    $('#sombra')?.addEventListener('click', () => alternar(false));
    document.addEventListener('keydown', e => { if (e.key === 'Escape') alternar(false); });
  }

  /* Confirmação antes de enviar: <form data-confirmar="Desativar Fulano?">
     (delegação no documento: vale também para formulários que aparecem depois, como na busca de pedidos) */
  document.addEventListener('submit', e => {
    const form = e.target.closest && e.target.closest('form[data-confirmar]');
    if (form && !window.confirm(form.dataset.confirmar)) e.preventDefault();
  });

  /* Menu de ações: <button data-menu-botao aria-controls="menu-x"> + <div role="menu" id="menu-x" hidden>.
     O MESMO menu abre pelo botão (clique, Enter/Espaço, setas) e pelo botão direito em qualquer lugar da linha
     (<tr>) que tem um botão desses; no resto da página o botão direito continua normal. Delegação no documento:
     vale também para linhas filtradas pela busca. Só um menu aberto por vez; fecha ao clicar fora, Esc, rolar,
     redimensionar ou escolher uma opção. As opções são os links/formulários de sempre (CSRF e data-confirmar). */
  (() => {
    let aberto = null, botao = null, rolagemAoAbrir = null;
    const itens = menu => $$('[role=menuitem]', menu);
    const rolagem = () => window.scrollX + ',' + window.scrollY;

    const fechar = () => {
      if (!aberto) return;
      const tinhaFoco = aberto.contains(document.activeElement);
      aberto.hidden = true;
      botao.setAttribute('aria-expanded', 'false');
      if (tinhaFoco) botao.focus({ preventScroll: true });
      aberto = botao = null;
    };

    // Junto do ponto (botão direito) ou do botão; perto da borda abre para o outro lado e nunca sai da tela.
    const posicionar = (menu, ponto, ancora) => {
      const m = 8, vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight;
      const { width: w, height: h } = menu.getBoundingClientRect();
      let x, y;
      if (ponto) {
        x = ponto.x + w > vw - m ? ponto.x - w : ponto.x;
        y = ponto.y + h > vh - m ? ponto.y - h : ponto.y;
      } else {
        const r = ancora.getBoundingClientRect();
        x = r.right - w;
        y = r.bottom + 4 + h > vh - m ? r.top - 4 - h : r.bottom + 4;
      }
      menu.style.left = Math.max(m, Math.min(x, vw - w - m)) + 'px';
      menu.style.top = Math.max(m, Math.min(y, vh - h - m)) + 'px';
    };

    const abrir = (novoBotao, ponto, focarUltimo) => {
      const menu = document.getElementById(novoBotao.getAttribute('aria-controls'));
      if (!menu) return;
      fechar();
      aberto = menu; botao = novoBotao; rolagemAoAbrir = rolagem();
      menu.hidden = false;
      botao.setAttribute('aria-expanded', 'true');
      posicionar(menu, ponto, botao);
      const lista = itens(menu);
      lista[focarUltimo ? lista.length - 1 : 0]?.focus({ preventScroll: true });
    };

    document.addEventListener('click', e => {
      const b = e.target.closest('[data-menu-botao]');
      if (b) { if (b === botao) fechar(); else abrir(b); return; }
      // Escolheu uma opção: fecha antes do link/envio seguir (a confirmação aparece já sem o menu)
      if (aberto && aberto.contains(e.target) && e.target.closest('[role=menuitem]')) fechar();
    });

    document.addEventListener('pointerdown', e => {
      if (aberto && !aberto.contains(e.target) && !botao.contains(e.target)) fechar();
    }, true);

    document.addEventListener('contextmenu', e => {
      if (e.target.closest('[role=menu]')) { e.preventDefault(); return; }
      const linha = e.target.closest('tr');
      const b = linha && $('[data-menu-botao]', linha);
      if (!b) return;
      e.preventDefault();
      // Tecla "menu"/Shift+F10 não traz posição do mouse: abre junto do ⋮
      const peloTeclado = e.clientX === 0 && e.clientY === 0;
      abrir(b, peloTeclado ? null : { x: e.clientX, y: e.clientY });
    });

    document.addEventListener('keydown', e => {
      const b = e.target.closest && e.target.closest('[data-menu-botao]');
      if (b && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
        e.preventDefault(); abrir(b, null, e.key === 'ArrowUp'); return;
      }
      if (!aberto) return;
      const lista = itens(aberto), i = lista.indexOf(document.activeElement), n = lista.length;
      const ir = j => { e.preventDefault(); lista[(j + n) % n].focus(); };
      if (e.key === 'Escape') { e.preventDefault(); botao.focus({ preventScroll: true }); fechar(); }
      else if (e.key === 'ArrowDown') ir(i + 1);
      else if (e.key === 'ArrowUp') ir(i < 0 ? n - 1 : i - 1);
      else if (e.key === 'Home') ir(0);
      else if (e.key === 'End') ir(n - 1);
      else if (e.key === 'Tab') fechar();
      else if (e.key === ' ' && lista[i]?.tagName === 'A') { e.preventDefault(); lista[i].click(); }
    });

    // O evento de rolagem chega no quadro seguinte: uma rolagem feita ANTES de abrir (roda do mouse, inércia
    // no celular) não pode fechar o menu recém-aberto. Na página, só fecha se ela mudou de posição depois de abrir.
    window.addEventListener('scroll', e => {
      if (!aberto || aberto.contains(e.target)) return;
      if (e.target === document && rolagem() === rolagemAoAbrir) return;
      fechar();
    }, { capture: true, passive: true });
    window.addEventListener('resize', fechar);
  })();

  /* Perfil: "Editar" troca o bloco (data-bloco-ver) pelo formulário dele (data-bloco-editar), ali mesmo.
     Sem JavaScript o botão é um link para o formulário de sempre. "Cancelar" (data-cancelar) desfaz. */
  const bloco = (tipo, nome) => $('[data-bloco-' + tipo + '="' + nome + '"]');
  const alternarBloco = (nome, editando) => {
    const ver = bloco('ver', nome), editar = bloco('editar', nome);
    if (!editar) return false;
    if (ver) ver.hidden = editando;
    editar.hidden = !editando;
    $$('[data-editar="' + nome + '"]').forEach(b => { b.hidden = editando; });
    if (editando) $('input:not([type=hidden]), select, button', editar)?.focus();
    return true;
  };
  $$('[data-editar]').forEach(b => b.addEventListener('click', e => {
    if (alternarBloco(b.dataset.editar, true)) e.preventDefault();
  }));
  $$('[data-cancelar]').forEach(b => b.addEventListener('click', () => {
    const nome = b.dataset.cancelar, editar = bloco('editar', nome);
    if (editar && editar.tagName === 'FORM') editar.reset();
    alternarBloco(nome, false);
    $('[data-editar="' + nome + '"]')?.focus();
  }));

  /* Envia o formulário ao mudar o campo: <select data-auto-enviar> */
  $$('[data-auto-enviar]').forEach(campo => campo.addEventListener('change', () => campo.form.requestSubmit()));

  /* Ir para uma página escolhida num select: <form data-navegar="/horarios/"> */
  $$('form[data-navegar]').forEach(form => form.addEventListener('submit', e => {
    e.preventDefault();
    const valor = form.querySelector('select').value;
    if (/^\d+$/.test(valor)) window.location.href = form.dataset.navegar + valor;
  }));

  /* Barras dos gráficos: <span data-largura="75"> (largura via JS, sem style inline) */
  $$('[data-largura]').forEach(el => { el.style.width = Math.max(0, Math.min(100, +el.dataset.largura || 0)) + '%'; });

  /* Busca + filtro por status em tabelas: <input data-busca="#tabela"> */
  $$('input[data-busca]').forEach(busca => {
    const tabela = $(busca.dataset.busca);
    if (!tabela) return;
    const linhas = $$('tbody tr', tabela);
    const aviso = $(busca.dataset.semResultado || '#sem-resultado');
    const chips = $$('[data-filtro-status]');
    let status = '';
    const aplicar = () => {
      const termo = normal(busca.value.trim());
      let visiveis = 0;
      linhas.forEach(tr => {
        const texto = normal(tr.dataset.busca || tr.cells[0].textContent);
        const mostra = (!status || tr.dataset.status === status) && (!termo || texto.includes(termo));
        tr.hidden = !mostra; visiveis += mostra;
      });
      if (aviso) aviso.hidden = visiveis > 0;
    };
    chips.forEach(chip => chip.addEventListener('click', () => {
      chips.forEach(c => { c.classList.toggle('ativo', c === chip); c.setAttribute('aria-pressed', c === chip); });
      status = chip.dataset.filtroStatus; aplicar();
    }));
    busca.addEventListener('input', aplicar);
  });

  /* Horários: destaca a coluna de hoje (segunda = 0 ... sexta = 4) */
  const tabelaHorarios = $('.tabela-horarios');
  if (tabelaHorarios) {
    const dias = $$('thead th.dia-col', tabelaHorarios).map(th => th.textContent.trim());
    const hoje = (new Date().getDay() + 6) % 7;
    if (hoje < dias.length) {
      $$('.dia-col[data-dia="' + hoje + '"]', tabelaHorarios).forEach(c => c.classList.add('hoje'));
      const rotulo = $('#hoje-rotulo');
      if (rotulo) rotulo.textContent = 'Hoje: ' + dias[hoje];
    }
  }

  /* Formulário de férias: total de dias (contando o primeiro e o último) e aviso se passar do saldo.
     O aviso não impede salvar; o servidor mostra o mesmo aviso depois (rotas/ferias.py). */
  const ini = $('#inicio'), fim = $('#fim'), totalDias = $('#total-dias'), statusFerias = $('#status');
  if (ini && fim && totalDias) {
    const disponivel = totalDias.dataset.disponivel === undefined ? null : Number(totalDias.dataset.disponivel);
    const agendadas = (totalDias.dataset.agendadas || '').split('|');
    const atualizar = () => {
      totalDias.classList.remove('saldo-negativo');
      if (!ini.value || !fim.value) { totalDias.textContent = ''; return; }
      const d = Math.round((new Date(fim.value) - new Date(ini.value)) / 86400000) + 1;
      if (d < 2) { totalDias.textContent = 'O fim precisa ser depois do início.'; return; }
      let texto = d + ' dias';
      if (disponivel !== null && statusFerias && agendadas.includes(statusFerias.value) && d > disponivel) {
        texto += ' · Atenção: passa do disponível para agendar (' + disponivel + ' dias). Dá para salvar mesmo assim.';
        totalDias.classList.add('saldo-negativo');
      }
      totalDias.textContent = texto;
    };
    [ini, fim, statusFerias].forEach(c => c?.addEventListener('input', atualizar)); atualizar();
  }

  /* Formulário de horário: horas por dia (com a regra do almoço), carga semanal, limpar dia e copiar segunda.
     Só mostra a conta; quem valida de verdade é o servidor (regras_horario.py). */
  const grade = $('.tabela-semana');
  if (grade && grade.closest('form').dataset.modo !== 'ajuste') {  // na tela de ajuste, quem calcula é o servidor
    const form = grade.closest('form');
    const desconta = form.dataset.desconta === '1', vinculo = form.dataset.vinculo;
    const almoco = +form.dataset.almoco, meio = +form.dataset.meioPeriodo;
    const campos = ['entrada', 'saida', 'almoco_inicio', 'almoco_fim'];
    const n = $$('input[name^="entrada_"]', grade).length;
    const campo = (tipo, i) => $('[name=' + tipo + '_' + i + ']', grade);
    const minutos = v => { const [h, m] = v.split(':').map(Number); return h * 60 + m; };
    const fmt = m => Math.floor(m / 60) + 'h ' + String(m % 60).padStart(2, '0') + 'min';
    // Horas do dia e a mensagem que vai embaixo da linha daquele dia ('' = sem problema).
    const calcular = i => {
      const e = campo('entrada', i).value, s = campo('saida', i).value;
      const ai = campo('almoco_inicio', i).value, af = campo('almoco_fim', i).value;
      if (!e && !s) return { horas: 0, erro: ai || af ? 'Sem expediente não pode ter almoço.' : '' };
      if (!e || !s) return { horas: 0, erro: 'Informe a entrada e a saída.' };
      if (minutos(s) <= minutos(e)) return { horas: 0, erro: 'A saída precisa ser depois da entrada.' };
      let d = minutos(s) - minutos(e);
      const exigido = !vinculo ? 0 : vinculo === 'Estágio' ? (d > meio ? almoco : 0) : almoco;
      const temAlmoco = !!(ai && af && minutos(af) > minutos(ai));
      if (desconta) d -= temAlmoco ? minutos(af) - minutos(ai) : exigido;
      let erro = '';
      if (!vinculo) erro = '';  // cargo fora da lista: o aviso do topo já explica
      else if (!!ai !== !!af) erro = 'Informe o início e o fim do almoço.';
      else if (exigido && !temAlmoco) erro = 'Almoço não informado (' + exigido + ' min).';
      else if (!exigido && (ai || af)) erro = 'Estagiário com até ' + meio / 60 + 'h no dia não tem almoço.';
      else if (temAlmoco && minutos(af) - minutos(ai) !== exigido) erro = 'O almoço deve ter exatamente ' + exigido + ' min.';
      return { horas: Math.max(d, 0), erro };
    };
    const atualizar = () => {
      let total = 0;
      for (let i = 0; i < n; i++) {
        const r = calcular(i), aviso = $('#erro-dia-' + i);
        total += r.horas;
        $('#duracao-' + i).textContent = r.horas ? fmt(r.horas) : '—';
        if (!aviso.dataset.servidor) aviso.textContent = r.erro;  // erro do servidor fica até mexer no dia
      }
      const t = $('#total-semana'); if (t) t.textContent = 'Total na semana: ' + fmt(total);
    };
    const mexeu = i => { delete $('#erro-dia-' + i).dataset.servidor; };
    $$('input[type=time]', grade).forEach(c => c.addEventListener('input', () => { mexeu(c.dataset.dia); atualizar(); }));
    $$('[data-limpar]').forEach(b => b.addEventListener('click', () => {
      campos.forEach(c => { campo(c, b.dataset.limpar).value = ''; }); mexeu(b.dataset.limpar); atualizar();
    }));
    $('#copiar-segunda')?.addEventListener('click', () => {
      for (let i = 1; i < n; i++) { campos.forEach(c => { campo(c, i).value = campo(c, 0).value; }); mexeu(i); }
      atualizar();
    });
    atualizar();
  }

  /* Copiar senha temporária: <button data-copiar="#senha-temporaria"> */
  $$('[data-copiar]').forEach(botao => botao.addEventListener('click', async () => {
    const alvo = $(botao.dataset.copiar);
    if (!alvo) return;
    try {
      await navigator.clipboard.writeText(alvo.textContent.trim());
      botao.textContent = 'Copiada!';
    } catch (_) {
      const faixa = document.createRange(); faixa.selectNodeContents(alvo);
      const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(faixa);
      botao.textContent = 'Selecionada: use Ctrl+C';
    }
  }));

  /* ---------- Ajustar horário (templates/ajustes.html) ----------
     Regras deste trecho (foi aqui que a versão anterior quebrava):
     - Um objeto de estado (st). A tela é sempre atualizada por desenhar(), a partir dele.
     - A estrutura fixa está no HTML; desenhar() só mostra/esconde partes e preenche as listas.
       As listas só são recriadas quando os dados delas mudam (assim o foco não se perde).
     - Um listener de clique e um de digitação no contêiner (delegação): botões recriados continuam valendo.
     - Cada requisição tem um número por canal; respostas antigas são ignoradas. Enquanto carrega, o conteúdo
       anterior fica na tela; se falhar, aparece uma mensagem e nada some.
     - Voltar/Continuar só mudam o passo. Mudar o "De/Para" limpa, de forma explícita, o que dependia dele.
       Trocar funcionário ou semana recarrega a página (o fluxo recomeça do zero).
     As contas e as regras ficam no servidor (regras_ajuste.py). */
  const raiz = $('#ajustar');
  if (raiz) {
    const cfg = {
      fid: Number(raiz.dataset.fid), nome: raiz.dataset.nome, segunda: raiz.dataset.segunda, csrf: raiz.dataset.csrf,
      urlSimular: raiz.dataset.urlSimular, urlOpcoes: raiz.dataset.urlOpcoes, urlSalvar: raiz.dataset.urlSalvar,
      oficial: JSON.parse(raiz.dataset.semana),
    };
    const N = 5;
    const st = {
      opcao: null, carregando: 0, erroRede: '',
      horario: { mudados: [], sim: null, simChave: '', erros: [], motivo: '', enviando: false },
      colega: { passo: 1, dia: null, de: null, modoPara: 'sair', paraInicio: '', paraFim: '',
                colegas: null, chaveColegas: '', buscando: false, erroBusca: false, colegaId: null, compChave: null,
                sim: null, simChave: '', erros: [], motivo: '', enviando: false },
    };
    const seq = { horario: 0, troca: 0, opcoes: 0, envio: 0 };
    const controles = {};  // a requisição em andamento de cada canal (cancelada quando outra mais nova começa)
    const invalidar = canal => { seq[canal]++; if (controles[canal]) controles[canal].abort(); };

    // ----- utilitários -----
    const el = (tag, attrs = {}, ...filhos) => {
      const e = document.createElement(tag);
      Object.entries(attrs).forEach(([k, v]) => {
        if (v === false || v == null) return;
        if (k === 'class') e.className = v;
        else if (k === 'text') e.textContent = v;
        else if (k.startsWith('data-') || k.startsWith('aria-') || k === 'type' || k === 'disabled') e.setAttribute(k, v === true ? '' : v);
        else e[k] = v;
      });
      filhos.flat().forEach(f => { if (f != null) e.append(f); });
      return e;
    };
    const q = (sel, base = raiz) => base.querySelector(sel);
    const somarDias = (iso, n) => { const d = new Date(iso + 'T12:00:00'); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
    const datas = [...Array(N).keys()].map(i => somarDias(cfg.segunda, i));
    const horasTxt = m => Math.floor(m / 60) + 'h' + (m % 60 ? String(m % 60).padStart(2, '0') : '');
    const turnoTxt = t => t.inicio + '–' + t.fim + (t.almoco_inicio ? ' (almoço ' + t.almoco_inicio + '–' + t.almoco_fim + ')' : '');
    const semanaDe = (r, f) => { const x = r && r.funcionarios && r.funcionarios.find(y => y.id === f); return x && x.semanas.find(s => s.segunda === cfg.segunda); };
    const mostrar = (alvo, sim) => { if (alvo) alvo.hidden = !sim; };
    // Recria a lista só quando a chave dos dados muda; depois só marca o item escolhido.
    function lista(container, chave, montar, escolhido) {
      if (container.dataset.chave !== chave) { container.replaceChildren(...montar()); container.dataset.chave = chave; }
      container.querySelectorAll('[data-valor]').forEach(b => {
        const ativo = b.dataset.valor === escolhido;
        b.classList.toggle('ativa', ativo);
        b.setAttribute('aria-pressed', String(ativo));
      });
    }

    // Uma requisição JSON. Devolve undefined se a resposta ficou velha (outra mais nova foi pedida no mesmo canal),
    // null se falhou, ou os dados.
    async function pedir(url, corpo, canal) {
      invalidar(canal);
      const n = seq[canal], controle = new AbortController();
      controles[canal] = controle;
      st.carregando++;
      desenhar();
      let dados = null;
      try {
        const resp = await fetch(url, { method: 'POST', body: JSON.stringify(corpo), signal: controle.signal,
          headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cfg.csrf } });
        if ((resp.headers.get('content-type') || '').includes('json')) dados = await resp.json();
      } catch (e) { dados = null; }  // falha de rede ou cancelada (a cancelada é tratada como velha abaixo)
      st.carregando--;
      if (controles[canal] === controle) controles[canal] = null;
      if (n !== seq[canal]) { desenhar(); return undefined; }
      st.erroRede = dados ? '' : 'Não deu para falar com o servidor. Confira a conexão; se continuar, recarregue a página.';
      desenhar();
      return dados;
    }

    // ===== Opção 1: Trocar horário =====
    const form = $('#form-ajuste');
    const campo = (c, i) => form.querySelector('[name="' + c + '_' + i + '"]');
    const lerDia = i => ({ inicio: campo('entrada', i).value, fim: campo('saida', i).value,
                           almoco_inicio: campo('almoco_inicio', i).value, almoco_fim: campo('almoco_fim', i).value });
    const original = [...Array(N).keys()].map(i => JSON.stringify(lerDia(i)));
    function lerMudancas() {
      return [...Array(N).keys()].filter(i => JSON.stringify(lerDia(i)) !== original[i]).map(i => {
        const t = lerDia(i), vazio = !t.inicio && !t.fim && !t.almoco_inicio && !t.almoco_fim;
        return { funcionario_id: cfg.fid, data: datas[i], turnos: vazio ? [] : [t] };
      });
    }
    let esperaHorario = null;
    function aoMudarHorario() {
      st.horario.mudados = lerMudancas();
      desenhar();
      clearTimeout(esperaHorario);
      esperaHorario = setTimeout(simularHorario, 250);
    }
    async function simularHorario() {
      const h = st.horario, dias = h.mudados, chave = JSON.stringify(dias);
      if (!dias.length) { invalidar('horario'); h.sim = null; h.simChave = ''; h.erros = []; desenhar(); return; }
      const r = await pedir(cfg.urlSimular, { tipo: 'TROCAR_HORARIO', semana: cfg.segunda, dias, mostrar: [cfg.fid] }, 'horario');
      if (r === undefined || !r) return;  // velha: ignora; falhou: mantém o que estava (a mensagem já aparece)
      h.sim = r; h.simChave = chave; h.erros = r.erros || [];
      desenhar();
    }
    const horarioPronto = () => {
      const h = st.horario;
      return h.mudados.length > 0 && h.sim && h.simChave === JSON.stringify(h.mudados) && h.sim.ok;
    };
    function desenharHorario() {
      const h = st.horario, atualizado = h.sim && h.simChave === JSON.stringify(h.mudados);
      const semana = (atualizado && semanaDe(h.sim, cfg.fid)) || null;
      for (let i = 0; i < N; i++) {
        const corpo = form.querySelector('tbody.dia[data-dia="' + i + '"]');
        const mudou = h.mudados.some(x => x.data === datas[i]);
        const dia = semana ? semana.dias[i] : null, base = cfg.oficial.dias[i];
        corpo.classList.toggle('mudou', mudou);
        corpo.classList.toggle('problema', !!(mudou && dia && dia.choque));
        const horas = mudou ? (dia ? (dia.turnos.length ? dia.horas : '—') : '…') : (base.turnos.length ? base.horas : '—');
        $('#duracao-' + i, form).textContent = horas;
        $('#erro-dia-' + i, form).textContent = mudou && dia && dia.choque ? dia.choque : '';
      }
      const total = $('#total-semana', form);
      if (total) total.textContent = 'Total na semana: ' + horasTxt((semana || cfg.oficial).total);
      const erros = q('[data-erros="horario"]');
      const lista_ = h.mudados.length ? h.erros : [];
      erros.replaceChildren(...lista_.map(t => el('li', { text: t })));
      erros.hidden = !lista_.length;
      const motivo = h.motivo.trim(), pronto = horarioPronto();
      q('[data-acao="enviar"][data-valor="horario"]').disabled = !(pronto && motivo && !h.enviando);
      q('[data-falta="horario"]').textContent = !h.mudados.length ? 'Mude o horário de algum dia.'
        : !atualizado ? (st.carregando ? 'Calculando…' : 'Não deu para calcular. Mude um horário para tentar de novo.')
        : !h.sim.ok ? 'Corrija o que está em vermelho.' : !motivo ? 'Escreva o motivo.' : '';
    }

    // ===== Opção 2: Trocar com colega =====
    const paraAtual = () => {
      const c = st.colega;
      return c.modoPara === 'horario' && c.paraInicio && c.paraFim && c.paraFim > c.paraInicio
        ? { inicio: c.paraInicio, fim: c.paraFim } : null;
    };
    const chaveBusca = () => JSON.stringify([st.colega.de, paraAtual()]);
    const colegaEscolhido = () => (st.colega.colegas || []).find(x => x.id === st.colega.colegaId) || null;
    const chaveComp = o => o.data + '|' + o.inicio + '|' + o.fim;
    const compEscolhida = () => { const x = colegaEscolhido(); return x && x.compensacoes.find(o => chaveComp(o) === st.colega.compChave) || null; };
    const escolhaFinal = () => { const x = colegaEscolhido(); return x && x.fecha_no_dia ? x : compEscolhida(); };
    const chavePrevia = () => { const e = escolhaFinal(); return e ? JSON.stringify([st.colega.colegaId, e.dias]) : ''; };
    const previaValida = () => !!st.colega.sim && st.colega.simChave === chavePrevia() && chavePrevia() !== '';

    function limparDepoisDoPasso1() {  // mudou o De ou o Para: o que dependia deles deixa de valer
      const c = st.colega;
      invalidar('opcoes'); invalidar('troca');
      Object.assign(c, { colegas: null, chaveColegas: '', buscando: false, erroBusca: false, colegaId: null,
                         compChave: null, sim: null, simChave: '', erros: [] });
    }
    async function buscarColegas() {
      const c = st.colega, chave = chaveBusca();
      c.buscando = true; c.erroBusca = false;
      const r = await pedir(cfg.urlOpcoes, { funcionario_id: cfg.fid, de: c.de, para: paraAtual() }, 'opcoes');
      if (r === undefined) return;
      c.buscando = false;
      if (!r || !Array.isArray(r.colegas)) { c.erroBusca = true; desenhar(); return; }
      c.colegas = r.colegas; c.chaveColegas = chave;
      desenhar();
    }
    async function atualizarPrevia() {
      const c = st.colega, e = escolhaFinal(), chave = chavePrevia();
      if (!e) { invalidar('troca'); c.sim = null; c.simChave = ''; desenhar(); return; }
      const r = await pedir(cfg.urlSimular, { tipo: 'TROCA_COLEGA', semana: cfg.segunda, dias: e.dias,
                                              mostrar: [cfg.fid, c.colegaId] }, 'troca');
      if (r === undefined || !r) return;
      c.sim = r; c.simChave = chave; c.erros = r.erros || [];
      desenhar();
    }
    const podeContinuar = () => {
      const c = st.colega;
      return { 1: !!c.de && (c.modoPara === 'sair' || !!paraAtual()), 2: !!colegaEscolhido(), 3: !!compEscolhida(), 4: false }[c.passo];
    };
    const passoAlcancavel = n => {  // passos já feitos (o 3 não existe quando a troca fecha no mesmo dia)
      const x = colegaEscolhido();
      return n < st.colega.passo && !(n === 3 && x && x.fecha_no_dia);
    };
    function continuar() {
      const c = st.colega;
      if (!podeContinuar()) return;
      if (c.passo === 1) { c.passo = 2; if (c.chaveColegas !== chaveBusca()) buscarColegas(); }
      else if (c.passo === 2) c.passo = colegaEscolhido().fecha_no_dia ? 4 : 3;
      else if (c.passo === 3) c.passo = 4;
      desenhar();
    }
    function voltar() {
      const c = st.colega, x = colegaEscolhido();
      c.passo = c.passo === 4 ? (x && x.fecha_no_dia ? 2 : 3) : Math.max(1, c.passo - 1);
      desenhar();
    }

    function desenharColega() {
      const c = st.colega, sec = q('[data-secao="colega"]');
      // Barra de passos
      const x = colegaEscolhido();
      sec.querySelectorAll('[data-acao="ir-passo"]').forEach(b => {
        const n = Number(b.dataset.valor), pulado = n === 3 && x && x.fecha_no_dia && c.passo === 4;
        b.parentElement.className = n === c.passo ? 'atual' : pulado ? 'pulado' : n < c.passo ? 'feito' : '';
        b.disabled = !passoAlcancavel(n);
        if (n === c.passo) b.setAttribute('aria-current', 'step'); else b.removeAttribute('aria-current');
      });
      sec.querySelectorAll('.passo').forEach(p => { p.hidden = Number(p.dataset.passo) !== c.passo; });

      // Passo 1
      lista(q('[data-lista="dias"]', sec), 'dias', () => cfg.oficial.dias.map(d =>
        el('button', { type: 'button', class: 'escolha', 'data-acao': 'dia', 'data-valor': d.data, text: d.rotulo,
                       disabled: !d.turnos.length, title: d.turnos.length ? '' : 'Folga' })), c.dia || '');
      const dia = cfg.oficial.dias.find(d => d.data === c.dia);
      mostrar(q('[data-mostrar="de"]', sec), !!dia);
      lista(q('[data-lista="de"]', sec), 'de|' + (c.dia || ''), () => (dia ? dia.turnos : []).map(t =>
        el('button', { type: 'button', class: 'escolha', 'data-acao': 'de', 'data-valor': t.inicio + '|' + t.fim, text: turnoTxt(t) })),
        c.de ? c.de.inicio + '|' + c.de.fim : '');
      mostrar(q('[data-mostrar="para"]', sec), !!c.de);
      sec.querySelectorAll('[name="modo-para"]').forEach(r => { r.checked = r.value === c.modoPara; });
      mostrar(q('[data-mostrar="para-horario"]', sec), c.modoPara === 'horario');
      ['inicio', 'fim'].forEach(k => {
        const campoPara = q('[data-para="' + k + '"]', sec), valor = k === 'inicio' ? c.paraInicio : c.paraFim;
        if (document.activeElement !== campoPara && campoPara.value !== valor) campoPara.value = valor;
      });
      const dePara = q('[data-de-para]', sec);
      mostrar(dePara, !!c.de);
      if (c.de) {
        const rot = cfg.oficial.dias.find(d => d.data === c.de.data).rotulo, p = paraAtual();
        dePara.textContent = 'De: ' + rot + ' ' + c.de.inicio + '–' + c.de.fim + ' → ' + (c.modoPara === 'sair' ? 'um colega cobre'
          : p ? 'Para: ' + rot + ' ' + p.inicio + '–' + p.fim : 'Para: escolha o horário');
      }

      // Passo 2
      const estado = q('[data-estado="colegas"]', sec), atualColegas = c.chaveColegas === chaveBusca();
      if (c.buscando) estado.textContent = 'Procurando colegas…';
      else if (c.erroBusca) {
        estado.replaceChildren('Não deu para buscar os colegas. ',
          el('button', { type: 'button', class: 'link', 'data-acao': 'buscar-colegas', text: 'Tentar de novo' }));
      } else if (atualColegas && !c.colegas.length) estado.textContent = 'Ninguém pode fazer essa troca. Volte e escolha outro horário.';
      else estado.textContent = '';
      const rotDe = c.de ? cfg.oficial.dias.find(d => d.data === c.de.data).rotulo : '';
      lista(q('[data-lista="colegas"]', sec), atualColegas ? c.chaveColegas : 'vazio', () => (atualColegas ? c.colegas : []).map(o =>
        el('button', { type: 'button', class: 'cartao-escolha', 'data-acao': 'colega', 'data-valor': String(o.id) },
          el('strong', { text: o.nome }), el('span', { class: 'dica', text: o.setor || '' }),
          el('span', { text: rotDe + ': ' + (o.turnos.map(turnoTxt).join(', ') || 'folga') }))),
        c.colegaId == null ? '' : String(c.colegaId));

      // Passo 3
      lista(q('[data-lista="compensacoes"]', sec), 'comp|' + (c.colegaId ?? '') + '|' + c.chaveColegas, () => (x ? x.compensacoes : []).map(o =>
        el('button', { type: 'button', class: 'cartao-escolha', 'data-acao': 'comp', 'data-valor': chaveComp(o) },
          el('strong', { text: o.texto }), el('span', { class: 'dica', text: 'horário de ' + x.nome }))), c.compChave || '');

      // Passo 4
      const final = escolhaFinal();
      q('[data-resumo]', sec).textContent = final ? final.resumo : '';
      const erros = q('[data-erros="colega"]', sec);
      erros.replaceChildren(...c.erros.map(t => el('li', { text: t })));
      erros.hidden = !(c.passo === 4 && c.erros.length);

      // Grades (passos 2 a 4, quando há uma troca escolhida)
      const grades = q('[data-grades]', sec), temPrevia = c.passo >= 2 && !!final;
      if (temPrevia && previaValida()) {
        if (grades.dataset.chave !== c.simChave) {
          const minha = semanaDe(c.sim, cfg.fid), dele = semanaDe(c.sim, c.colegaId);
          grades.replaceChildren(semanaCartoes(minha, cfg.nome), semanaCartoes(dele, x.nome));
          grades.dataset.chave = c.simChave;
        }
        grades.hidden = false;
      } else if (!temPrevia) grades.hidden = true;  // carregando: as grades anteriores ficam até chegar a nova

      // Navegação
      q('[data-acao="voltar"]', sec).hidden = c.passo === 1;
      q('[data-acao="continuar"]', sec).hidden = c.passo === 4;
      q('[data-acao="continuar"]', sec).disabled = !podeContinuar();
      const enviar = q('[data-acao="enviar"][data-valor="colega"]', sec), motivo = c.motivo.trim();
      enviar.hidden = c.passo !== 4;
      enviar.disabled = !(c.passo === 4 && previaValida() && c.sim.ok && motivo && !c.enviando);
      q('[data-falta="colega"]', sec).textContent = {
        1: !c.dia ? 'Escolha o dia.' : !c.de ? 'Escolha o horário.' : podeContinuar() ? '' : 'Escolha o novo horário.',
        2: c.buscando ? '' : podeContinuar() ? '' : (atualColegas && c.colegas.length ? 'Escolha um colega.' : ''),
        3: podeContinuar() ? '' : 'Escolha o horário do colega.',
        4: !previaValida() ? (st.carregando ? 'Calculando…' : 'Não deu para calcular. Volte e escolha de novo.')
          : !motivo ? 'Escreva o motivo.' : '' }[c.passo];
    }
    function semanaCartoes(semana, titulo) {
      return el('div', { class: 'semana-bloco' },
        el('h3', { class: 'semana-titulo', text: titulo }),
        el('p', { class: 'saldo-mini ' + (semana.fechada ? 'ok' : 'falta'), text: semana.texto }),
        el('div', { class: 'semana-cartoes' }, semana.dias.map(d => el('div', {
          class: 'dia-cartao ' + (d.choque ? 'problema' : d.alterado ? 'mudou' : d.origem) },
          el('span', { class: 'dia-cartao-nome', text: d.rotulo }),
          el('span', { class: 'dia-cartao-turnos' }, d.turnos.length ? d.turnos.map(t => el('span', { text: t.inicio + '–' + t.fim }))
            : el('span', { class: 'folga', text: 'Folga' })),
          el('span', { class: 'dia-cartao-horas', text: d.horas })))));
    }

    // ===== Desenho geral =====
    function semanaDaBarra() {
      if (st.opcao === 'horario' && st.horario.mudados.length && st.horario.sim) return semanaDe(st.horario.sim, cfg.fid) || cfg.oficial;
      if (st.opcao === 'colega' && previaValida()) return semanaDe(st.colega.sim, cfg.fid) || cfg.oficial;
      return cfg.oficial;
    }
    function desenhar() {
      const semana = semanaDaBarra(), barra = q('.saldo-barra');
      q('[data-saldo-texto]').textContent = semana.texto;
      barra.classList.toggle('ok', semana.fechada);
      barra.classList.toggle('falta', !semana.fechada);
      q('[data-carregando]').hidden = st.carregando === 0;
      const erro = q('[data-erro-rede]');
      erro.textContent = st.erroRede;
      erro.hidden = !st.erroRede;
      raiz.querySelectorAll('[data-acao="opcao"]').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.valor === st.opcao)));
      q('[data-secao="horario"]').hidden = st.opcao !== 'horario';
      q('[data-secao="colega"]').hidden = st.opcao !== 'colega';
      desenharHorario();
      desenharColega();
    }

    // ===== Envio =====
    async function enviar(qual) {
      const alvo = st[qual];
      const corpo = qual === 'horario'
        ? { tipo: 'TROCAR_HORARIO', semana: cfg.segunda, motivo: alvo.motivo, dias: alvo.mudados }
        : { tipo: 'TROCA_COLEGA', semana: cfg.segunda, motivo: alvo.motivo, troca: {
            funcionario_id: cfg.fid, de: alvo.de, para: paraAtual(), colega_id: alvo.colegaId,
            compensa: compEscolhida() ? { data: compEscolhida().data, inicio: compEscolhida().inicio, fim: compEscolhida().fim } : null } };
      alvo.enviando = true;
      const r = await pedir(cfg.urlSalvar, corpo, 'envio');
      alvo.enviando = false;
      if (r && r.ok) { location.href = r.redirect; return; }
      if (r) alvo.erros = r.erros || ['Não deu para enviar o pedido.'];
      desenhar();
    }

    // ===== Eventos (delegação no contêiner) =====
    raiz.addEventListener('click', e => {
      const alvo = e.target.closest('[data-acao], [data-limpar]');
      if (!alvo || !raiz.contains(alvo) || alvo.disabled) return;
      if (alvo.dataset.limpar !== undefined) {  // ✕ do dia: folga (o dia vazio)
        ['entrada', 'saida', 'almoco_inicio', 'almoco_fim'].forEach(cp => { campo(cp, alvo.dataset.limpar).value = ''; });
        aoMudarHorario();
        return;
      }
      const c = st.colega, v = alvo.dataset.valor;
      switch (alvo.dataset.acao) {
        case 'opcao': st.opcao = v; break;
        case 'dia':
          if (c.dia !== v) {
            c.dia = v; c.de = null; limparDepoisDoPasso1();
            const d = cfg.oficial.dias.find(x => x.data === v);
            if (d && d.turnos.length === 1) c.de = { data: v, inicio: d.turnos[0].inicio, fim: d.turnos[0].fim };
          }
          break;
        case 'de': {
          const [inicio, fim] = v.split('|');
          if (!c.de || c.de.inicio !== inicio || c.de.fim !== fim) { c.de = { data: c.dia, inicio, fim }; limparDepoisDoPasso1(); }
          break;
        }
        case 'colega':
          if (c.colegaId !== Number(v)) { c.colegaId = Number(v); c.compChave = null; c.erros = []; atualizarPrevia(); }
          break;
        case 'comp':
          if (c.compChave !== v) { c.compChave = v; c.erros = []; atualizarPrevia(); }
          break;
        case 'buscar-colegas': buscarColegas(); break;
        case 'ir-passo': if (passoAlcancavel(Number(v))) c.passo = Number(v); break;
        case 'continuar': continuar(); return;
        case 'voltar': voltar(); return;
        case 'enviar': enviar(v); return;
        default: return;
      }
      desenhar();
    });
    raiz.addEventListener('input', e => {
      const t = e.target, c = st.colega;
      if (form.contains(t)) { aoMudarHorario(); return; }
      if (t.dataset.motivo) { st[t.dataset.motivo].motivo = t.value; desenhar(); return; }
      if (t.dataset.para) {
        if (t.dataset.para === 'inicio') c.paraInicio = t.value; else c.paraFim = t.value;
        limparDepoisDoPasso1();
        desenhar();
      }
    });
    raiz.addEventListener('change', e => {
      if (e.target.name !== 'modo-para' || st.colega.modoPara === e.target.value) return;
      st.colega.modoPara = e.target.value;
      limparDepoisDoPasso1();
      desenhar();
    });
    form.addEventListener('submit', e => e.preventDefault());
    desenhar();
  }

  /* Busca na lista de pedidos de ajuste (/ajustes?busca=...). Sem JavaScript, o botão "Buscar" envia o formulário.
     Com JavaScript, filtra enquanto digita (espera 300ms): traz a mesma página do servidor, troca só o bloco
     [data-pedidos-lista] e atualiza a URL. Busca nova cancela a anterior; se falhar, a lista fica como estava. */
  const formBusca = $('form[data-busca-pedidos]');
  if (formBusca) {
    const campoBusca = $('[data-busca-campo]', formBusca), limpar = $('[data-busca-limpar]', formBusca);
    const estadoBusca = $('[data-busca-estado]', formBusca);
    let esperaBusca = null, numeroBusca = 0, controleBusca = null;
    const urlDaBusca = termo => {
      const url = new URL(formBusca.getAttribute('action'), location.href);
      new FormData(formBusca).forEach((v, k) => { if (k !== 'busca') url.searchParams.set(k, v); });
      if (termo) url.searchParams.set('busca', termo);
      url.hash = '';
      return url;
    };
    async function buscarPedidos() {
      const termo = campoBusca.value.trim().replace(/\s+/g, ' '), n = ++numeroBusca, url = urlDaBusca(termo);
      if (controleBusca) controleBusca.abort();
      controleBusca = new AbortController();
      estadoBusca.textContent = 'Buscando…';
      estadoBusca.hidden = false;
      try {
        const resp = await fetch(url, { signal: controleBusca.signal, headers: { Accept: 'text/html' } });
        if (!resp.ok) throw new Error('busca');
        const nova = new DOMParser().parseFromString(await resp.text(), 'text/html').querySelector('[data-pedidos-lista]');
        if (n !== numeroBusca) return;            // chegou depois de uma busca mais nova
        if (!nova) throw new Error('busca');
        $('[data-pedidos-lista]').replaceWith(nova);
        limpar.hidden = !termo;
        history.replaceState(null, '', url.pathname + url.search + '#pedidos');
        estadoBusca.hidden = true;
      } catch (e) {
        if (n !== numeroBusca) return;            // cancelada por uma busca mais nova
        estadoBusca.textContent = 'Não deu para buscar. Tente de novo.';
      }
    }
    campoBusca.addEventListener('input', () => { clearTimeout(esperaBusca); esperaBusca = setTimeout(buscarPedidos, 300); });
    formBusca.addEventListener('submit', e => { e.preventDefault(); clearTimeout(esperaBusca); buscarPedidos(); });
    limpar.addEventListener('click', e => {
      e.preventDefault();
      campoBusca.value = '';
      clearTimeout(esperaBusca);
      buscarPedidos();
      campoBusca.focus();
    });
  }

  /* Recusar pedido de ajuste: a janela com "Motivo da recusa (opcional)". Sem JavaScript, o botão leva ao
     detalhe do pedido, que tem o mesmo formulário (esse bloco da página fica escondido quando a janela funciona). */
  const modalRecusa = $('dialog#modal-recusa');
  if (modalRecusa && typeof modalRecusa.showModal === 'function') {
    $$('[data-recusa-pagina]').forEach(b => { b.hidden = true; });
    document.addEventListener('click', e => {
      const botao = e.target.closest('[data-recusar]');
      if (botao) {
        e.preventDefault();
        $('form', modalRecusa).action = botao.dataset.recusar;
        $('[data-recusa-numero]', modalRecusa).textContent = '#' + botao.dataset.pedido;
        $('textarea', modalRecusa).value = '';
        modalRecusa.showModal();
        $('textarea', modalRecusa).focus();
      } else if (e.target.closest('[data-fechar-recusa]')) modalRecusa.close();
    });
  }
})();
