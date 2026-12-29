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
        assert "supermarket beverage aisle" in prompt_lower
