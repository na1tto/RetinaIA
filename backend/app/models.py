"""Modelo de dados (tabelas do banco).

    classes ──< predicoes >── analises

- Classe:   catálogo das 9 saídas da rede (código, nome, descrição).
- Analise:  uma imagem enviada, o modelo usado e o resultado geral (normal ou não).
- Predicao: a probabilidade de cada classe numa análise (9 linhas por análise).
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class Classe(Base):
    __tablename__ = "classes"

    codigo: Mapped[str] = mapped_column(String(10), primary_key=True)
    nome: Mapped[str] = mapped_column(String(120))
    descricao: Mapped[str] = mapped_column(Text)
    ordem: Mapped[int] = mapped_column(Integer)            # posição da saída na rede
    positivos_treino: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Analise(Base):
    __tablename__ = "analises"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    nome_arquivo: Mapped[str] = mapped_column(String(255))
    imagem_exibicao: Mapped[str] = mapped_column(String(255))   # cópia reduzida para a tela
    imagem_entrada: Mapped[str] = mapped_column(String(255))    # 224×224 exatamente como entrou na rede
    largura_original: Mapped[int] = mapped_column(Integer)
    altura_original: Mapped[int] = mapped_column(Integer)
    modelo_id: Mapped[str] = mapped_column(String(50), default="")   # "residual" ou "melhor-cnn"
    modelo_versao: Mapped[str] = mapped_column(String(50))
    tempo_inferencia_ms: Mapped[float] = mapped_column(Float)
    normal: Mapped[bool] = mapped_column(Boolean)

    predicoes: Mapped[list["Predicao"]] = relationship(
        back_populates="analise", cascade="all, delete-orphan", order_by="Predicao.id"
    )


class Predicao(Base):
    __tablename__ = "predicoes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analise_id: Mapped[int] = mapped_column(ForeignKey("analises.id", ondelete="CASCADE"), index=True)
    classe_codigo: Mapped[str] = mapped_column(ForeignKey("classes.codigo"))
    probabilidade: Mapped[float] = mapped_column(Float)
    limiar: Mapped[float] = mapped_column(Float)           # limiar usado no momento da análise
    detectada: Mapped[bool] = mapped_column(Boolean)

    analise: Mapped[Analise] = relationship(back_populates="predicoes")
    classe: Mapped[Classe] = relationship()
