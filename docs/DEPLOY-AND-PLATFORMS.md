# Guia de Deploy (VPS) & Configuração de Plataformas

Runbook prático para subir o **Agentic Shorts Engine (v0.1)** em produção 24/7 e ativar as integrações *opt-in* de publicação multi-plataforma.

---

## 1. Deploy em VPS Linux (24/7 com 1 comando)

### Hardware recomendado
- **Mínimo:** 2 vCPUs e **4 GB RAM** (Chromium/Remotion consome pico de ~1,5–2 GB durante o render).
- **Opção gratuita:** **Oracle Cloud Always Free** (ARM `VM.Standard.A1.Flex`, até 4 OCPUs e 24 GB RAM).
- **Opção paga barata (~US$ 5–8/mês):** Hetzner Cloud (`CAX21` ou `CPX21`).

### Passo a passo na VPS

```bash
# 1. Instalar Docker Engine + Compose plugin (Ubuntu/Debian)
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER
# Saia e entre novamente via SSH

# 2. Clonar repositório e criar .env de produção
git clone https://github.com/mantagute/agenticShortsEngine.git
cd agenticShortsEngine
cp .env.example .env
nano .env   # Preencha chaves (GEMINI_API_KEY, GROQ_API_KEY, TELEGRAM_*, INTERNAL_TOKEN, senhas do Postgres)
```

### Enviar sprites 3D e fichas de personagem da sua máquina local (fora do Git)

```bash
# Rode no seu Mac, na raiz do projeto:
rsync -avz --progress assets/sprites_3d/ usuario@IP_DA_VPS:~/agenticShortsEngine/assets/sprites_3d/
rsync -avz --progress assets/scenes_3d/character_sheets/ usuario@IP_DA_VPS:~/agenticShortsEngine/assets/scenes_3d/character_sheets/
```

### Subir os 4 serviços em rede privada

```bash
# Na VPS, dentro de ~/agenticShortsEngine:
docker compose --profile prod up -d --build
docker compose --profile prod ps

# Healthcheck local (porta vinculada apenas a 127.0.0.1 — nada exposto na internet!)
curl -s http://127.0.0.1:8000/health
```

### Comandos úteis de operação

```bash
# Acompanhar logs
docker compose --profile prod logs -f telegram-bot
docker compose --profile prod logs -f pipeline-worker

# Atalhos manuais em um episódio específico / diagnóstico de credenciais
docker compose --profile prod exec pipeline-worker python -m src.workers.pipeline_worker --resynth <EPISODE_KEY>
docker compose --profile prod exec pipeline-worker python -m src.workers.pipeline_worker --rerender <EPISODE_KEY>
docker compose --profile prod exec pipeline-worker python -m src.workers.pipeline_worker --publish-check
docker compose --profile prod exec pipeline-worker python -m src.workers.pipeline_worker --publish <EPISODE_KEY>

# Atualizar versão manualmente (normalmente feito pelo CD automático)
git pull && docker compose --profile prod up -d --build
```

### CD Automático (`.github/workflows/cd.yml`)

A cada `git push origin main`, o GitHub Actions executa primeiro o **CI** (`ruff`, `pytest` no Postgres 16 e `tsc --noEmit`). Quando fica verde, dispara o **CD** via SSH na VPS (`git reset --hard origin/main`, `docker compose --profile prod up -d --build` e verificação de `http://127.0.0.1:8000/health`).

Secrets necessários em **Settings → Secrets and variables → Actions**:
- `VPS_HOST` — IP público da VPS
- `VPS_USER` — usuário SSH (ex.: `azureuser`)
- `VPS_SSH_KEY` — chave privada SSH completa (`.pem`)

---

## 2. YouTube Shorts (YouTube Data API v3 — 2 Projetos GCP)

Cada projeto GCP entrega **10.000 unidades/dia gratuitas**. Como 1 upload consome `1.600` unidades, manter 1 projeto para **BR** e 1 para **US** garante **20.000 unidades/dia** grátis (folga para `4 uploads/dia` + leitura de métricas e comentários).

