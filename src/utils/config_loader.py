"""Carregador tipado dos arquivos YAML de política, personas e locales.

Valida as configurações de produto com Pydantic v2 e calcula `persona_hash`
(SHA-256 determinístico) para rastreabilidade científica entre versões do
elenco e métricas reais de retenção.
"""

import json
from hashlib import sha256
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

CONFIG_DIR = Path("config")

class CadenceConfig(BaseModel):
    """Política de cadência e rampa de publicação diária."""

    model_config = ConfigDict(extra="forbid")

    phase: Literal["ramp_up", "scale"]
    episodes_per_locale_day: int = Field(..., ge=1, le=5)
    publish_jitter_minutes: int = Field(..., ge=0, le=120)
    respect_publish_windows: bool = True

class HitlConfig(BaseModel):
    """Modo de aprovação humana (Human-in-the-Loop) ativo no pipeline."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["script_and_video", "video_only", "auto"]

class FinOpsConfig(BaseModel):
    """Tetos de gasto em micro-dólares (0 garante operação 100% free-first)."""

    model_config = ConfigDict(extra="forbid")

    daily_budget_cap_micros: int = Field(..., ge=0)
    monthly_budget_cap_micros: int = Field(..., ge=0)

class CircuitBreakerConfig(BaseModel):
    """Parâmetros de abertura e resfriamento do disjuntor de provedores."""

    model_config = ConfigDict(extra="forbid")

    max_consecutive_failures: int = Field(..., ge=1, le=10)
    cooldown_minutes: int = Field(..., ge=1, le=1440)

class LLMChainEntry(BaseModel):
    """Um provedor/modelo na cadeia ordenada de fallback de LLM."""

    model_config = ConfigDict(extra="forbid")

    provider: str = Field(..., min_length=2, max_length=64)
    model_id: str = Field(..., min_length=2, max_length=128)
    free_tier: bool = True

class VisualConfig(BaseModel):
    """Política de trilha visual padrão aplicada na aprovação do roteiro."""

    model_config = ConfigDict(extra="forbid")

    default_track: Literal["veo_manual", "remotion_2d"] = "veo_manual"


class EngineSettingsConfig(BaseModel):
    """Espelho validado de `config/settings.yaml`."""

    model_config = ConfigDict(extra="forbid")

    cadence: CadenceConfig
    hitl: HitlConfig
    visual: VisualConfig = Field(default_factory=VisualConfig)
    finops: FinOpsConfig
    circuit_breaker: CircuitBreakerConfig
    llm_chain: list[LLMChainEntry] = Field(..., min_length=1)

class PersonaLocaleConfig(BaseModel):
    """Adaptação cultural e perfil prosódico (SSML) de uma persona por idioma."""

    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(..., min_length=2)
    roast_nicknames: list[str] = Field(default_factory=list)
    archetype: str = Field(..., min_length=3)
    tone_notes: str = Field(..., min_length=5)
    tts_rate: str = Field(..., pattern=r"^[+-]\d+%$")
    tts_pitch: str = Field(..., pattern=r"^[+-]\d+Hz$")

class PersonaConfig(BaseModel):
    """Definição completa em 3 camadas de um personagem do elenco."""

    model_config = ConfigDict(extra="forbid")

    id: Literal["intelectual", "ira", "caotico"]
    camaraderie_chassis: str = Field(..., min_length=10)
    intellectual_lens: str = Field(..., min_length=10)
    dominant_flaw: str = Field(..., min_length=10)
    allowed_emotions: list[str] = Field(..., min_length=1)
    locales: dict[Literal["pt-BR", "en-US"], PersonaLocaleConfig]

class LocaleConfig(BaseModel):
    """Contexto cultural e restrições negativas (`forbidden_cliches`) por idioma."""

    model_config = ConfigDict(extra="forbid")

    locale: Literal["pt-BR", "en-US"]
    language_name: str = Field(..., min_length=3)
    timezone: str = Field(..., min_length=3)
    publish_hours_local: list[int] = Field(..., min_length=1)
    cultural_context: str = Field(..., min_length=10)
    forbidden_cliches: list[str] = Field(default_factory=list)

def _read_yaml_file(file_path: Path) -> dict:
    """Lê um arquivo YAML UTF-8 e garante retorno em formato de dicionário."""
    with file_path.open("r", encoding="utf-8") as yaml_file:
        loaded_data = yaml.safe_load(yaml_file)
    if not isinstance(loaded_data, dict):
        raise ValueError(f"YAML file '{file_path}' must contain a top-level mapping.")
    return loaded_data

def load_engine_settings(config_dir: Path = CONFIG_DIR) -> EngineSettingsConfig:
    """Carrega e valida `config/settings.yaml`."""
    raw_settings = _read_yaml_file(config_dir / "settings.yaml")
    return EngineSettingsConfig.model_validate(raw_settings)

def load_personas(config_dir: Path = CONFIG_DIR) -> dict[str, PersonaConfig]:
    """Carrega e valida todas as personas em `config/personas/*.yaml`."""
    personas_dir = config_dir / "personas"
    personas: dict[str, PersonaConfig] = {}
    for persona_file in sorted(personas_dir.glob("*.yaml")):
        persona = PersonaConfig.model_validate(_read_yaml_file(persona_file))
        personas[persona.id] = persona
    return personas

def load_locales(config_dir: Path = CONFIG_DIR) -> dict[str, LocaleConfig]:
    """Carrega e valida todas as configurações de idioma em `config/locales/*.yaml`."""
    locales_dir = config_dir / "locales"
    locales: dict[str, LocaleConfig] = {}
    for locale_file in sorted(locales_dir.glob("*.yaml")):
        locale_config = LocaleConfig.model_validate(_read_yaml_file(locale_file))
        locales[locale_config.locale] = locale_config
    return locales

def compute_persona_hash(personas: dict[str, PersonaConfig]) -> str:
    """Calcula SHA-256 determinístico do conjunto de personas para auditoria."""
    canonical_dict = {
        persona_id: persona.model_dump()
        for persona_id, persona in sorted(personas.items())
    }
    canonical_json = json.dumps(canonical_dict, sort_keys=True, ensure_ascii=False)
    return sha256(canonical_json.encode("utf-8")).hexdigest()

