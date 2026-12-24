"""Evals determinísticos do validador neuro-simbólico `EpisodeScriptSchema`."""

import pytest
from pydantic import ValidationError

from src.schemas.script_schema import EpisodeScriptSchema


def _build_valid_turns() -> list[dict]:
    """Monta 7 turnos válidos totalizando ~133 palavras (<= 22 por turno)."""
    sample_texts = [
        (
            "intelectual",
            "desprezo",
            0,
            "E fascinante ver a massa em panico com automacao corporativa quando "
            "ela apenas otimiza entregas medianas no mercado atual.",
        ),
        (
            "ira",
            "indignado",
            180,
            "Fala isso porque voce nunca teve que pagar aluguel atrasado depois "
            "de levar corte surpresa numa reuniao de cinco minutos.",
        ),
        (
            "caotico",
            "falando",
            120,
            "Gente se o robo pagar meu boleto e responder email chato por mim eu "
            "ate compro pilha alcalina de marca.",
        ),
        (
            "intelectual",
            "desprezo",
            150,
            "Tipica mentalidade de escassez quem domina prompt e cafe superfaturado "
            "sempre escala margem acima da media do setor inteiro.",
        ),
        (
            "ira",
            "indignado",
            200,
            "Voce literalmente pagou trinta reais num copo de agua morna com "
            "espuma e quer dar aula de economia domestica aqui.",
        ),
        (
            "caotico",
            "chocado",
            140,
            "Espera ai voce realmente pagou trinta reais nesse cafe enquanto a "
            "gente divide porcao de batata murcha nessa mesa.",
        ),
        (
            "intelectual",
            "chocado",
            160,
            "Nao e cafe comum e um grao microlote colhido manualmente na montanha "
            "e eu esqueci a carteira no carro espera.",
        ),
    ]
    return [
        {
            "index": idx,
            "speaker": speaker,
            "emotion": emotion,
            "tts_style": "tom satirico",
            "text": text,
            "interrupt_prev_ms": interrupt_ms,
        }
        for idx, (speaker, emotion, interrupt_ms, text) in enumerate(sample_texts)
    ]


def test_valid_script_passes_neuro_symbolic_validation() -> None:
    """Valida que um roteiro dentro de todas as regras passa limpo."""
    script = EpisodeScriptSchema.model_validate(
        {
            "headline_card": "Empresa corta vagas junior por causa de IA",
            "bgm_mood": "tense_comedic",
            "turns": _build_valid_turns(),
            "catchphrases_used": ["cafe de trinta reais"],
        }
    )

    assert 120 <= script.total_words <= 160
    assert script.find_forbidden_cliches(["No final das contas", "Fica a reflexao"]) == []


def test_turn_exceeding_22_words_is_rejected() -> None:
    """Garante recusa quando um único turno ultrapassa 22 palavras."""
    turns = _build_valid_turns()
    turns[1]["text"] = " ".join(["palavra"] * 25)

    with pytest.raises(ValidationError, match="maximum allowed per turn is 22"):
        EpisodeScriptSchema.model_validate(
            {
                "headline_card": "Empresa corta vagas junior por causa de IA",
                "bgm_mood": "tense_comedic",
                "turns": turns,
            }
        )


def test_missing_cast_member_is_rejected() -> None:
    """Garante que os 3 personagens obrigatórios participam do debate."""
    turns = _build_valid_turns()
    for turn in turns:
        if turn["speaker"] == "caotico":
            turn["speaker"] = "ira"

    with pytest.raises(ValidationError, match="missing: caotico"):
        EpisodeScriptSchema.model_validate(
            {
                "headline_card": "Empresa corta vagas junior por causa de IA",
                "bgm_mood": "tense_comedic",
                "turns": turns,
            }
        )


def test_forbidden_cliche_detection() -> None:
    """Garante detecção case-insensitive de clichês proibidos de LLM."""
    turns = _build_valid_turns()
    turns[6]["text"] = (
        "No final das contas esse grao microlote da montanha custou caro e eu "
        "esqueci minha carteira no carro."
    )
    script = EpisodeScriptSchema.model_validate(
        {
            "headline_card": "Empresa corta vagas junior por causa de IA",
            "bgm_mood": "tense_comedic",
            "turns": turns,
        }
    )

    found = script.find_forbidden_cliches(["No final das contas", "Fica a reflexao"])
    assert found == ["No final das contas"]


