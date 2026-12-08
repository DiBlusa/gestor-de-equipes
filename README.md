# Ephen — Gerenciador de Funcionários

**Português** · [English](README.en.md)

Sistema web para equipes pequenas (até ~30 pessoas) controlarem **contratos, férias e horários**
dos funcionários num só lugar, com acesso controlado e histórico de tudo o que muda.

Desenvolvido por iniciativa própria para organizar a gestão de funcionários do setor público onde estagio.
Esta é a versão pública, com dados fictícios.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3-000000?logo=flask&logoColor=white)
![SQLite | PostgreSQL](https://img.shields.io/badge/banco-SQLite%20%7C%20PostgreSQL-4169E1)
![Testes](https://img.shields.io/badge/testes-187%20passando-2E9E5B)
![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-5B3FA8)

![Painel de consulta](docs/prints/02-painel.png)

## O problema

A gestão era feita numa planilha de "Contratos e Férias": regras que dependiam de fórmulas e de alguém
lembrar de atualizar, contratos vencendo sem ninguém perceber, férias calculadas à mão e trocas de horário
combinadas no improviso. O Ephen faz essas regras rodarem sozinhas, mostra o que precisa de atenção e deixa
várias pessoas consultarem os dados sem risco de apagar algo por engano.

## Funcionalidades

- **Funcionários e contratos:** cadastro com cargo e setor; renovação de contrato com histórico
  (Contrato 1, Renovação 1...); quem sai é desativado, não apagado; aviso dos contratos que vencem em 60 dias.
- **Perfil único:** dados e contrato, horário da semana, saldo de férias e pendências ("A fazer") numa página só,
  com edição de cada bloco ali mesmo.
- **Férias:** criadas sozinhas no fim do contrato; status automático (Aguardando até 6 meses, depois Pendente);
  opção de dividir em 15 + 15 dias; **saldo acumulado entre renovações** (15 dias a cada 6 meses completos).
- **Horários:** grade de segunda a sexta com almoço e carga semanal; regras de almoço por vínculo
  (PSS e Contratado: 1h descontada; estagiário com mais de 4h: 30 min contados como trabalhados).
- **Escala de almoço por setor:** mostra quem está atendendo em cada faixa e avisa quando o setor fica abaixo do
  mínimo; sugere as turmas automaticamente.
- **Ajuste de horário com aprovação:** "Trocar horário" (mudar dias de uma semana) e "Trocar com colega"
  (no mesmo dia ou em dois dias, com compensação), sempre mantendo a carga semanal; só estagiário e contratado,
  e a troca só entre o mesmo vínculo; estagiário com dias de 4h ou 8h; pedidos com detalhe, aprovação,
  recusa com motivo e cancelamento por quem criou; busca na lista de pedidos.
- **Painel de consulta:** indicadores, distribuição por setor e cargo, calendário de férias de 12 meses.
- **PDF** de todas as telas, **backup** do banco com um clique e **auditoria** de quem fez o quê.
- **Usuários:** administrador e visualizador; login por nome ou com Google (opcional).

## Telas

| | |
|---|---|
| ![Login](docs/prints/01-login.png) | ![Funcionários](docs/prints/03-funcionarios.png) |
| ![Perfil do funcionário](docs/prints/04-perfil.png) | ![Férias](docs/prints/05-ferias.png) |
| ![Horários](docs/prints/06-horarios.png) | ![Escala de almoço](docs/prints/07-escala-almoco.png) |
| ![Trocar horário](docs/prints/08-trocar-horario.png) | ![Trocar com colega](docs/prints/09-troca-com-colega.png) |

Detalhe de um pedido de ajuste: [docs/prints/10-pedido.png](docs/prints/10-pedido.png).

## Tecnologias

| Parte | O que usa |
|---|---|
| Back-end | Python 3.10+, Flask (Blueprints), SQL direto com parâmetros |
| Banco | SQLite (padrão) ou PostgreSQL (`DATABASE_URL`) |
| Front-end | HTML e CSS próprios (Jinja), JavaScript puro, sem framework; responsivo |
| PDF | fpdf2 |
| Segurança | argon2 (senhas), Flask-WTF (CSRF), Authlib (login com Google, opcional) |
| Testes | unittest: **187 testes** |

As regras de negócio ficam em funções puras, fáceis de testar: `regras.py` (contratos e férias),
`regras_ferias.py` (saldo), `regras_horario.py` (almoço, carga e escala) e `regras_ajuste.py` (ajuste e troca).

## Como rodar no seu computador

Precisa de Python 3.10 ou mais novo.

```bash
git clone https://github.com/DiBlusa/gestor-de-equipes.git
cd gestor-de-equipes
python3 -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### Dados de demonstração

```bash
python seed_demo.py
```

Cria, num banco novo (`dados.db`), 25 funcionários fictícios com contratos, férias, horários e pedidos de
ajuste, e duas contas de demonstração. O script não apaga nada: se o banco já tiver funcionários, ele para.

### Abrir o sistema

```bash
python app.py
```

Abra http://localhost:8080 e entre com uma das contas de demonstração:

| Conta | Login | Senha |
|---|---|---|
| Administrador | `admin.demo` | `Demo#Ephen2026` |
| Visualizador | `visualizador.demo` | `Visor#Ephen2026` |

Essas senhas são só para a demonstração local. Rodando com `python app.py` (modo de teste no PC), o app gera
uma chave temporária sozinho. Para usar de verdade, copie o `.env.exemplo` para `.env`, gere a chave e o hash
da senha do admin com `python gerar_hash.py` e veja o [guia de publicação](docs/PUBLICACAO.md).

O nome da organização que aparece no cabeçalho, no login e nos PDFs vem da variável `NOME_ORGANIZACAO`
(padrão: "Organização Exemplo").

### Testes

```bash
python -m unittest discover -s tests -v
```

## Segurança

- **Senhas** com hash argon2id, política de senha forte e bloqueio da conta por 15 minutos após 5 erros seguidos.
- **Sessão** guardada no servidor, com cookie HttpOnly, SameSite e só por HTTPS fora do PC.
- **CSRF** em todos os formulários e chamadas que gravam dados.
- **CSP** rígida (`script-src 'self'`, nenhum script inline) e cabeçalhos de segurança em todas as respostas.
- **Permissões (RBAC):** administrador e visualizador; cada rota tem o seu decorator, e uma trava impede o app
  de subir se alguma rota ficar sem proteção.
- **Validação no servidor** de tudo (o JavaScript só ajuda a tela), consultas SQL sempre com parâmetros e HTML
  escapado nos templates.
- **Auditoria** de logins, alterações e decisões, com quem, quando e de qual IP.
- Configurações sensíveis só por variáveis de ambiente; nada de segredo no código.

Mais detalhes em [docs/SEGURANCA.md](docs/SEGURANCA.md).

## Autor

**Mateus Coelho Assunção**

- GitHub: [github.com/DiBlusa](https://github.com/DiBlusa)
- LinkedIn: [linkedin.com/in/diblusa](https://www.linkedin.com/in/diblusa/)

## Licença

Distribuído sob a licença MIT. Veja [LICENSE](LICENSE).

A fonte Inter é distribuída sob a SIL Open Font License; veja [static/fonts/OFL-Inter.txt](static/fonts/OFL-Inter.txt).
