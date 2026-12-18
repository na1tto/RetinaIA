"""Carrega as CNNs treinadas e faz a inferência.

O pré-processamento repete exatamente o do treino:
    RGB → recorte da retina (remove bordas pretas e completa até ficar quadrada)
        → redimensiona para 224×224 (LANCZOS) → pixels ÷ 255

As camadas de aumento de dados (RandomFlip, RandomRotation, ...) continuam dentro dos
arquivos .keras, mas o Keras só as ativa no treino; na previsão elas não alteram a imagem.
"""
import csv
import io
import os
import sys
import time

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")  # menos avisos do TensorFlow no terminal
# No TensorFlow para Windows, as operações oneDNN deixaram a rede residual ~150× mais lenta
# (11 s contra 70 ms por imagem). No Linux (Docker/Cloud Run) elas ficam ligadas.
# Precisa ser definido antes de importar o TensorFlow.
if sys.platform == "win32":
    os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")

import keras
import numpy as np
import tensorflow as tf
from PIL import Image

from .config import CLASSES, MODELOS_DIR


def recortar_retina(img: Image.Image, limiar: int = 15) -> Image.Image:
    """Recorta o círculo da retina (remove bordas pretas) e deixa a imagem quadrada sem distorcer.
    Mesma função usada no notebook de treino."""
    a = np.asarray(img.convert("L"))
    mascara = a > limiar
    linhas, cols = np.where(mascara.any(1))[0], np.where(mascara.any(0))[0]
    if len(linhas) == 0:
        return img
    img = img.crop((cols[0], linhas[0], cols[-1] + 1, linhas[-1] + 1))
    w, h = img.size
    lado = max(w, h)
    quadrada = Image.new("RGB", (lado, lado), (0, 0, 0))   # completa com preto, sem esticar
    quadrada.paste(img, ((lado - w) // 2, (lado - h) // 2))
    return quadrada


def preparar_imagem(imagem: Image.Image, recorte: bool) -> Image.Image:
    """Etapa geométrica do pré-processamento (RGB e, se o modelo usar, recorte da retina).
    A imagem exibida na tela passa por aqui também, para o Grad-CAM ficar alinhado."""
    img = imagem.convert("RGB")
    return recortar_retina(img) if recorte else img


def para_tensor(imagem: Image.Image, tamanho: int) -> np.ndarray:
    """Imagem já preparada → array (tamanho, tamanho, 3) em float32, valores de 0 a 1."""
    img = imagem.convert("RGB").resize((tamanho, tamanho), Image.LANCZOS)
    return np.asarray(img, dtype=np.float32) / 255.0


def _colormap_jet(valores: np.ndarray) -> np.ndarray:
    """Converte valores 0–1 em cores (azul → verde → amarelo → vermelho), formato uint8 RGB."""
    v = np.clip(valores, 0, 1)
    r = np.clip(1.5 - np.abs(4 * v - 3), 0, 1)
    g = np.clip(1.5 - np.abs(4 * v - 2), 0, 1)
    b = np.clip(1.5 - np.abs(4 * v - 1), 0, 1)
    return (np.stack([r, g, b], axis=-1) * 255).astype(np.uint8)


class ServicoModelo:
    """Um modelo treinado (.keras) com a sua configuração do model_config.json."""

    def __init__(self, config: dict):
        self.config = config
        self.id = config["id"]
        self.versao = config["versao"]
        self.tamanho = int(config["tamanho_imagem"])
        self.recorte = bool(config.get("recorte_retina", False))
        self.codigos = [c["codigo"] for c in CLASSES]

        self.model = keras.models.load_model(MODELOS_DIR / config["arquivo"], compile=False)

        saidas = self.model.output_shape[-1]
        if saidas != len(self.codigos):
            raise RuntimeError(
                f"O modelo '{self.id}' tem {saidas} saídas, mas model_config.json lista "
                f"{len(self.codigos)} classes."
            )

        self.por_classe = self._ler_metricas()
        self._montar_modelo_gradcam()
        # Primeira previsão "aquece" o TensorFlow (a primeira chamada é sempre mais lenta)
        self.model(np.zeros((1, self.tamanho, self.tamanho, 3), np.float32), training=False)

    def _ler_metricas(self) -> dict[str, dict]:
        """Lê o CSV de métricas por classe exportado do Colab (limiar de Youden escolhido na
        validação, AUC, precisão, sensibilidade...). Sem o arquivo, usa limiar 0,5."""
        nome = self.config.get("arquivo_metricas")
        if not nome or not (MODELOS_DIR / nome).exists():
            print(f"  Aviso: sem CSV de métricas para '{self.id}'; usando limiar 0,5.")
            return {}
        with open(MODELOS_DIR / nome, encoding="utf-8") as f:
            linhas = list(csv.DictReader(f))
        faltando = set(self.codigos) - {l["classe"] for l in linhas}
        if faltando:
            raise RuntimeError(f"{nome} não tem as classes: {', '.join(sorted(faltando))}")
        return {
            l["classe"]: {
                "limiar": float(l["limiar"]),
                "auc_teste": float(l["AUC"]),
                "pr_auc": float(l["PR_AUC"]),
                "sensibilidade": float(l["Sensibilidade"]),
                "especificidade": float(l["Especificidade"]),
                "precisao": float(l["Precisão"]),
                "f1": float(l["F1"]),
            }
            for l in linhas
        }

    def limiar(self, codigo: str) -> float:
        return self.por_classe.get(codigo, {}).get("limiar", 0.5)

    # ------------------------------------------------------------------ inferência
    def prever(self, entrada: np.ndarray) -> tuple[np.ndarray, float]:
        """Recebe (224, 224, 3) e devolve (probabilidades das 9 classes, tempo em ms)."""
        inicio = time.perf_counter()
        probs = self.model(entrada[None, ...], training=False).numpy()[0]
        ms = (time.perf_counter() - inicio) * 1000
        return probs.astype(float), ms

    # ------------------------------------------------------------------ Grad-CAM
    def _montar_modelo_gradcam(self):
        """Cria um submodelo sobre o MESMO grafo da rede, que devolve:
        - o último mapa de características antes do GlobalAveragePooling;
        - a entrada da camada Dense final (para calcular o logit antes da sigmoide).

        Usar o grafo original (em vez de reempilhar as camadas em sequência) faz funcionar
        tanto a CNN comum quanto a residual, cujos blocos têm atalhos e somas (Add).
        """
        gap = next(c for c in self.model.layers
                   if isinstance(c, keras.layers.GlobalAveragePooling2D))
        mapa = gap.input
        # Se o GAP vem logo depois de um MaxPooling, usa o mapa de antes do pooling (mais resolução)
        origem = mapa._keras_history.operation if hasattr(mapa, "_keras_history") else None
        if isinstance(origem, keras.layers.MaxPooling2D):
            mapa = origem.input

        self.camada_saida = self.model.layers[-1]  # Dense final (sigmoide)
        self.modelo_gradcam = keras.Model(self.model.inputs, [mapa, self.camada_saida.input])

    def gradcam(self, entrada: np.ndarray, indice_classe: int) -> np.ndarray:
        """Mapa de atenção (Grad-CAM) da classe pedida, normalizado entre 0 e 1."""
        kernel, bias = self.camada_saida.get_weights()
        x = tf.convert_to_tensor(entrada[None, ...])
        with tf.GradientTape() as tape:
            mapa, penultima = self.modelo_gradcam(x, training=False)
            tape.watch(mapa)
            # logit (antes da sigmoide): evita gradiente zero quando a probabilidade satura em 0 ou 1
            logit = tf.matmul(penultima, kernel[:, indice_classe:indice_classe + 1]) + bias[indice_classe]
        grads = tape.gradient(logit, mapa)[0]            # (h, w, filtros)
        pesos = tf.reduce_mean(grads, axis=(0, 1))       # importância de cada filtro
        cam = tf.nn.relu(tf.reduce_sum(mapa[0] * pesos, axis=-1)).numpy()
        if cam.max() > 0:
            cam = cam / cam.max()
        return cam

    def sobrepor_gradcam(self, imagem: Image.Image, cam: np.ndarray, alpha: float = 0.45) -> bytes:
        """Pinta o mapa de atenção sobre a imagem e devolve um PNG."""
        base = imagem.convert("RGB")
        cam_img = Image.fromarray((cam * 255).astype(np.uint8)).resize(base.size, Image.BICUBIC)
        cam_arr = np.asarray(cam_img, dtype=np.float32) / 255.0
        cores = _colormap_jet(cam_arr).astype(np.float32)
        base_arr = np.asarray(base, dtype=np.float32)
        # Regiões com pouca atenção ficam quase transparentes
        a = (alpha * np.clip(cam_arr * 1.4, 0, 1))[..., None]
        mistura = (base_arr * (1 - a) + cores * a).clip(0, 255).astype(np.uint8)
        buffer = io.BytesIO()
        Image.fromarray(mistura).save(buffer, format="PNG")
        return buffer.getvalue()

    # ------------------------------------------------------------------ informações
    def resumo_camadas(self) -> list[dict]:
        linhas = []
        for c in self.model.layers:
            if isinstance(c, keras.Sequential):
                linhas.append({"nome": c.name, "tipo": "Aumento de dados (só no treino)",
                               "saida": None, "parametros": 0})
                continue
            try:
                saida = list(c.output.shape[1:])
            except (AttributeError, ValueError):
                saida = None
            linhas.append({"nome": c.name, "tipo": c.__class__.__name__,
                           "saida": saida, "parametros": int(c.count_params())})
        return linhas

    @property
    def total_parametros(self) -> int:
        return int(self.model.count_params())
