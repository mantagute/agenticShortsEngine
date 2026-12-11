"""Constantes estruturais imutáveis da aplicação.

Valores que variam entre ambientes (credenciais, URLs e limites operacionais)
pertencem a `src/config.py`; aqui permanecem apenas definições fixas de código.
"""

# Header exigido pelo middleware de autenticação interna em todas as rotas privadas.
INTERNAL_TOKEN_HEADER = "INTERNAL-TOKEN"

# Rotas públicas dispensadas da checagem de `INTERNAL-TOKEN` (ex.: healthchecks).
BYPASS_ENDPOINTS = {"/", "/health"}
