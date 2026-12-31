"""Testes unitários do compilador determinístico de prompts Veo 3 / Flow (60s+)."""

from src.engines.veo_prompt_compiler import (
    compile_location_plate_prompt,
    compile_veo_shots,
)
from src.schemas.script_schema import EpisodeScriptSchema


def _build_parallel_worlds_pt_script() -> EpisodeScriptSchema:
    """Monta roteiro pt-BR de 8 turnos em mundos paralelos (Enzo/Sol/Carlão)."""
    turns_data = [
        (
            "ira",
            "indignado",
            0,
            "Quatrocentos reais de taxa só pra falar com um atendente humano de verdade "
            "nesse banco digital?",
            "Crowded street protest outside a sleek bank headquarters in São Paulo",
            "Holding a printed bank statement angrily toward the camera",
        ),
        (
            "intelectual",
            "desprezo",
            150,
            "Não é abuso, Sol. É precificação inteligente de suporte para filtrar demanda "
            "de baixo ticket todo mês.",
            "Glass-walled Faria Lima cafe pitching a confused corporate client",
            "Tapping a glowing tablet chart with an iced matcha in hand",
        ),
        (
            "caotico",
            "falando",
            120,
            "Filtrou tanto que o robô mandou eu renegociar meu aluguel atrasado direto "
            "com o porteiro da obra.",
            "Bustling Brazilian construction site break area beside scaffolding",
            "Setting down a yellow hard hat and showing a cracked smartphone screen",
        ),
        (
            "ira",
            "indignado",
            140,
            "Enquanto o aplicativo corta gente na agência, o lucro trimestral deles bateu "
            "recorde histórico de novo.",
            "Busy São Paulo bus stop queue with digital bank ad behind",
            "Pointing skeptically at the glowing bank billboard over her shoulder",
        ),
        (
            "intelectual",
            "desprezo",
            130,
            "Eficiência operacional reduz custo fixo e acelera inovação para quem gera "
            "valor real para os acionistas.",
            "Glass-walled Faria Lima cafe pitching a confused corporate client",
            "Leaning back calmly while the client stares puzzled at the contract",
        ),
        (
            "caotico",
            "chocado",
            160,
            "Beleza, então avisa seu cliente que a obra atrasou porque o estorno travou "
            "a compra do cimento inteiro.",
            "Bustling Brazilian construction site break area beside scaffolding",
            "Shrugging deadpan in front of stacked cement bags and stalled workers",
        ),
        (
            "intelectual",
            "chocado",
            150,
            "Espera aí, o meu cartão empresarial também recusou o café dessa reunião "
            "importante agora mesmo.",
            "Glass-walled Faria Lima cafe pitching a confused corporate client",
            "Sweating nervously as the card machine beeps red in front of the client",
        ),
        (
            "caotico",
            "falando",
            120,
            "Tranquilo, manda áudio pro robô e espera o segundo round quando ele abrir "
            "o boleto com juros.",
            "Bustling Brazilian construction site break area beside scaffolding",
            "Smirking while biting into a marmita spoon and raising an eyebrow",
        ),
    ]
    return EpisodeScriptSchema.model_validate(
        {
            "headline_card": "Bancos batem lucro recorde e cobram extra por atendimento humano",
            "bgm_mood": "tense_comedic",
            "narrative_mode": "parallel_worlds",
            "part_number": 1,
            "cliffhanger_hook": "O cartão empresarial do Enzo foi bloqueado no meio da reunião.",
            "loop_bridge": "e o cliente gritou ao ver a taxa no aplicativo—",
            "turns": [
                {
                    "index": idx,
                    "speaker": speaker,
                    "emotion": emotion,
                    "tts_style": "satirico",
                    "text": text,
                    "interrupt_prev_ms": interrupt_ms,
                    "scene_setting": setting,
                    "physical_action": action,
                }
                for idx, (speaker, emotion, interrupt_ms, text, setting, action) in enumerate(
                    turns_data
                )
            ],
        }
    )


