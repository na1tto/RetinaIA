"""Caminhos e configurações do sistema."""
from pathlib import Path
import json

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJETO_DIR = BACKEND_DIR.parent

MODELOS_DIR = BACKEND_DIR / "modelos"
DADOS_DIR = BACKEND_DIR / "dados"
UPLOADS_DIR = DADOS_DIR / "uploads"
FRONTEND_DIR = PROJETO_DIR / "frontend"

DADOS_DIR.mkdir(exist_ok=True)
UPLOADS_DIR.mkdir(exist_ok=True)

BANCO_URL = f"sqlite:///{DADOS_DIR / 'retina_ia.db'}"

# Tamanho máximo do arquivo enviado (15 MB)
TAMANHO_MAXIMO_UPLOAD = 15 * 1024 * 1024
# Lado maior da cópia da imagem guardada para exibição
LADO_EXIBICAO = 768

with open(MODELOS_DIR / "model_config.json", encoding="utf-8") as f:
    CONFIG = json.load(f)

CLASSES = CONFIG["classes"]                         # catálogo, na ordem das saídas da rede
MODELOS = {m["id"]: m for m in CONFIG["modelos"]}   # id → configuração de cada modelo
MODELO_PADRAO = CONFIG.get("modelo_padrao") or next(iter(MODELOS))
