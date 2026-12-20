"""Testes unitários de carregamento e hash SHA-256 das personas YAML."""

from src.utils.config_loader import compute_persona_hash, load_personas


def test_load_personas_includes_localized_names_and_roast_nicknames() -> None:
    """Valida `display_name`, apelidos de provocação e `persona_hash` SHA-256."""
    personas = load_personas()

    assert set(personas.keys()) == {"intelectual", "ira", "caotico"}

    assert personas["intelectual"].locales["pt-BR"].display_name == "Enzo"
    assert personas["ira"].locales["pt-BR"].display_name == "Sol"
    assert personas["caotico"].locales["pt-BR"].display_name == "Carlão"

    assert personas["intelectual"].locales["en-US"].display_name == "Brad"
    assert personas["ira"].locales["en-US"].display_name == "River"
    assert personas["caotico"].locales["en-US"].display_name == "Steve"

    for persona in personas.values():
        for locale_key in ("pt-BR", "en-US"):
            assert len(persona.locales[locale_key].roast_nicknames) >= 3

    persona_hash = compute_persona_hash(personas)
    assert len(persona_hash) == 64
    assert all(ch in "0123456789abcdef" for ch in persona_hash)