def test_compile_veo_shots_pt_br_parallel_worlds_hits_60s_and_locks_audio() -> None:
    """Garante 8 tomadas 9:16, >= 64s, mundos vivos e trava contra música de fundo."""
    script = _build_parallel_worlds_pt_script()
    shots = compile_veo_shots(script, locale="pt-BR")
    script.veo_shots = shots

    assert len(shots) == 8
    assert script.estimated_veo_duration_seconds >= 64
    assert script.find_veo_shot_violations() == []

    # Sol em protesto, Enzo com cliente na Faria Lima, Carlão na obra.
    assert "street protest" in shots[0].veo_prompt.lower()
    assert "faria lima" in shots[1].veo_prompt.lower()
    assert "construction site" in shots[2].veo_prompt.lower()
    prompt0_lower = shots[0].veo_prompt.lower()
    assert "plain bare ceiling" in prompt0_lower
    assert "dialogue:" in prompt0_lower
    assert "sfx:" in prompt0_lower
    assert "ambient noise:" in prompt0_lower
    assert "no background music" in prompt0_lower
    assert "no subtitles" in prompt0_lower
    assert script.turns[0].text in shots[0].veo_prompt
    assert "Cliffhanger beat for Part 2" in shots[-1].veo_prompt
    assert "loop seamlessly" in prompt0_lower


def test_compile_veo_shots_legacy_en_us_script_uses_bible_defaults() -> None:
    """Roteiros antigos sem scene_setting recebem cenários vivos padrão e >= 60s."""
    legacy_turns = [
        (
            "intelectual",
            "desprezo",
            0,
            "Automation trims mediocre corporate output and pushes teams to focus on "
            "high-leverage strategy every single quarter.",
        ),
        (
            "ira",
            "indignado",
            160,
            "Easy to pitch from a glass tower when you never paid overdue rent after "
            "a five-minute layoff call.",
        ),
        (
            "caotico",
            "falando",
            120,
            "If the robot handles my emails and covers groceries, I will gladly clap "
            "at the next all-hands meeting.",
        ),
        (
            "intelectual",
            "desprezo",
            140,
            "Scarcity rewards operators who master prompts instead of clinging to "
            "legacy workflows that drain quarterly margins.",
        ),
        (
            "ira",
            "indignado",
            180,
            "You spent eighteen bucks on green ice water this morning and somehow "
            "claim workers lack budgeting discipline.",
        ),
        (
            "caotico",
            "chocado",
            130,
            "Hold on, did you really pay rent-level cash for leaf juice while our "
            "office coffee machine spits rust?",
        ),
        (
            "intelectual",
            "chocado",
            150,
            "Relax, it is artisanal ceremonial matcha from Kyoto and apparently my "
            "corporate card just declined right here.",
        ),
    ]
    script = EpisodeScriptSchema.model_validate(
        {
            "headline_card": "Startups replace junior roles with AI agents",
            "bgm_mood": "tense_comedic",
            "narrative_mode": "parallel_worlds",
            "turns": [
                {
                    "index": idx,
                    "speaker": spk,
                    "emotion": emo,
                    "tts_style": "satirical",
                    "text": txt,
                    "interrupt_prev_ms": intr,
                }
                for idx, (spk, emo, intr, txt) in enumerate(legacy_turns)
            ],
        }
    )
    script.veo_shots = compile_veo_shots(script, locale="en-US")

    assert len(script.veo_shots) == 7
    assert script.estimated_veo_duration_seconds >= 60
    assert script.find_veo_shot_violations() == []
    assert "Manhattan conference room" in script.veo_shots[0].veo_prompt
    assert "Brooklyn" in script.veo_shots[1].veo_prompt
    assert "construction site" in script.veo_shots[2].veo_prompt


