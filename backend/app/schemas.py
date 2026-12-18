"""Formatos das respostas da API (Pydantic)."""
from datetime import datetime

from pydantic import BaseModel


class ClasseOut(BaseModel):
    codigo: str
    nome: str
    descricao: str
    ordem: int
    positivos_treino: int | None
    limiar: float                 # limiar deste modelo (Youden, escolhido na validação)
    auc_teste: float | None = None          # métricas deste modelo no conjunto de teste
    pr_auc: float | None = None
    sensibilidade: float | None = None
    especificidade: float | None = None
    precisao: float | None = None
    f1: float | None = None


class PredicaoOut(BaseModel):
    codigo: str
    nome: str
    probabilidade: float
    limiar: float
    detectada: bool


class AnaliseResumo(BaseModel):
    id: int
    criado_em: datetime
    nome_arquivo: str
    url_imagem: str
    modelo_id: str
    modelo_nome: str
    normal: bool
    detectadas: list[str]


class AnaliseOut(AnaliseResumo):
    largura_original: int
    altura_original: int
    modelo_versao: str
    tempo_inferencia_ms: float
    predicoes: list[PredicaoOut]


class ModeloResumo(BaseModel):
    id: str
    nome: str
    versao: str
    padrao: bool
    auc_media_8_classes_teste: float | None


class ModeloInfo(BaseModel):
    id: str
    nome: str
    versao: str
    descricao: str
    tamanho_imagem: int
    recorte_retina: bool
    dropout: float | None
    parametros: int
    camadas: list[dict]
    metricas: dict
    classes: list[ClasseOut]
