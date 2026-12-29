# Assets Visuais Locais (`assets/`)

Os arquivos binários de mídia (`PNG`/`JPEG`) ficam fora do Git (ignorados no `.gitignore`) para manter o repositório leve. Em produção (VPS), são montados via volume ou sincronizados via `rsync`; em desenvolvimento/CI, `CharacterAssetPack` gera *placeholders* automáticos quando os sprites reais não estão presentes.

## Estrutura esperada

```text
assets/
├── sprites_3d_raw/          # Originais 2048px em chroma-key verde (#00FF00)
├── sprites_3d/              # 45 PNGs RGBA 720x720 recortados e prontos para o Remotion 2D
│   ├── intelectual/         # {neutro,falando,indignado,desprezo,chocado}_{closed,half,open}.png
│   ├── ira/
│   └── caotico/
└── scenes_3d/
    └── character_sheets/    # Fichas 2x2 de referência para Google Flow (Veo 3.1)
        ├── enzo.jpeg        # persona_id: intelectual
        ├── sol.jpeg         # persona_id: ira
        └── carlao.jpeg      # persona_id: caotico
```

## Cinema 3D / Veo Studio (`character_sheets/`)

As fichas em `assets/scenes_3d/character_sheets/` são montadas em modo somente leitura (`./assets:/app/assets:ro`) no container `api` e servidas por whitelist fechada em `GET /veo/character-sheets/{persona_id}` para miniatura e download rápido no **Veo Studio**.

Ao fazer deploy ou atualizar uma ficha na VPS, sincronize a pasta via `rsync`:

```bash
rsync -avz --progress assets/scenes_3d/character_sheets/ usuario@IP_DA_VPS:~/agenticShortsEngine/assets/scenes_3d/character_sheets/
```

## Processamento de novos sprites

Após salvar novos originais em chroma-key dentro de `assets/sprites_3d_raw/`, execute:

```bash
python -m src.engines.chroma_key
```

O script aplica *despill* verde, supersampling (`1024 -> 720 LANCZOS`) e cria os aliases necessários para completar os 45 arquivos em `assets/sprites_3d/`.
