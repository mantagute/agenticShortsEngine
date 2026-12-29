"""Constantes estruturais imutáveis da aplicação.

Valores que variam entre ambientes (credenciais, URLs e limites operacionais)
pertencem a `src/config.py`; aqui permanecem apenas definições fixas de código.
"""

from typing import Literal

# Header exigido pelo middleware de autenticação interna em todas as rotas privadas.
INTERNAL_TOKEN_HEADER = "INTERNAL-TOKEN"

# Rotas públicas dispensadas da checagem de `INTERNAL-TOKEN` (ex.: healthchecks).
BYPASS_ENDPOINTS = {"/", "/health"}

# Trilhas de produção visual gravadas em `episode.visual_renderer`.
PRODUCTION_TRACK_VEO_MANUAL = "veo_manual"
PRODUCTION_TRACK_REMOTION_2D = "remotion_2d"
VEO_RENDERER_LABEL = "veo_remotion_cinema_3d"
ProductionTrack = Literal["veo_manual", "remotion_2d"]
