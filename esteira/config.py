"""Configuração da esteira, lida do ambiente (.env)."""

import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")

# Modelo Gemini usado pelo agente intérprete. A chave vem de GOOGLE_API_KEY.
MODELO = os.environ.get("ESTEIRA_MODELO", "gemini-2.5-flash")

SISTEMAS_URL = os.environ.get("NIMBUS_SISTEMAS_URL", "http://localhost:8100")
DIRETORIO_MCP_URL = os.environ.get("NIMBUS_DIRETORIO_URL", "http://localhost:8765/mcp")

CAMINHO_POLITICA = Path(os.environ.get("ESTEIRA_POLITICA", RAIZ / "dados" / "politica.json"))

PASTA_VAR = Path(os.environ.get("ESTEIRA_VAR", RAIZ / "var"))
BANCO_ESTEIRA = PASTA_VAR / "esteira.db"  # pedidos, pendências, acessos e trilha
BANCO_SESSOES = PASTA_VAR / "sessoes.db"  # sessões e eventos do ADK (workflow pausado)

API_HOST = os.environ.get("ESTEIRA_HOST", "127.0.0.1")
API_PORTA = int(os.environ.get("ESTEIRA_PORTA", "8000"))

NOME_APP = "esteira_acessos"
USUARIO = "rh"
