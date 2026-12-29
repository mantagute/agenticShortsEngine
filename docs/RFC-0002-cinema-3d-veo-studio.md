# RFC-0002: Cinema 3D Híbrido (Google Flow Veo 3.1 + Remotion + ASE Studio)

- **Status:** Implementado em produção (`v0.2`)
- **Data:** 2026-12-29
- **Complementa:** [RFC-0001](RFC-0001-agentic-shorts-engine.md)

---

## 1. Resumo Executivo & Motivação

Após os primeiros episódios reais publicados com o formato 2D (sprites recortados em estúdio estático), o **Retention X-Ray** e a análise qualitativa evidenciaram um teto claro de retenção no gancho visual e na sensação de "podcast estático".

Foram avaliadas empiricamente 3 alternativas de geração 3D antes da decisão final:

| Abordagem Testada | Resultado Técnico | Motivo da Decisão |
| :--- | :--- | :--- |
| **Blender procedural** (`blender_3d_prototype.py`) | Ruim (bustos geométricos rígidos, ~24 min/ep no Metal) | Descartado e removido |
| **SadTalker (Modal T4)** (`modal_talking_head.py`) | ~19 min por clipe curto, corpo/fundo congelados ("foto falante") | Descartado e removido |
| **Wan2.2-S2V-14B (Modal L40S)** (`modal_wan_s2v.py`) | Lip-sync bom, porém 7–15 min/5s (~US$ 2,20+/ep bruto + risco OOM) | Descartado e removido |
| **Google Flow / Veo 3.1 Lite (`9:16`)** | Cinema Pixar 3D full-body nativo + áudio PT-BR/EN + SFX por **10 créditos/8s** | **Adotado (custo extra US$ 0 no plano AI Pro)** |

**Estratégia v0.2:** manter o Google Flow apenas para renderizar os clipes crus (`.mp4`) a partir de prompts estruturados, enquanto **100% da inteligência, pós-produção, legendagem, BGM royalty-free, aprovação e publicação multi-plataforma** permanecem automatizados no backend.

**Caminho futuro de automação total:** quando os canais monetizarem, basta adicionar um `VeoApiConnector` implementando a geração via API oficial (`Veo 3.1 Lite`) sem reescrever roteiro, fila, montador ou Studio.

---

## 2. As 6 Leis Validadas do Prompt Veo 3.1

Extraídas da documentação oficial do Veo 3.1 e validadas empiricamente em clipes reais no Google Flow:

1. **Ordem de prioridade dos `Ingredients` (máx. 3 slots):**
   - Slot 1: **Character Sheet 2×2** do **Falante** (salvo na `Memory`).
   - Slot 2: **Character Sheet 2×2** do **Ouvinte** (salvo na `Memory`).
   - Slot 3 (opcional por episódio): **Location Plate** vazio gerado pelo `Passo 0` (`veo_location_prompt`) para travar cenário, cores e iluminação.
2. **Enquadramento *two-shot* contínuo (`shared_location` padrão):**
   - Máximo de **2 personagens** em cena vertical `9:16` (3 personagens geram colisão de braços e troca de identidade).
   - Posição e roupa travadas explicitamente (`On the left, Enzo (...)` / `On the right, Sol (...)`).
3. **Sem "Elefante Rosa" (descrição positiva):**
   - Substitui pilhas negativas por fatos visuais positivos (`plain bare ceiling with recessed lights` em vez de citar placas/etiquetas/gasp).
   - Apenas 1 trava negativa curta no final: `No background music, no subtitles, no text, no watermarks.`
4. **Regra `1 + 1 + 0`:** 1 câmera travada (`Static tripod`), 1 gesto natural do falante e ouvinte silencioso (`mouth closed`).
5. **Posturas variadas + props mínimos:**
   - `SILENT_LISTENER_POSTURES` rotaciona 4 posturas naturais no ouvinte (eliminando braços cruzados repetitivos).
   - `writers_room_v5.0` prefere gestos livres ou no máximo **1 objeto-âncora recorrente** por episódio.
6. **Áudio em 3 camadas explícitas:** `Dialogue:` (fala exata), `SFX:` (1 som físico sutil) e `Ambient noise:` (cama contínua), sempre com `No background music` para evitar cortes musicais a cada 8s e riscos de copyright.

---

## 3. Arquitetura de Fila Assíncrona (`api` ↔ `pipeline-worker`)

O container `api` é mantido leve (sem `Pillow`, `ffmpeg`, `Node.js` ou Chromium). Todo o processamento pesado acontece no `pipeline-worker`:

