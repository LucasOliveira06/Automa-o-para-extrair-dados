# Automação Justiça Aberta CNJ -> Notion

Automação em Python para consultar serventias no portal Justiça Aberta do CNJ a partir de um CSV de códigos CNS e enviar os dados extraídos para uma base do Notion.

## Estrutura

- `main.py`: execução da automação.
- `scraper.py`: navegação, chamadas Playwright e extração dos dados do CNJ.
- `notion.py`: integração com a API oficial do Notion.
- `config.py`: leitura de configurações por `.env`.
- `cns_reader.py`: leitura e normalização do CSV.
- `logging_config.py`: configuração de logs.
- `logs/`: arquivos de log da execução.
- `data/cns.csv`: CSV de entrada.

## O que foi validado no portal

A tela pública do Justiça Aberta carrega uma aplicação em `https://justicaaberta.cnj.jus.br/` e usa a API interna pública `https://justicaabertaapi.cnj.jus.br/v1/api`.

Seletores UI inspecionados e usados no modo `ui`:

- Campo CNS: `div.cns:has(label:text("CNS do Cartório")) input.cns`
- Botão pesquisar: `button.btn-form:has-text("Pesquisar")`
- Tabela desktop: `table.serp-table.table-fixed`
- Ícone da lupa na linha: `i.icon-lupa`
- Rota de detalhe: `/produtividade-serventia-extrajudicial/{cns}`

Endpoints observados nos bundles públicos da própria página:

- `POST /serventias?assignments=&page=1&perPage=20&search=`
- `GET /serventias/{cns}`
- `GET /serventias/{cns}/localizacao`
- `GET /serventias/{cns}/responsaveis`
- `GET /serventias/{cns}/dados-complementares`

## Alternativa via API interna

A interface usa endpoints internos públicos para buscar exatamente os dados necessários. Por isso o projeto vem com `SCRAPER_MODE=api` como padrão, usando `APIRequestContext` do Playwright. Vantagens:

- Menos dependência de layout, classes CSS e carregamento visual.
- Melhor desempenho para centenas ou milhares de CNS.
- Menor risco de timeout por modal, spinner ou renderização lenta.

O modo `ui` também está implementado para seguir o fluxo visual: abre o portal, preenche o CNS, aguarda a tabela, clica na lupa e depois coleta os dados pelos endpoints validados da própria tela.

## Campos extraídos

- Denominação
- Código CNS
- Nome do responsável
- Telefone principal
- E-mail
- Quantidade total de colaboradores

## Configuração

1. Crie e ative um ambiente virtual.
2. Instale as dependências:

```bash
pip install -r requirements.txt
playwright install chromium
```

3. Preencha o arquivo `.env`:

```env
NOTION_TOKEN=secret_xxx
NOTION_DATA_SOURCE_ID=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

`NOTION_DATA_SOURCE_ID` é o formato atual recomendado pela API do Notion. `NOTION_DATABASE_ID` continua aceito como fallback legado.

4. Configure a base do Notion com propriedades compatíveis:

- `Denominação`: title
- `Código CNS`: rich_text
- `Nome do responsável`: rich_text
- `Telefone principal`: phone_number ou rich_text
- `E-mail`: email ou rich_text
- `Quantidade total de colaboradores`: number

5. Coloque os CNS em `data/cns.csv`:

```csv
cns
021071
153064
```

## Execução

```bash
python main.py
```

Para forçar o fluxo visual:

```env
SCRAPER_MODE=ui
HEADLESS=false
```

## Logs e tratamento de erros

Cada execução cria um arquivo em `logs/automacao_YYYYMMDD_HHMMSS.log`. Erros por CNS são registrados e a automação continua processando os próximos códigos.