def test_find_veo_shot_violations_flags_short_total_and_music_unlock() -> None:
    """Detecta duração abaixo de 60s e prompt sem trava de 'no background music'."""
    script = _build_parallel_worlds_pt_script()
    shots = compile_veo_shots(script, locale="pt-BR")[:3]
    shots[0].veo_prompt = "Horizontal 16:9 shot with loud upbeat pop song."
    script.veo_shots = shots

    violations = script.find_veo_shot_violations()
    assert any("9:16" in err for err in violations)
    assert any("no background music" in err for err in violations)
    assert any("minimum is 60s" in err for err in violations)


def test_compile_veo_shots_defaults_to_shared_location_soap_opera() -> None:
    """Sem narrative_mode explícito, adota novela contínua em cenário único."""
    turns_data = [
        (
            "ira",
            "indignado",
            0,
            "Essa garrafa de água custava quatro reais semana passada e agora tá "
            "saindo dezoito no mercado.",
        ),
        (
            "intelectual",
            "desprezo",
            140,
            "Calma, Sol, isso é logística premium, embalagem sustentável e experiência "
            "diferenciada pro consumidor atual.",
        ),
        (
            "caotico",
            "falando",
            130,
            "Experiência é o caramba, eu carrego cimento o dia inteiro e bebo essa "
            "água gelada todo dia.",
        ),
        (
            "ira",
            "indignado",
            150,
            "O frete subiu um pouco, beleza, mas a margem da engarrafadora dobrou "
            "enquanto o salário travou.",
        ),
        (
            "intelectual",
            "desprezo",
            120,
            "Se a fila continua pagando no caixa, o mercado só descobriu o novo preço "
            "de equilíbrio.",
        ),
        (
            "caotico",
            "chocado",
            150,
            "Paga porque não tem escolha, vai beber água da torneira no meio do sol "
            "quente da obra?",
        ),
        (
            "ira",
            "indignado",
            130,
            "E o cupom fiscal ainda esconde quase metade do preço em imposto embutido "
            "sem ninguém reclamar.",
        ),
        (
            "caotico",
            "falando",
            120,
            "Então segura a parte dois porque agora eu quero ver quem lucra mais com "
            "essa garrafa.",
        ),
    ]
    script = EpisodeScriptSchema.model_validate(
        {
            "headline_card": "Água mineral dispara nos mercados brasileiros",
            "bgm_mood": "tense_comedic",
            "turns": [
                {
                    "index": idx,
                    "speaker": spk,
                    "emotion": emo,
                    "tts_style": "satirico",
                    "text": txt,
                    "interrupt_prev_ms": intr,
                }
                for idx, (spk, emo, intr, txt) in enumerate(turns_data)
            ],
        }
    )

    shots = compile_veo_shots(script, locale="pt-BR")
    location_prompt = compile_location_plate_prompt(script, locale="pt-BR")
    script.veo_shots = shots
    script.veo_location_prompt = location_prompt

    assert "9:16" in location_prompt
    assert "no people" in location_prompt.lower()
    assert "plain bare ceiling" in location_prompt.lower()
    assert "supermarket beverage aisle" in location_prompt.lower()

    assert len(shots) == 8
    assert script.estimated_veo_duration_seconds >= 64
    assert script.find_veo_shot_violations() == []
    assert shots[1].transition_type == "reverse_angle"
    for shot in shots:
        assert len(shot.reference_ingredients) == 2
        assert shot.reference_ingredients[0] == script.turns[shot.turn_index].speaker
        prompt_lower = shot.veo_prompt.lower()
        assert "medium two-shot" in prompt_lower
        assert "stays silent" in prompt_lower
        assert "dialogue:" in prompt_lower
        assert "attached background reference image (reference image 3)" in prompt_lower
        assert "supermarket beverage aisle" not in prompt_lower
        assert "shopping cart" not in prompt_lower
        assert "keeps their mouth closed and stays silent" in prompt_lower


