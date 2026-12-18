# RetinaIA

Sistema de classificação multi-rótulo de doenças da retina com CNNs treinadas do zero no dataset RFMiD.
Trabalho final da disciplina de Inteligência Computacional (UEPA).

**Equipe:** Luiz Eduardo Pereira Sousa e Sandro Almeida de Moraes

A aplicação traz **dois modelos**, e o usuário escolhe qual usar:

| Modelo | Arquitetura | AUC média no teste (8 classes) |
|---|---|---|
| **CNN residual** (padrão) | 5 blocos residuais (y = F(x) + x, atalho 1×1), dropout 0,3 | 0,911 |
| **Melhor CNN sem atalhos** | 4 blocos Conv2D + BatchNorm, dropout 0,5 | 0,830 |

Os dois usam o recorte da retina e limiares de Youden por classe, escolhidos na validação.

---

## Como rodar

Requisitos: **Python 3.10 ou mais novo** (testado com 3.14 e TensorFlow 2.22).

```bash
cd backend
python -m venv .venv

# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
python run.py
```

Depois abra **http://localhost:8000** no navegador.

No Windows, também dá para dar dois cliques em `iniciar_windows.bat`. Ele cria o ambiente,
instala as dependências na primeira vez e abre o servidor.

A primeira instalação baixa o TensorFlow (algumas centenas de MB). Ao iniciar, o terminal
mostra uma linha `... pronto` para cada modelo carregado.

A documentação automática da API fica em **http://localhost:8000/docs**.

> **Desempenho no Windows:** o `model_service.py` desliga as operações oneDNN do TensorFlow
> (`TF_ENABLE_ONEDNN_OPTS=0`). Com elas ligadas, a rede residual levava ~11 s por imagem;
> sem elas, ~70 ms.

---

## Estrutura

```
retina-ia/
├── backend/
│   ├── app/
│   │   ├── main.py            rotas da API (FastAPI)
│   │   ├── model_service.py   carrega as CNNs, recorta a retina, prevê e gera o Grad-CAM
│   │   ├── models.py          modelo de dados (tabelas do banco)
│   │   ├── schemas.py         formato das respostas JSON
│   │   ├── database.py        conexão SQLite (SQLAlchemy)
│   │   └── config.py          caminhos e configurações
│   ├── modelos/
│   │   ├── modelo_residual.keras             CNN residual (semente 42)
│   │   ├── modelo_melhor_cnn.keras           melhor CNN sem atalhos
│   │   ├── metricas_youden_residual.csv      limiares e métricas por classe
│   │   ├── metricas_youden_melhor_cnn.csv
│   │   └── model_config.json                 classes e lista de modelos
│   ├── dados/                 criado ao rodar: banco retina_ia.db e imagens enviadas
│   ├── requirements.txt
│   └── run.py
└── frontend/
    ├── index.html             telas: Analisar, Histórico, Sobre o modelo
    ├── styles.css
    └── app.js                 chamadas à API e interface
```

---

## Como funciona

1. **Frontend:** o usuário escolhe o modelo e arrasta uma retinografia (PNG/JPG). O `app.js`
   envia a imagem para `POST /api/analises?modelo=residual`.
2. **Pré-processamento** (`model_service.py`), igual ao do treino:
   - converte para RGB;
   - **recorta a retina**: remove as bordas pretas e completa com preto até ficar quadrada, sem distorcer;
   - redimensiona para 224×224 com LANCZOS;
   - divide os pixels por 255.
3. **Inferência:** a CNN devolve 9 probabilidades independentes (uma sigmoide por classe).
   Uma classe é "detectada" quando a probabilidade passa do **limiar de Youden** daquela
   classe, lido do CSV do modelo. Se nenhuma passa, a retina é considerada normal.
4. **Banco de dados:** a análise, o modelo usado e as 9 probabilidades são salvos no SQLite.
5. **Comparar modelos:** com uma imagem na tela, trocar o modelo no seletor chama
   `POST /api/analises/{id}/reanalisar?modelo=...`. A mesma imagem original é classificada
   pelo outro modelo e vira uma nova análise no histórico.
6. **Grad-CAM:** ao clicar numa classe, o frontend pede `GET /api/analises/{id}/gradcam`.
   O backend usa o modelo daquela análise. Ele calcula o gradiente do logit da classe em
   relação ao último mapa convolucional antes do GAP (24×24 na CNN comum, 14×14 na residual),
   pondera os filtros e pinta o resultado sobre a retina recortada. O submodelo do Grad-CAM é
   montado sobre o grafo original da rede, então também funciona com os atalhos da residual.

### Modelo de dados

