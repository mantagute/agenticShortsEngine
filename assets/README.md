# Assets Visuais Locais (`assets/`)

Os arquivos binários de mídia (`PNG`/`JPEG`) ficam fora do Git (ignorados no `.gitignore`) para manter o repositório leve. Em produção (VPS), são montados via volume ou sincronizados via `rsync`; em desenvolvimento/CI, `CharacterAssetPack` gera *placeholders* automáticos quando os sprites reais não estão presentes.

## Estrutura esperada

```text
assets/
├── sprites_3d_raw/      # Originais 2048px em chroma-key verde (#00FF00)
└── sprites_3d/          # 45 PNGs RGBA 720x720 recortados e prontos para o Remotion
    ├── intelectual/     # {neutro,falando,indignado,desprezo,chocado}_{closed,half,open}.png
    ├── ira/
    └── caotico/
```

## Processamento de novos sprites

Após salvar novos originais em chroma-key dentro de `assets/sprites_3d_raw/`, execute:

```bash
python -m src.engines.chroma_key
```

O script aplica *despill* verde, supersampling (`1024 -> 720 LANCZOS`) e cria os aliases necessários para completar os 45 arquivos em `assets/sprites_3d/`.