1. No [Google Cloud Console](https://console.cloud.google.com/), crie 2 projetos: `ase-youtube-br` e `ase-youtube-us`.
2. Em cada um, ative **YouTube Data API v3**.
3. Configure a **Tela de permissão OAuth** (modo *External*, adicione sua conta Google em *Test users*).
4. Crie uma credencial **OAuth Client ID** tipo **Desktop app** (`client_id` + `client_secret`).
5. Gere o `refresh_token` localmente (uma única vez por canal) com o script [scripts/youtube_oauth_token.py](../scripts/youtube_oauth_token.py):

```bash
.venv/bin/pip install google-auth-oauthlib
.venv/bin/python scripts/youtube_oauth_token.py ~/Downloads/client_secret_br.json --locale br
.venv/bin/python scripts/youtube_oauth_token.py ~/Downloads/client_secret_us.json --locale us
```

> **Dica (token permanente):** publique a tela de consentimento OAuth no GCP (*Branding* → Página inicial, Política de Privacidade e Domínios autorizados → *Público-alvo* → **Publicar app**) **antes** de gerar o `refresh_token` para evitar a expiração de 7 dias do modo *Testing*. Caso tenha criado uma *Brand Account*, selecione-a na 2ª tela do login Google.

6. Preencha no `.env`:
   ```dotenv
   YOUTUBE_BR_CLIENT_ID=...
   YOUTUBE_BR_CLIENT_SECRET=...
   YOUTUBE_BR_REFRESH_TOKEN=...
   YOUTUBE_DEFAULT_PRIVACY=private
   ```
   *(Projetos não auditados têm uploads travados em `private` pelo Google. Assim que aprovarem a auditoria gratuita da YouTube API, mude para `public`.)*

---

## 3. TikTok (Content Posting API v2)

1. Crie um app no [TikTok for Developers](https://developers.tiktok.com/).
2. Adicione o produto **Content Posting API** e os escopos `video.upload` (Inbox/Draft) ou `video.publish` (Direct Post).
3. Complete o fluxo OAuth para obter o `access_token` da conta BR e/ou US.
4. Preencha no `.env`:
   ```dotenv
   TIKTOK_BR_ACCESS_TOKEN=...
   TIKTOK_PUBLISH_MODE=draft
   ```
   *(Recomendado iniciar em `draft`: não exige auditoria prévia do TikTok e envia o vídeo pronto para os **Rascunhos do app**, onde você pode anexar áudio em alta ou link de TikTok Shop em 1 toque.)*

---

## 4. Instagram Reels & Facebook Reels (Meta Graph API)

### Hospedagem temporária do `.mp4` para o Instagram Reels
A Meta exige uma **URL HTTPS pública** para puxar o `.mp4` (depois que o Reel publica, o arquivo pode ser apagado sem afetar o vídeo). O `build_media_uploader()` suporta duas opções *opt-in*:

- **Opção A — Supabase Storage (100% grátis, sem cartão):**
  1. Crie um projeto no [Supabase](https://supabase.com/), vá em **Storage → New bucket**, crie **`ase-media`** com **Public bucket = ON**.
  2. Preencha no `.env`:
     ```dotenv
     SUPABASE_URL=https://seu-projeto.supabase.co
     SUPABASE_SERVICE_ROLE_KEY=sua_service_role_ou_secret_key
     SUPABASE_STORAGE_BUCKET=ase-media
     ```
     *(O `PublishController` apaga automaticamente `episodes/<key>/final.mp4` do bucket logo após o Reel publicar no Instagram, mantendo o uso dentro do free tier de 1 GB.)*
- **Opção B — Cloudflare R2 (`10 GB` grátis, zero egresso, exige cartão):**
  ```dotenv
  PUBLIC_MEDIA_BASE_URL=https://media.seudominio.com
  R2_ACCOUNT_ID=...
  R2_ACCESS_KEY_ID=...
  R2_SECRET_ACCESS_KEY=...
  R2_BUCKET_NAME=ase-media
  ```

### App Meta & System User Token (serve para Instagram + Facebook BR e US)
1. Converta cada conta Instagram para **Profissional (Creator/Business)** e vincule a uma Página do Facebook.
2. No [Meta for Developers](https://developers.facebook.com/), crie 1 app *Business* (`ASE Reels`) e adicione os casos de uso **Instagram** (`Manage messaging & content on Instagram`) e **Pages** (`Manage everything on your Page`).
3. No **Meta Business Suite → Users → System users**, crie `ase-publisher` (Admin), atribua o App, as Páginas e as contas Instagram em *Assign assets* e gere 1 token permanente (`Expiry: Never`) com as 5 permissões:
   - `instagram_basic`
   - `instagram_content_publish`
   - `pages_show_list`
   - `pages_read_engagement`
   - `pages_manage_posts` *(publicação direta de Facebook Reels)*
4. Preencha no `.env` (o `FacebookReelsPublisher` envia os bytes direto para `rupload.facebook.com`, sem consumir banda do Supabase/R2):
   ```dotenv
   INSTAGRAM_BR_ACCOUNT_ID=...
   INSTAGRAM_BR_ACCESS_TOKEN=...
   INSTAGRAM_US_ACCOUNT_ID=...
   INSTAGRAM_US_ACCESS_TOKEN=...

   FACEBOOK_BR_PAGE_ID=...
   FACEBOOK_BR_ACCESS_TOKEN=...
   FACEBOOK_US_PAGE_ID=...
   FACEBOOK_US_ACCESS_TOKEN=...
   ```
   *(Valide todas as contas com `--publish-check` no `pipeline-worker`.)*

---

## 5. Segurança do Telegram HITL em Produção

- **Antes do go-live:** se o token do `@BotFather` já foi colado em chats/logs de desenvolvimento, envie `/revoke` no `@BotFather`, gere um novo token e atualize apenas o `.env` da VPS.
- **Push agendado:** o `telegram-bot` envia automaticamente roteiros (`SCRIPTED`) e vídeos (`AWAITING_APPROVAL`) **2× ao dia (`09:00` e `21:00` em `America/Sao_Paulo`)**.
- **Roteamento no Estágio 1:** cada cartão de roteiro oferece **`🎬 Aprovar Veo`** (`production_track="veo_manual"`, pausa fora do worker 2D) e **`⚡ Aprovar 2D`** (`production_track="remotion_2d"`, segue automático). O padrão quando omitido via API é `visual.default_track` em `config/settings.yaml`.
- **Push de publicações:** assim que um episódio conclui ou falha em alguma rede, o bot notifica automaticamente no chat com os links (sem repetir após restart graças ao `seed_notified_publications()`).
- **Comandos sob demanda:** `/pending`, `/videos`, `/publications`, `/edit <episode_key> <idx> <texto>`, `/cancel`.

---

## 6. ASE Studio Web & Veo Studio (Acesso Seguro via SSH)

A API e o painel `/studio` ficam vinculados apenas a `127.0.0.1:8000` na VPS (nada exposto publicamente na internet).

### Abrir o Studio da VPS no navegador local
```bash
# 1. Obter o INTERNAL_TOKEN de produção (copia direto pro clipboard no Mac)
ssh ase "grep '^INTERNAL_TOKEN=' ~/agenticShortsEngine/.env" | cut -d= -f2- | pbcopy

# 2. Abrir túnel SSH para a porta 8000 da VPS
ssh -N -L 8000:127.0.0.1:8000 ase
```
Acesse `http://127.0.0.1:8000/studio` e faça login (a sessão usa cookie `HttpOnly; SameSite=Strict` válido por 12h).

### Volumes compartilhados, slots persistidos e fila assíncrona Veo
- Tanto `ase-api` quanto `ase-pipeline-worker` montam `./storage:/app/storage` e `./assets:/app/assets:ro` no [docker-compose.yaml](../docker-compose.yaml).
- Na aba **Veo Studio**, cada clipe `.mp4` enviado fica persistido em `storage/episodes/{key}/veo_slots/shot_XX.mp4` (medido em Python puro sem `ffmpeg` na API), permitindo fechar a aba, substituir só 1 shot com defeito e ver a duração real acumulada (`>= 60s`).
- Ao clicar em **Montar Vídeo Cinema 3D**, o container leve `ase-api` enfileira o manifest em `storage/veo_jobs/{key}.json` apontando para os slots (ou `veo_uploads/{job_id}/` no modo multipart legado) e responde `202 Accepted`.
- O container `ase-pipeline-worker` (que contém `ffmpeg`, Node 22, Remotion e Chromium) consome a fila em background, gera `final.mp4` (`1080×1920 @ 30fps`, `-14 LUFS`, timeout `900s`), preserva `veo_slots/` para remontagens e move o episódio para `AWAITING_APPROVAL`.
- Se um job falhar, os clipes enviados são mantidos em disco e o botão **Tentar novamente** (`POST /veo/episode/{key}/retry`) reenfileira sem re-upload.

### Acompanhar logs da montagem Veo
```bash
ssh ase "docker logs -f ase-pipeline-worker --tail 30"
```