```text
[ASE Studio Web — aba Veo Studio]
   │  1. PUT /veo/episode/{key}/slots/{idx} (1 clipe .mp4 por shot, persistido)
   │  2. POST /veo/episode/{key}/assemble (dispara montagem dos slots; multipart opcional)
   ▼
[Container api (leve, sem PIL/ffmpeg)]
   │  1. Valida episódio no PostgreSQL
   │  2. Salva slots em storage/episodes/{key}/veo_slots/shot_XX.mp4 + manifest.json
   │     (duração medida via parser ISO BMFF pure-Python em moov/mvhd)
   │  3. Grava storage/veo_jobs/{key}.json (atômico: .tmp -> os.replace, com shot_indices)
   │  4. Responde HTTP 202 Accepted imediatamente
   ▼
[Volume compartilhado ./storage:/app/storage]
   ▼
[Container pipeline-worker (ffmpeg + Node 22 + Remotion + Chromium)]
   │  1. process_pending_veo_jobs() captura jobs QUEUED (FIFO)
   │  2. VeoController.assemble_episode_clips(..., shot_indices=...):
   │     - Extrai WAV 48kHz mono por clipe
   │     - Alinha palavra-a-palavra via Groq Whisper (fallback proporcional)
   │     - Auto-trim de silêncio final morto (last_word_end_ms + 320ms)
   │     - Normaliza 1080×1920 @ 30fps + micro-fade 20ms in/out (40ms seam, 0ms drift)
   │     - Concatena em veo_full.mp4 (stream copy)
   │     - Mixa BGM royalty-free contínua (sidechaincompress + loudnorm -14 LUFS)
   │     - Renderiza Remotion Cinema 3D (SceneVideoStage + KaraokeSubtitles + HeadlineCard)
   │       com timeout de 900s (15 min)
   │  3. Atualiza status para RENDERED -> AWAITING_APPROVAL
   │  4. Grava DONE no manifest, preserva veo_slots/ e limpa apenas veo_uploads/{job_id}/
   ▼
[ASE Studio faz polling a cada 4s em GET /veo/episode/{key}/status]
   └─ Em caso de FAILED: slots/clipes ficam preservados e POST /veo/episode/{key}/retry reenfileira
```

### Contratos HTTP (`/veo/*` e Roteamento)
- `POST /episode/{episode_key}/review` — no Estágio 1 (`SCRIPT/APPROVED`), aceita `production_track` opcional (`veo_manual` | `remotion_2d`; default em `config/settings.yaml`).
- `PATCH /episode/{episode_key}` — aceita `action: "REQUEUE"` (episódio `FAILED`) ou `action: "SET_TRACK"` com `production_track` (troca de trilha sem perder roteiro).
- `PATCH /episode/{episode_key}/turn/{turn_index}` — ao editar uma fala, recompila deterministicamente `veo_location_prompt` e `veo_shots`; se o episódio já estava em `veo_remotion_cinema_3d`, reverte `visual_renderer` para `veo_manual`.
- `POST /episode/{episode_key}/veo-shots` — compila `veo_location_prompt` + `veo_shots` (`writers_room_v5.0`).
- `GET /veo/episode/{episode_key}/slots` — lista slots persistidos, duração real somada (`total_duration_ms`), flag `tiktok_monetizable` e índices faltantes (`missing_shot_indices`).
- `PUT /veo/episode/{episode_key}/slots/{shot_index}` — salva/substitui individualmente `storage/episodes/{key}/veo_slots/shot_{XX}.mp4` e mede duração via parser ISO BMFF pure-Python (`moov/mvhd`).
- `DELETE /veo/episode/{episode_key}/slots/{shot_index}` — remove 1 slot persistido.
- `GET /veo/episode/{episode_key}/slots/{shot_index}/file` — preview inline seguro do clipe salvo.
- `GET /veo/character-sheets/{persona_id}` — serve `enzo.jpeg` / `sol.jpeg` / `carlao.jpeg` por whitelist fechada (`./assets:/app/assets:ro` no container `api`).
- `POST /veo/episode/{episode_key}/assemble` — aceita upload multipart legado **ou** corpo sem `clips` (monta diretamente dos slots ordenados em `veo_slots/`, gravando `shot_indices`), retornando `202 Accepted` (`sync=true` opcional).
- `GET /veo/episode/{episode_key}/status` — estado atual (`IDLE | QUEUED | PROCESSING | DONE | FAILED`).
- `POST /veo/episode/{episode_key}/retry` — delega a `requeue_failed_veo_job()` para reenfileirar jobs `FAILED` sem reenviar arquivos.
- `GET /veo/episode/{episode_key}/preview` — streaming seguro (`FileResponse` protegido contra path traversal).

