"""API do RetinaIA (FastAPI).

Rotas:
  GET    /api/saude                           status do servidor e dos modelos
  GET    /api/modelos                         modelos disponíveis
  GET    /api/modelos/{id}                    arquitetura, métricas e classes de um modelo
  POST   /api/analises?modelo=residual        envia uma imagem e recebe a classificação
  POST   /api/analises/{id}/reanalisar?modelo= classifica a mesma imagem com outro modelo
  GET    /api/analises                        histórico (mais recentes primeiro)
  GET    /api/analises/{id}                   detalhes de uma análise
  DELETE /api/analises/{id}                   remove uma análise
  GET    /api/analises/{id}/gradcam?classe=   mapa de atenção (PNG) para uma classe
  GET    /                                    frontend
"""
import io
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from . import models
from .config import (CLASSES, FRONTEND_DIR, LADO_EXIBICAO, MODELO_PADRAO, MODELOS,
                     TAMANHO_MAXIMO_UPLOAD, UPLOADS_DIR)
from .database import Base, SessionLocal, engine, get_db
from .model_service import ServicoModelo, para_tensor, preparar_imagem
from .schemas import AnaliseOut, AnaliseResumo, ClasseOut, ModeloInfo, ModeloResumo, PredicaoOut

servicos: dict[str, ServicoModelo] = {}


def migrar_banco():
    """Bancos criados pela versão anterior não têm a coluna modelo_id: acrescenta."""
    colunas = {c["name"] for c in inspect(engine).get_columns("analises")}
    if "modelo_id" not in colunas:
        with engine.begin() as con:
            con.execute(text("ALTER TABLE analises ADD COLUMN modelo_id VARCHAR(50) DEFAULT ''"))


def sincronizar_classes():
    """Garante que a tabela `classes` reflita o model_config.json."""
    with SessionLocal() as db:
        for ordem, c in enumerate(CLASSES):
            registro = db.get(models.Classe, c["codigo"]) or models.Classe(codigo=c["codigo"])
            registro.nome = c["nome"]
            registro.descricao = c["descricao"]
            registro.ordem = ordem
            registro.positivos_treino = c.get("positivos_treino")
            db.add(registro)
        db.commit()


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    Base.metadata.create_all(engine)
    migrar_banco()
    sincronizar_classes()
    for id_modelo, cfg in MODELOS.items():
        print(f"Carregando o modelo {cfg['nome']} ({cfg['arquivo']})...")
        servicos[id_modelo] = ServicoModelo(cfg)
        print(f"  {cfg['versao']} pronto ({servicos[id_modelo].total_parametros:,} parâmetros).")
    yield


app = FastAPI(title="RetinaIA", version="2.0", lifespan=ciclo_de_vida)


# ---------------------------------------------------------------------- helpers
def obter_servico(id_modelo: str | None) -> ServicoModelo:
    id_modelo = id_modelo or MODELO_PADRAO
    if id_modelo not in servicos:
        raise HTTPException(400, f"Modelo inválido. Use um destes: {', '.join(servicos)}")
    return servicos[id_modelo]


def classes_ordenadas(db: Session) -> list[models.Classe]:
    return list(db.scalars(select(models.Classe).order_by(models.Classe.ordem)))


def nome_modelo(id_modelo: str) -> str:
    return MODELOS.get(id_modelo, {}).get("nome", id_modelo or "modelo antigo")


def para_resumo(a: models.Analise) -> AnaliseResumo:
    return AnaliseResumo(
        id=a.id,
        criado_em=a.criado_em,
        nome_arquivo=a.nome_arquivo,
        url_imagem=f"/arquivos/{a.imagem_exibicao}",
        modelo_id=a.modelo_id or "",
        modelo_nome=nome_modelo(a.modelo_id),
        normal=a.normal,
        detectadas=[p.classe_codigo for p in sorted(a.predicoes, key=lambda p: -p.probabilidade) if p.detectada],
    )