def test_compile_veo_shots_sanitizes_pt_drift_locks_scene_and_anchors_speaker() -> None:
    """Corrige cenário em PT/neon, roupas/props conflitantes, cliffhanger PT e ouvinte citado."""
    turns_data = [
        (
            "ira",
            "indignado",
            0,
            "O chefe de IA da Meta ganhou milhões para chamar a rua inteira de jumenta, Enzo?",
            "Boteco na Faria Lima ao entardecer com letreiro neon piscando ao fundo.",
            "Sol bate o copo de vidro na madeira e aponta o dedo para o celular.",
        ),
        (
            "intelectual",
            "desprezo",
            140,
            "Calma, Sol. Ele só usou uma terminologia de mercado para uma disrupção cognitiva.",
            "Different rooftop bar with flashing neon signs and sunset glow.",
            "Enzo ajeita o colete de sarja e cruza os braços com sorriso.",
        ),
        (
            "caotico",
            "falando",
            130,
            "Disrupção o meu chapéu, CEO de MEI! O gringo xingou nós de tonto de graça!",
            "Another crowded street corner completely different from turn zero.",
            "Carlão agarra o saleiro e despeja na travessa de batata frita.",
        ),
        (
            "ira",
            "indignado",
            150,
            "A verdade é que a empresa desenha uma sociedade sem emprego pro trabalhador.",
            "Bus stop with digital billboard.",
            "Pointing at a burrito and shaking head.",
        ),
        (
            "intelectual",
            "desprezo",
            120,
            "Vocês romantizam o suor enquanto o mercado acelera eficiência operacional todo mês.",
            "Manhattan conference room.",
            "Adjusting his Patagonia fleece vest smoothly.",
        ),
        (
            "caotico",
            "chocado",
            150,
            "Então o plano do Enzo é virar parasita digital deitado na rede até cair a luz?",
            "Construction site scaffolding.",
            "Throwing fries across the table.",
        ),
        (
            "ira",
            "indignado",
            130,
            "O bilionário fica com o lucro do robô e o trabalhador ganha o título de jumento.",
            "Subway platform.",
            "Reaching for the diner bill aggressively.",
        ),
        (
            "intelectual",
            "desprezo",
            120,
            "O capital humano virou obsoleto porque aturar gente pensante ficou caro demais.",
            "Airport lounge.",
            "Swirling coffee with smug posture.",
        ),
        (
            "caotico",
            "falando",
            120,
            "Se o robô faz tudo, fecho negócio agora: viro bicho cibernético por um vale.",
            "Completely new bakery counter.",
            "Carlão agarra o saleiro com força e despeja na travessa de batata frita.",
        ),
    ]
    script = EpisodeScriptSchema.model_validate(
        {
            "headline_card": "Chefão da Meta prevê fim do trabalho humano",
            "bgm_mood": "tense_comedic",
            "narrative_mode": "shared_location",
            "part_number": 1,
            "cliffhanger_hook": "Se o robô vai fazer tudo, quero ver quem paga a cerveja!",
            "loop_bridge": "e é por isso que o boteco inteiro parou pra discutir—",
            "turns": [
                {
                    "index": idx,
                    "speaker": spk,
                    "emotion": emo,
                    "tts_style": "satirico",
                    "text": txt,
                    "interrupt_prev_ms": intr,
                    "scene_setting": setting,
                    "physical_action": action,
                }
                for idx, (spk, emo, intr, txt, setting, action) in enumerate(turns_data)
            ],
        }
    )

    shots = compile_veo_shots(script, locale="pt-BR")
    location_prompt = compile_location_plate_prompt(script, locale="pt-BR")

    # Localização sanitizada (sem PT nem letreiro neon piscando) e travada em todos os shots.
    assert "boteco" not in location_prompt.lower()
    assert "neon" not in location_prompt.lower()
    assert "supermarket beverage aisle" in location_prompt.lower()
    assert len({shot.scene_setting for shot in shots}) == 1

    # Enzo diz "Calma, Sol." -> listener deve ser `ira` (Sol), não `caotico` (Carlão).
    assert shots[1].reference_ingredients == ["intelectual", "ira"]

    # Sem texto PT de `cliffhanger_hook` antes de `Dialogue:`, sem saleiro/batata/colete.
    last_prompt = shots[-1].veo_prompt
    assert "quem paga a cerveja" not in last_prompt
    assert "saleiro" not in last_prompt.lower()
    assert "batata" not in last_prompt.lower()
    assert "ONLY the tattooed man with a buzzcut, goatee, and black tank top" in last_prompt
    assert "colete de sarja" not in shots[1].veo_prompt.lower()
    assert "patagonia" not in shots[4].veo_prompt.lower()
    assert "burrito" not in shots[3].veo_prompt.lower()
    assert "fries" not in shots[5].veo_prompt.lower()
    assert "diner bill" not in shots[6].veo_prompt.lower()


