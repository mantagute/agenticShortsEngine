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