def para_detalhe(a: models.Analise) -> AnaliseOut:
    resumo = para_resumo(a)
    return AnaliseOut(
        **resumo.model_dump(),
        largura_original=a.largura_original,
        altura_original=a.altura_original,
        modelo_versao=a.modelo_versao,
        tempo_inferencia_ms=a.tempo_inferencia_ms,
        predicoes=[
            PredicaoOut(codigo=p.classe_codigo, nome=p.classe.nome, probabilidade=p.probabilidade,
                        limiar=p.limiar, detectada=p.detectada)
            for p in a.predicoes
        ],
    )


def buscar_analise(db: Session, analise_id: int) -> models.Analise:
    analise = db.get(models.Analise, analise_id)
    if analise is None:
        raise HTTPException(404, "Análise não encontrada.")
    return analise


def classificar(db: Session, imagem: Image.Image, nome_arquivo: str,
                servico: ServicoModelo) -> models.Analise:
    """Pré-processa, roda a rede, guarda as imagens e grava a análise no banco."""
    largura, altura = imagem.size
    preparada = preparar_imagem(imagem, servico.recorte)        # RGB + recorte da retina
    entrada = para_tensor(preparada, servico.tamanho)            # 224×224, pixels ÷ 255
    probs, ms = servico.prever(entrada)

    # Guarda três cópias: a original (para reanalisar com outro modelo), a reduzida para a
    # tela (já recortada, para alinhar com o Grad-CAM) e a 224×224 exata que entrou na rede.
    nome_base = uuid.uuid4().hex
    imagem.convert("RGB").save(UPLOADS_DIR / f"{nome_base}_orig.png")
    exibicao = preparada.copy()
    exibicao.thumbnail((LADO_EXIBICAO, LADO_EXIBICAO), Image.LANCZOS)
    exibicao.save(UPLOADS_DIR / f"{nome_base}.jpg", quality=90)
    Image.fromarray((entrada * 255).round().astype("uint8")).save(UPLOADS_DIR / f"{nome_base}_224.png")

    predicoes = []
    for c, p in zip(classes_ordenadas(db), probs):
        limiar = servico.limiar(c.codigo)
        predicoes.append(models.Predicao(classe_codigo=c.codigo, probabilidade=float(p),
                                         limiar=limiar, detectada=bool(p >= limiar)))
    analise = models.Analise(
        nome_arquivo=nome_arquivo,
        imagem_exibicao=f"{nome_base}.jpg",
        imagem_entrada=f"{nome_base}_224.png",
        largura_original=largura,
        altura_original=altura,
        modelo_id=servico.id,
        modelo_versao=servico.versao,
        tempo_inferencia_ms=round(ms, 1),
        normal=not any(p.detectada for p in predicoes),
        predicoes=predicoes,
    )
    db.add(analise)
    db.commit()
    db.refresh(analise)
    return analise


def arquivo_original(analise: models.Analise):
    return UPLOADS_DIR / analise.imagem_exibicao.replace(".jpg", "_orig.png")


# ---------------------------------------------------------------------- rotas: modelos
@app.get("/api/saude")
def saude():
    return {
        "status": "ok",
        "modelos_carregados": list(servicos),
        "modelo_padrao": MODELO_PADRAO,
    }


@app.get("/api/modelos", response_model=list[ModeloResumo])
def listar_modelos():
    return [
        ModeloResumo(id=s.id, nome=s.config["nome"], versao=s.versao, padrao=s.id == MODELO_PADRAO,
                     auc_media_8_classes_teste=s.config["metricas"].get("auc_media_8_classes_teste"))
        for s in servicos.values()
    ]


@app.get("/api/modelos/{id_modelo}", response_model=ModeloInfo)
def info_modelo(id_modelo: str, db: Session = Depends(get_db)):
    s = obter_servico(id_modelo)
    return ModeloInfo(
        id=s.id,
        nome=s.config["nome"],
        versao=s.versao,
        descricao=s.config["descricao"],
        tamanho_imagem=s.tamanho,
        recorte_retina=s.recorte,
        dropout=s.config.get("dropout"),
        parametros=s.total_parametros,
        camadas=s.resumo_camadas(),
        metricas=s.config["metricas"],
        classes=[
            ClasseOut(codigo=c.codigo, nome=c.nome, descricao=c.descricao, ordem=c.ordem,
                      positivos_treino=c.positivos_treino, limiar=s.limiar(c.codigo),
                      **{k: v for k, v in s.por_classe.get(c.codigo, {}).items() if k != "limiar"})
            for c in classes_ordenadas(db)
        ],
    )