```
classes (catálogo)          analises                      predicoes
─────────────────           ───────────────────           ──────────────────
codigo  PK                  id  PK                        id  PK
nome                        criado_em                     analise_id     FK → analises
descricao                   nome_arquivo                  classe_codigo  FK → classes
ordem  (posição na rede)    imagem_exibicao (recortada)   probabilidade
positivos_treino            imagem_entrada (224×224)      limiar (usado na análise)
                            largura/altura_original       detectada
                            modelo_id, modelo_versao
                            tempo_inferencia_ms
                            normal
```

Cada análise tem 9 predições, uma por classe. A tabela `classes` é preenchida a partir do
`model_config.json` sempre que o servidor inicia. Métricas e limiares ficam nos CSVs de cada
modelo, porque mudam de um modelo para outro.

### API

| Método | Rota | O que faz |
|---|---|---|
| GET | `/api/saude` | status do servidor e modelos carregados |
| GET | `/api/modelos` | lista de modelos disponíveis |
| GET | `/api/modelos/{id}` | arquitetura, métricas, limiares e classes de um modelo |
| POST | `/api/analises?modelo=residual` | envia uma imagem (campo `arquivo`) e recebe a classificação |
| POST | `/api/analises/{id}/reanalisar?modelo=melhor-cnn` | classifica a mesma imagem com outro modelo |
| GET | `/api/analises` | histórico |
| GET | `/api/analises/{id}` | detalhes de uma análise |
| DELETE | `/api/analises/{id}` | remove uma análise |
| GET | `/api/analises/{id}/gradcam?classe=DR` | mapa de atenção (PNG) |

---

## Publicar no Google Cloud Run

O `Dockerfile` na raiz monta uma imagem só com tudo: API, modelos e frontend.
Testado localmente com os limites do Cloud Run: sobe em ~6 s e usa ~700 MB de memória.

**Testar o container no próprio PC** (precisa do Docker Desktop):

```powershell
docker build -t retinaia .
docker run --rm -p 8080:8080 retinaia      # abra http://localhost:8080
```

**Publicar:**

1. Crie um projeto em https://console.cloud.google.com e ative o faturamento
   (o Cloud Run tem cota gratuita; sem tráfego, com `min-instances 0`, o custo fica perto de zero).
2. Instale o Google Cloud CLI: `winget install Google.CloudSDK` e abra um terminal novo.
3. Faça login e escolha o projeto:

   ```powershell
   gcloud auth login
   gcloud config set project ID_DO_PROJETO
   gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com
   ```

4. Na pasta `retina-ia`, publique. O Cloud Build constrói a imagem a partir do Dockerfile:

   ```powershell
   gcloud run deploy retinaia --source . --region southamerica-east1 --memory 2Gi --cpu 2 --max-instances 1 --cpu-boost --allow-unauthenticated
   ```

   No fim, o comando mostra a URL pública (`https://retinaia-....run.app`).

**No dia da apresentação**, deixe uma instância sempre ligada para evitar a espera da
primeira requisição (partida a frio). Depois, volte para zero, porque instância ligada é cobrada:

```powershell
gcloud run services update retinaia --region southamerica-east1 --min-instances 1
gcloud run services update retinaia --region southamerica-east1 --min-instances 0
```

**Limitações desta publicação:**
- O banco SQLite e as imagens enviadas ficam **dentro do container**. Quando o Cloud Run
  desliga a instância (sem uso) ou publica uma nova versão, o histórico é apagado. Para uma
  demonstração isso basta. Para guardar de verdade, seria preciso trocar o SQLite por Cloud SQL
  e as imagens por Cloud Storage.
- `--max-instances 1` mantém um único container, para que o histórico não se divida entre instâncias.
- `--allow-unauthenticated` deixa a URL pública: qualquer pessoa com o link pode enviar imagens.

---

## Adicionar ou trocar um modelo

1. Copie o arquivo `.keras` para `backend/modelos/`.
2. Exporte do Colab o CSV de métricas por classe, com as colunas
   `classe,n_pos,AUC,PR_AUC,Sensibilidade,Especificidade,Precisão,F1,limiar`.
3. Acrescente uma entrada em `"modelos"` no `model_config.json`, com `id`, `nome`, `arquivo`,
   `arquivo_metricas`, `versao`, `tamanho_imagem`, `recorte_retina` e `metricas`.
   Para mudar o modelo aberto por padrão, troque `"modelo_padrao"`.
4. A lista `classes` precisa estar **na mesma ordem das saídas da rede**. O servidor recusa
   iniciar se o número de saídas não bater ou se faltar alguma classe no CSV.

---

**Aviso:** projeto acadêmico. Não é uma ferramenta de diagnóstico médico.