def test_self_reference_and_self_roast_violations_are_detected() -> None:
    """Bloqueia personagem falando o próprio nome ou o próprio estereótipo."""
    pt_names = {"intelectual": "Enzo", "ira": "Sol", "caotico": "Carlão"}
    pt_roasts = {
        "intelectual": ["CEO de MEI", "playboy de colete"],
        "ira": ["militante de ecobag", "colunista de sarau"],
        "caotico": ["afegão médio", "CLT cansado"],
    }

    bad_turns = _build_valid_turns()
    bad_turns[0]["text"] = (
        "Eu como Enzo e verdadeiro CEO de MEI vejo a automacao corporativa "
        "apenas otimizando entregas medianas no mercado atual."
    )
    bad_script = EpisodeScriptSchema.model_validate(
        {
            "headline_card": "Empresa corta vagas junior por causa de IA",
            "bgm_mood": "tense_comedic",
            "turns": bad_turns,
        }
    )
    violations = bad_script.find_self_reference_violations(pt_names, pt_roasts)
    assert len(violations) == 2
    assert any("CEO de MEI" in err for err in violations)
    assert any("Enzo" in err for err in violations)

    en_names = {"intelectual": "Brad", "ira": "River", "caotico": "Steve"}
    en_roasts = {
        "intelectual": ["trust-fund founder", "Patagonia vest bro"],
        "ira": ["tote-bag activist", "Brooklyn essay bro"],
        "caotico": ["average Joe", "9-to-5 NPC"],
    }
    bad_en_turns = _build_valid_turns()
    bad_en_turns[0]["text"] = (
        "Speaking as Brad, a classic trust-fund founder, I think automation simply "
        "optimizes mediocre output across the market today."
    )
    bad_en_script = EpisodeScriptSchema.model_validate(
        {
            "headline_card": "Startup cuts junior jobs for AI agents",
            "bgm_mood": "tense_comedic",
            "turns": bad_en_turns,
        }
    )
    en_violations = bad_en_script.find_self_reference_violations(en_names, en_roasts)
    assert len(en_violations) == 2
    assert any("trust-fund founder" in err for err in en_violations)
    assert any("Brad" in err for err in en_violations)

    good_turns = _build_valid_turns()
    good_turns[1]["text"] = (
        "Calma Enzo, facil falar isso CEO de MEI quando voce nunca pagou "
        "aluguel atrasado depois de corte surpresa."
    )
    good_script = EpisodeScriptSchema.model_validate(
        {
            "headline_card": "Empresa corta vagas junior por causa de IA",
            "bgm_mood": "tense_comedic",
            "turns": good_turns,
        }
    )
    assert good_script.find_self_reference_violations(pt_names, pt_roasts) == []


def test_excessive_roast_nicknames_are_rejected() -> None:
    """Permite até 2 apelidos estratégicos e bloqueia 3+ no mesmo episódio."""
    roasts = {
        "intelectual": ["CEO de MEI", "playboy de colete"],
        "ira": ["militante de ecobag", "colunista de sarau"],
        "caotico": ["afegão médio", "CLT cansado"],
    }

    within_budget_turns = _build_valid_turns()
    within_budget_turns[1]["text"] = (
        "Olha aqui CEO de MEI voce nunca pagou aluguel atrasado depois de "
        "levar corte surpresa numa reuniao curta."
    )
    within_budget_turns[4]["text"] = (
        "Enquanto o CLT cansado divide batata murcha voce pagou trinta reais "
        "num copo de agua morna com espuma."
    )
    within_budget_script = EpisodeScriptSchema.model_validate(
        {
            "headline_card": "Empresa corta vagas junior por causa de IA",
            "bgm_mood": "tense_comedic",
            "turns": within_budget_turns,
        }
    )
    assert within_budget_script.find_excessive_roasts(roasts) == []

    excessive_turns = _build_valid_turns()
    excessive_turns[1]["text"] = (
        "Olha aqui CEO de MEI voce nunca pagou aluguel atrasado depois de "
        "levar corte surpresa numa reuniao curta."
    )
    excessive_turns[3]["text"] = (
        "Tipica fala de militante de ecobag quem domina prompt e cafe "
        "superfaturado sempre escala margem acima da media."
    )
    excessive_turns[4]["text"] = (
        "Enquanto o CLT cansado divide batata murcha voce pagou trinta reais "
        "num copo de agua morna com espuma."
    )
    excessive_script = EpisodeScriptSchema.model_validate(
        {
            "headline_card": "Empresa corta vagas junior por causa de IA",
            "bgm_mood": "tense_comedic",
            "turns": excessive_turns,
        }
    )
    roast_errors = excessive_script.find_excessive_roasts(roasts)
    assert len(roast_errors) == 1
    assert "3 > max 2" in roast_errors[0]


def test_consecutive_same_speaker_is_rejected() -> None:
    """Bloqueia dois turnos seguidos pelo mesmo personagem (trava de ping-pong)."""
    turns = _build_valid_turns()
    turns[2]["speaker"] = turns[1]["speaker"]

    with pytest.raises(ValidationError, match="repeats speaker"):
        EpisodeScriptSchema.model_validate(
            {
                "headline_card": "Empresa corta vagas junior por causa de IA",
                "bgm_mood": "tense_comedic",
                "turns": turns,
            }
        )


def test_youtube_packaging_fields_are_accepted() -> None:
    """Aceita `youtube_title` e `engagement_cta` opcionais no contrato do roteiro."""
    script = EpisodeScriptSchema.model_validate(
        {
            "headline_card": "Empresa corta vagas junior por causa de IA",
            "youtube_title": "Demitiu júnior pra IA e o Enzo chamou de eficiência",
            "engagement_cta": "O Enzo tá certo ou viajou nessa? Comenta!",
            "bgm_mood": "tense_comedic",
            "turns": _build_valid_turns(),
        }
    )

    assert script.youtube_title == "Demitiu júnior pra IA e o Enzo chamou de eficiência"
    assert script.engagement_cta == "O Enzo tá certo ou viajou nessa? Comenta!"