### Modularização
- **`src/engines/veo_prompt_compiler.py`:** compilação pura de `Location Plate` e `Shot 1..N` (zero I/O).
- **`src/engines/veo_slot_store.py`:** persistência atômica por slot (`veo_slots/`) e leitura de duração MP4 em biblioteca padrão Python (compatível com imagem leve `api`).
- **`src/engines/veo_assembler.py`:** wrapper CPU `ffmpeg`/`ffprobe` (`probe`, `extract`, `normalize` com fades de 20ms, `concat`, `mix` com sidechain ducking).
- **`src/engines/veo_job_queue.py`:** fila atômica em disco (`enqueue`, `read`, `list_queued`, `update`, `requeue_failed_veo_job`).
- **`src/controllers/veo_controller.py`:** orquestração de domínio (com suporte a `shot_indices`) e transições de status.
- **`src/resources/veo.py`:** porta HTTP fina (lazy-import de `VeoController` apenas quando `sync=true`, evitando carregar `PIL` no container `api`).

### Roteamento Híbrido (Zero Migração no PostgreSQL)
Para evitar conflito entre o worker automático 2D (`AudioPipelineController` + Remotion 2D) e o fluxo manual no Google Flow, a decisão de trilha tomada no Estágio 1 HITL (`🎬 Aprovar Veo` ou `⚡ Aprovar 2D` no Telegram, ou `visual.default_track` em `config/settings.yaml`) é gravada na coluna existente `episode.visual_renderer`:
- **`veo_manual`:** `PipelineOrchestrator.process_next_work_item()` exclui este valor no `acquire_next_lease()` (usando `IS NULL OR NOT IN (...)`), preservando o episódio em `SCRIPT_APPROVED` sem desperdiçar cota de TTS/render 2D.
- **`remotion_2d`:** segue o pipeline automático legado normalmente.
- **`veo_remotion_cinema_3d`:** gravado pelo `VeoController` ao concluir a montagem final.

Os arquivos em `veo_slots/` **não** são apagados após a montagem (apenas diretórios temporários em `veo_uploads/` são removidos), permitindo substituir um único shot com artefato e remontar imediatamente.

---

## 4. ASE Studio Web (`studio/`)

Aplicação Vite + React + TypeScript servida estaticamente em `/studio` pelo FastAPI:
- **Autenticação segura:** cookie de sessão `HttpOnly; SameSite=Strict` (zero token em `localStorage`).
- **5 abas:** `Overview`, `Retention X-Ray`, `Production Queue`, `Import Data` (CSV TikTok Studio) e **`Veo Studio`**.
- **Modularização do `Veo Studio`:**
  - `VeoStudioPanel.tsx` — orquestrador (filtro `Fila Veo` / `Todos`, troca de trilha via `SET_TRACK`, seleção de episódio, loading inicial, polling `4s`, handlers de slots e montagem).
  - `VeoPromptList.tsx` — coluna esquerda (barra de `character_sheets` para download, `Passo 0` + `Shot 1..N` + ingredientes clicáveis + slot persistido individual com preview inline/substituição/remoção).
  - `VeoClipAssembler.tsx` — coluna direita (medidor de progresso e duração real `>= 60s`, alerta de shots faltantes, envio em lote para slots vazios, lista de slots salvos, BGM/selo/toggles com `showHeadlineCard=true` por padrão, retry de jobs `FAILED`, preview `9:16`).
  - `VeoStudioPanel.module.css` — estilos isolados sobre `styles/tokens.css`.
- **Integração com `Production Queue`:** badges `VEO` / `VEO 3D` e atalho direto **Veo Studio** para episódios `SCRIPT_APPROVED` em `veo_manual` ou `SCRIPTED`.

---

## 5. Evoluções Planejadas (`v0.3`)

1. **Motor de `PARTE 2` Serializada:** geração encadeada via `parent_episode_key` resgatando roteiro e `cliffhanger_hook` da Parte 1 para desenrolar a novela (gambiarra do Carlão, reviravolta cômica ou atualização real da notícia) com selo `PARTE 2`.
2. **Bloco 6 (Alertas & Segurança):** push no Telegram quando jobs Veo concluem (`DONE`/`FAILED`), headers `Authorization: Bearer` nas chamadas Meta e `chmod 0600` nos arquivos OAuth do TikTok.
3. **Automação Total de Vídeo (`VeoShotGeneratorPort`):** definir porta plugável em `src/ports/` (respeitando `finops.daily_budget_cap_micros` / `monthly_budget_cap_micros`) para que um futuro `VeoApiConnector` preencha **os mesmos slots** `storage/episodes/{key}/veo_slots/shot_XX.mp4` com retry individual por shot, disparando o mesmo `VeoController.assemble_episode_clips()` sem alterar montagem, revisão HITL ou publicação.