def test_compile_veo_shots_rejects_split_screen_and_collage_settings() -> None:
    """Rejeita `split-screen`/`collage` em `scene_setting` e cai no cenário único padrão."""
    script = _build_parallel_worlds_pt_script()
    script.narrative_mode = "shared_location"
    for turn in script.turns:
        turn.scene_setting = (
            "A minimalist split-screen connecting a sleek urban coffee shop "
            "and a cluttered bedroom."
        )

    location_prompt = compile_location_plate_prompt(script, locale="en-US")
    shots = compile_veo_shots(script, locale="en-US")

    assert "split-screen" not in location_prompt.lower()
    assert "grocery store aisle" in location_prompt.lower()
    assert len({shot.scene_setting for shot in shots}) == 1
    assert "grocery store aisle" in shots[0].scene_setting.lower()
    assert all("split-screen" not in shot.veo_prompt.lower() for shot in shots)
    assert all(
        "attached background reference image (reference image 3)" in shot.veo_prompt.lower()
        for shot in shots
    )
    assert all("grocery store aisle" not in shot.veo_prompt.lower() for shot in shots)
    assert all("shopping cart" not in shot.veo_prompt.lower() for shot in shots)


def test_pt_br_pronunciation_note_handles_ceo_without_changing_subtitles() -> None:
    """Adiciona dica fonética para jargões/siglas em `pt-BR` sem alterar `spoken_dialogue`."""
    script = _build_parallel_worlds_pt_script()
    script.turns[0].text = "Esse CEO de startup tá cobrando caro só pra abrir um aplicativo."

    pt_shots = compile_veo_shots(script, locale="pt-BR")
    en_shots = compile_veo_shots(script, locale="en-US")

    assert "CEO" in pt_shots[0].spoken_dialogue
    assert "natural Brazilian pronunciation" in pt_shots[0].veo_prompt
    assert 'Pronounce CEO as "see-ee-oh".' in pt_shots[0].veo_prompt
    assert "natural Brazilian pronunciation" not in en_shots[0].veo_prompt


def test_compile_veo_shots_sanitizes_across_the_screen_action() -> None:
    """Remove artefatos de split-screen (`across the screen`) em `physical_action`."""
    script = _build_parallel_worlds_pt_script()
    script.narrative_mode = "shared_location"
    script.turns[0].physical_action = "scowls across the screen while gesturing sharply"

    shots = compile_veo_shots(script, locale="en-US")

    assert "across the screen" not in shots[0].veo_prompt.lower()
    assert len(shots[0].reference_ingredients) == 2
    assert "medium two-shot" in shots[0].veo_prompt.lower()


