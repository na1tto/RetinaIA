"""Inicia o servidor: python run.py  →  abra http://localhost:8000

HOST e PORT podem vir do ambiente (o Cloud Run define PORT).
"""
import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8000")),
        reload=False,
    )