# ---------------------------------------------------------------------- rotas: análises
@app.post("/api/analises", response_model=AnaliseOut, status_code=201)
async def criar_analise(arquivo: UploadFile = File(...), modelo: str | None = Query(None),
                        db: Session = Depends(get_db)):
    servico = obter_servico(modelo)
    conteudo = await arquivo.read()
    if len(conteudo) > TAMANHO_MAXIMO_UPLOAD:
        raise HTTPException(413, "Arquivo maior que 15 MB.")
    try:
        imagem = Image.open(io.BytesIO(conteudo))
        imagem.load()
    except (UnidentifiedImageError, OSError):
        raise HTTPException(415, "Não foi possível ler o arquivo como imagem (use PNG ou JPG).")

    analise = classificar(db, imagem, arquivo.filename or "imagem", servico)
    return para_detalhe(analise)


@app.post("/api/analises/{analise_id}/reanalisar", response_model=AnaliseOut, status_code=201)
def reanalisar(analise_id: int, modelo: str = Query(...), db: Session = Depends(get_db)):
    servico = obter_servico(modelo)
    analise = buscar_analise(db, analise_id)
    caminho = arquivo_original(analise)
    if not caminho.exists():
        raise HTTPException(409, "A imagem original desta análise não foi guardada. Envie a imagem de novo.")
    with Image.open(caminho) as img:
        img.load()
        nova = classificar(db, img, analise.nome_arquivo, servico)
    return para_detalhe(nova)


@app.get("/api/analises", response_model=list[AnaliseResumo])
def listar_analises(limite: int = Query(50, ge=1, le=500), db: Session = Depends(get_db)):
    analises = db.scalars(
        select(models.Analise).order_by(models.Analise.criado_em.desc()).limit(limite)
    )
    return [para_resumo(a) for a in analises]


@app.get("/api/analises/{analise_id}", response_model=AnaliseOut)
def detalhar_analise(analise_id: int, db: Session = Depends(get_db)):
    return para_detalhe(buscar_analise(db, analise_id))


@app.delete("/api/analises/{analise_id}", status_code=204)
def remover_analise(analise_id: int, db: Session = Depends(get_db)):
    analise = buscar_analise(db, analise_id)
    for caminho in (UPLOADS_DIR / analise.imagem_exibicao, UPLOADS_DIR / analise.imagem_entrada,
                    arquivo_original(analise)):
        caminho.unlink(missing_ok=True)
    db.delete(analise)
    db.commit()
    return Response(status_code=204)


@app.get("/api/analises/{analise_id}/gradcam")
def gradcam(analise_id: int, classe: str, db: Session = Depends(get_db)):
    analise = buscar_analise(db, analise_id)
    if analise.modelo_id not in servicos:
        raise HTTPException(409, "O modelo usado nesta análise não está mais disponível.")
    servico = servicos[analise.modelo_id]
    codigos = [c.codigo for c in classes_ordenadas(db)]
    if classe not in codigos:
        raise HTTPException(400, f"Classe inválida. Use uma destas: {', '.join(codigos)}")

    # A imagem 224×224 salva já é exatamente a entrada da rede (recortada e redimensionada)
    entrada = para_tensor(Image.open(UPLOADS_DIR / analise.imagem_entrada), servico.tamanho)
    cam = servico.gradcam(entrada, codigos.index(classe))
    png = servico.sobrepor_gradcam(Image.open(UPLOADS_DIR / analise.imagem_exibicao), cam)
    return Response(content=png, media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400"})


# ---------------------------------------------------------------------- arquivos estáticos
app.mount("/arquivos", StaticFiles(directory=UPLOADS_DIR), name="arquivos")


@app.get("/", include_in_schema=False)
def pagina_inicial():
    return FileResponse(FRONTEND_DIR / "index.html")


app.mount("/", StaticFiles(directory=FRONTEND_DIR), name="frontend")