def test_compile_veo_shots_en_us_binds_all_three_reference_images_and_male_voice() -> None:
    """Garante binding `reference image 1/2/3` em `blocking` e `Dialogue:` e voz de River."""
    script = _build_parallel_worlds_pt_script()
    script.narrative_mode = "shared_location"

    shots = compile_veo_shots(script, locale="en-US")
    first_prompt = shots[0].veo_prompt

    assert "(reference image 1, the young man with wavy dark hair" in first_prompt
    assert "(reference image 2," in first_prompt
    assert "attached background reference image (reference image 3)" in first_prompt
    assert "Silent listener:" in first_prompt
    assert "does NOT speak, keeps their mouth closed and stays silent the entire clip." in (
        first_prompt
    )
    assert "young American male voice with deadpan conviction" in first_prompt


def test_pick_listener_matches_en_us_roast_nickname_and_prefers_prev_speaker() -> None:
    """Resolve ouvinte por apelido (`podcast bro` -> Brad) e turno anterior (`prev_speaker`)."""
    script = _build_parallel_worlds_pt_script()
    script.narrative_mode = "shared_location"
    en_turns = [
        (
            "ira",
            "Claiming Snapchat paying 350 million dollars and locking teens out is laundering.",
        ),
        (
            "intelectual",
            "River, by capping daily use they execute inventory rotation driving scarcity.",
        ),
        ("ira", "Scarcity, podcast bro? Attention spans got fried and that cash is hush money."),
        (
            "caotico",
            "Honestly, River, a 90-minute limit lets me stare blankly at my wall guilt-free.",
        ),
        (
            "intelectual",
            "See? Steve gets it. Artificial scarcity drives high-yield engagement windows.",
        ),
        ("ira", "It is a court-mandated babysitter because their feed controls proved predatory."),
        ("caotico", "Predatory is strong, River. I will just watch my ceiling fan spin instead."),
        ("intelectual", "Precisely. Steve is pioneering offline mindfulness we can monetize soon."),
    ]
    for turn, (spk, txt) in zip(script.turns, en_turns, strict=True):
        turn.speaker = spk
        turn.text = txt
        turn.physical_action = None

    shots = compile_veo_shots(script, locale="en-US")

    # Shot 3 (turn 2): "podcast bro" deve selecionar Brad (`intelectual`), não Steve.
    assert shots[2].reference_ingredients == ["ira", "intelectual"]
    # Shot 6 (turn 5): responde ao turno 4 de Brad -> deve selecionar Brad (`intelectual`).
    assert shots[5].reference_ingredients == ["ira", "intelectual"]


def test_compile_veo_shots_sanitizes_english_mouth_blocking_props_and_peer_names() -> None:
    """Remove ações que bloqueiam boca, móveis/props não anexados, frame/portrait e nomes."""
    script = _build_parallel_worlds_pt_script()
    script.narrative_mode = "shared_location"
    actions = [
        "River crosses arms tightly and rolls eyes at Brad's corporate jargon.",
        "Steve leans back lazily in a gaming chair, holding an empty cereal bowl upside down.",
        "River leans forward and points aggressively at the video frame.",
        "Steve tilts head upward, dramatically imitating a melancholy historical portrait.",
        "Brad nods approvingly while taking a deliberate sip from a glass bottle of water.",
        "River bursts into dry laughter and shakes head in absolute disbelief.",
        "gesturing warmly with open hands while keeping focus",
        "gesturing calmly with open hands toward the peer",
    ]
    for turn, action in zip(script.turns, actions, strict=True):
        turn.physical_action = action

    shots = compile_veo_shots(script, locale="en-US")

    assert "brad's corporate jargon" not in shots[0].physical_action.lower()
    assert "gaming chair" not in shots[1].physical_action.lower()
    assert "cereal bowl" not in shots[1].physical_action.lower()
    assert "video frame" not in shots[2].physical_action.lower()
    assert "historical portrait" not in shots[3].physical_action.lower()
    assert "sip" not in shots[4].physical_action.lower()
    assert "glass bottle" not in shots[4].physical_action.lower()
    assert "laughter" not in shots[5].physical_action.lower()

