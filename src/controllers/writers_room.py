"""Sala de Roteiro Agêntica em 3 passos (Beat Sheet -> Draft -> Crítico/Punch-Up).

Combina Prompt Chaining, Memória Episódica (CoALA), ancoragem factual (Grounding)
e Validation-Guided Retry neuro-simbólico sobre `EpisodeScriptSchema`.
"""

import json
import re
from typing import Any

from pydantic import ValidationError

from src.controllers.base_controller import BaseController
from src.controllers.provider_chain import LLMProviderChain
from src.controllers.retention_analyzer import AnalyticsController
from src.dtos.episode_dto import EpisodeDTO
from src.engines.veo_prompt_compiler import (
    compile_location_plate_prompt,
    compile_veo_shots,
)
from src.errors import (
    EpisodeNotFound,
    InvalidEpisodeTransition,
    ProviderCallError,
    ScriptBudgetViolated,
)
from src.models.episode import Episode
from src.models.episode_status import EpisodeStatus
from src.ports import LLMResponse
from src.repositories.episode_repository import EpisodeRepository
from src.repositories.memory_repository import MemoryRepository
from src.schemas.script_schema import EpisodeScriptSchema
from src.utils.config_loader import (
    LocaleConfig,
    compute_persona_hash,
    load_locales,
    load_personas,
)

PROMPT_VERSION = "writers_room_v6.0"
PROMPT_VERSION_PART2 = "writers_room_part2_v2.0"
MAX_VALIDATION_RETRIES = 3
MAX_HEADLINE_CARD_CHARS = 76
PT_BR_FORBIDDEN_CALQUES: tuple[str, ...] = (
    "vegetais festivos",
    "legumes festivos",
    "não-natalino",
    "nao-natalino",
    "amor de marca",
    "reais salários",
    "reais salarios",
)
EN_US_FORBIDDEN_PT_MARKERS: tuple[str, ...] = (
    "comenta aí",
    "comenta ai",
    "você",
    "voce ",
    "tá certo",
    "ta certo",
    "nessa?",
)
CAOTICO_FORBIDDEN_JARGON: tuple[str, ...] = (
    "dre",
    "mvp",
    "coworking",
    "startup",
    "ativos",
    "margem operacional",
    "conformidade",
    "ecossistema",
    "disrupção",
    "disrupcao",
    "alavancagem",
    "equity",
    "synergy",
    "leverage",
    "roi",
    "kpi",
    "b2b",
    "saas",
    "valuation",
    "asset-leveraging",
    "hardware-as-a-service",
)

GOLD_FEW_SHOT_BY_LOCALE: dict[str, str] = {
    "pt-BR": (
        "[0] ira: Duzentos e oitenta reais só pra levar uma mochila nas costas dentro "
        "do avião, Enzo?\n"
        "[1] intelectual: Certíssimo, Sol. Quem viaja leve não precisa pagar pelo espaço "
        "de quem carrega a casa inteira.\n"
        "[2] ira: Carregar a casa, Enzo? A passagem já custou mil reais e cortaram até "
        "a água de graça.\n"
        "[3] caotico: Por esse preço eu visto minhas quatro blusas no corpo antes de "
        "passar na frente do fiscal.\n"
        "[4] intelectual: Por isso que cobram caro. Passageiro sem noção trava o embarque "
        "inteiro pra economizar trocado.\n"
        "[5] ira: Trocado pra você, playboy de colete. Pra uma família, essa taxa custa "
        "mais caro que a diária.\n"
        "[6] intelectual: Aposto quinhentos reais agora que o fiscal barra o Carlão "
        "amanhã e ele paga a multa chorando.\n"
        "[7] caotico: Fechado, Enzo. No nosso voo de amanhã eu embarco sem gastar nada e "
        "levo teus quinhentos no Pix."
    ),
    "en-US": (
        "[0] ira: Eighty-five bucks just to carry a small backpack onto the airplane "
        "overhead bin, Brad?\n"
        "[1] intelectual: Completely fair, River. Light travelers should not subsidize "
        "people dragging their entire closet onboard.\n"
        "[2] ira: Entire closet, Brad? The ticket already cost six hundred dollars and "
        "they cut the free pretzels.\n"
        "[3] caotico: For eighty-five bucks I am wearing four jackets stacked on my body "
        "right past the gate agent.\n"
        "[4] intelectual: That mindset is why fees exist. Broke passengers clog boarding "
        "lines just to save pocket change.\n"
        "[5] ira: Pocket change to you, Patagonia vest bro. For a family, bag fees cost "
        "more than their hotel.\n"
        "[6] intelectual: I bet two hundred bucks right now the agent flags Steve "
        "tomorrow and makes him pay double.\n"
        "[7] caotico: Deal, Brad. On our flight tomorrow I board paying zero dollars and "
        "collect your two hundred cash."
    ),
}

GOLD_PART2_NOVELA_FEW_SHOT_BY_LOCALE: dict[str, str] = {
    "pt-BR": (
        "[0] intelectual: Passa os quinhentos da aposta, Carlão. O fiscal já chamou nossa "
        "fileira pra medir as mochilas.\n"
        "[1] caotico: Já mediu a minha e liberou, Enzo. Vesti quatro casacos no corpo e "
        "a mochila ficou vazia.\n"
        "[2] ira: Eu vi tudo, Enzo. A mochila dele entrou folgada no gabarito e o fiscal "
        "nem piscou.\n"
        "[3] intelectual: Que papelão passar calor suando no embarque só pra não pagar "
        "duzentos e oitenta reais.\n"
        "[4] caotico: Papelão nada, lá em cima o avião é gelado e ainda sobrou minha "
        "mochila inteira livre.\n"
        "[5] ira: Pior que o fiscal acabou de barrar a sua pasta de couro porque passou "
        "dois dedos da medida, Enzo.\n"
        "[6] intelectual: Droga, o sistema dele recusou meu cartão! Carlão, guarda meu "
        "computador na tua mochila vazia rapidinho.\n"
        "[7] caotico: Guardo na hora, patrão. Mas o espaço na minha mochila custa "
        "quinhentos reais no Pix adiantado."
    ),
    "en-US": (
        "[0] intelectual: Hand over my two hundred bucks, Steve. The gate agent is "
        "measuring every bag in our row.\n"
        "[1] caotico: Already cleared mine, Brad. I wore four jackets on my chest so my "
        "backpack is completely empty.\n"
        "[2] ira: I watched it happen, Brad. His empty bag slid right into the metal "
        "sizer with room to spare.\n"
        "[3] intelectual: How embarrassing, sweating in four layers just to dodge an "
        "eighty-five-dollar carry-on fee.\n"
        "[4] caotico: Not embarrassing at all, planes are freezing cold and now I have "
        "an empty bag for free.\n"
        "[5] ira: Speaking of fees, Brad, the agent just flagged your leather briefcase "
        "for bulging two inches wide.\n"
        "[6] intelectual: Wait, their card reader is offline! Steve, slip my laptop into "
        "your empty backpack for two minutes.\n"
        "[7] caotico: Happy to help, boss. Renting space inside my backpack costs two "
        "hundred bucks upfront right now."
    ),
}

class WritersRoomController(BaseController):
    """Orquestra a geração e validação neuro-simbólica do roteiro de um episódio."""

    def __init__(self, llm_chain: LLMProviderChain) -> None:
        """Inicializa repositórios, cadeia de LLMs e memória semântica YAML."""
        super().__init__(__name__)
        self.llm_chain = llm_chain
        self.episode_repository = EpisodeRepository(self.context)
        self.memory_repository = MemoryRepository(self.context)
        self.personas = load_personas()
        self.locales = load_locales()
        self.persona_hash = compute_persona_hash(self.personas)

    def generate_for_episode(
        self,
        episode_key: str,
        location_mode: str = "new_payoff",
    ) -> dict[str, Any]:
        """Executa os 3 passos de roteiro e transiciona `IDEA_FETCHED -> SCRIPTED`."""
        episode = self.episode_repository.get_by_key(episode_key)
        if episode is None:
            raise EpisodeNotFound(
                description=f"Episode '{episode_key}' was not found.",
                translation=f"O episódio '{episode_key}' não foi encontrado.",
            )

        if episode.status.enumerator != EpisodeStatus.IDEA_FETCHED:
            raise InvalidEpisodeTransition(
                description=(
                    f"Writers' Room requires status IDEA_FETCHED; "
                    f"got '{episode.status.enumerator}'."
                ),
                translation=(
                    f"A Sala de Roteiro exige estado IDEA_FETCHED; "
                    f"estado atual é '{episode.status.enumerator}'."
                ),
            )

        locale_config = self.locales[episode.locale]
        is_part2 = getattr(episode, "part_number", 1) == 2

        if is_part2:
            parent = getattr(episode, "parent_episode", None)
            if parent is None or parent.script_json is None:
                raise InvalidEpisodeTransition(
                    description=(
                        f"Part 2 episode '{episode_key}' requires a scripted parent."
                    ),
                    translation=(
                        "A Parte 2 exige um episódio Parte 1 com roteiro salvo."
                    ),
                )
            context_block = self._build_part2_context(
                episode=episode,
                parent=parent,
                locale_config=locale_config,
                location_mode=location_mode,
            )
            beat_response = self._run_part2_beat_sheet_step(episode, context_block)
            draft_response = self._run_part2_draft_step(
                episode,
                context_block,
                beat_response.content,
            )
            validated_script, final_response, step3_cost = self._run_critic_with_retry(
                episode=episode,
                context_block=context_block,
                draft_json=draft_response.content,
                locale_config=locale_config,
                is_part2=True,
            )
            validated_script.part_number = 2
            validated_script.cliffhanger_hook = None
            if location_mode == "same_location":
                parent_turns = parent.script_json.get("turns") or []
                parent_setting = next(
                    (
                        t.get("scene_setting")
                        for t in parent_turns
                        if isinstance(t, dict) and t.get("scene_setting")
                    ),
                    None,
                )
                if parent_setting:
                    for turn in validated_script.turns:
                        turn.scene_setting = str(parent_setting)[:280]
            prompt_version_used = PROMPT_VERSION_PART2
        else:
            context_block = self._build_shared_context(episode, locale_config)
            beat_response = self._run_beat_sheet_step(episode, context_block)
            draft_response = self._run_draft_step(
                episode,
                context_block,
                beat_response.content,
            )
            validated_script, final_response, step3_cost = self._run_critic_with_retry(
                episode=episode,
                context_block=context_block,
                draft_json=draft_response.content,
                locale_config=locale_config,
                is_part2=False,
            )
            validated_script.part_number = 1
            prompt_version_used = PROMPT_VERSION

        validated_script.narrative_mode = "shared_location"
        validated_script.veo_location_prompt = compile_location_plate_prompt(
            validated_script,
            episode.locale,
        )
        validated_script.veo_shots = compile_veo_shots(validated_script, episode.locale)

        episode.headline_card = validated_script.headline_card
        episode.bgm_mood = validated_script.bgm_mood
        episode.script_json = validated_script.model_dump()
        episode.prompt_version = prompt_version_used
        episode.persona_hash = self.persona_hash
        episode.llm_model_id = final_response.model_id
        episode.lease_until = None
        episode.total_cost_micros += (
            beat_response.cost_micros + draft_response.cost_micros + step3_cost
        )

        self.memory_repository.create(
            episode_id=episode.id,
            locale=episode.locale,
            hook_text=validated_script.turns[0].text,
            catchphrases_used=validated_script.catchphrases_used,
            callback_ref=validated_script.callback_ref,
        )
        self.episode_repository.update_status(
            episode=episode,
            new_status_enumerator=EpisodeStatus.SCRIPTED,
            reason=(
                f"Script generated via "
                f"{final_response.provider_name}/{final_response.model_id}"
            ),
            actor="writers_room",
        )
        episode_response = EpisodeDTO.obj_to_dict(episode)
        self.session.commit()
        return episode_response

    def generate_veo_shots_for_episode(self, episode_key: str) -> dict[str, Any]:
        """Enriquece um episódio já roteirizado com direções vivas e prompts Veo 3 (60s+)."""
        episode = self.episode_repository.get_by_key(episode_key)
        if episode is None:
            raise EpisodeNotFound(
                description=f"Episode '{episode_key}' was not found.",
                translation=f"O episódio '{episode_key}' não foi encontrado.",
            )
        if episode.script_json is None:
            raise InvalidEpisodeTransition(
                description=f"Episode '{episode_key}' has no script_json to compile Veo shots.",
                translation=f"O episódio '{episode_key}' não possui roteiro salvo.",
            )

        script = EpisodeScriptSchema.model_validate(episode.script_json)
        needs_scene_enrichment = any(
            not turn.scene_setting or not turn.physical_action for turn in script.turns
        )
        if needs_scene_enrichment:
            try:
                enrichment = self._enrich_veo_directions(episode, script)
                if enrichment.get("narrative_mode") in {"parallel_worlds", "shared_location"}:
                    script.narrative_mode = enrichment["narrative_mode"]
                if enrichment.get("cliffhanger_hook"):
                    script.cliffhanger_hook = str(enrichment["cliffhanger_hook"])[:240]
                if enrichment.get("loop_bridge"):
                    script.loop_bridge = str(enrichment["loop_bridge"])[:240]
                turns_meta = enrichment.get("turns") or []
                meta_by_index = {
                    int(item["index"]): item
                    for item in turns_meta
                    if isinstance(item, dict) and "index" in item
                }
                for turn in script.turns:
                    meta = meta_by_index.get(turn.index)
                    if not meta:
                        continue
                    if not turn.scene_setting and meta.get("scene_setting"):
                        turn.scene_setting = str(meta["scene_setting"])[:280]
                    if not turn.physical_action and meta.get("physical_action"):
                        turn.physical_action = str(meta["physical_action"])[:280]
            except (ProviderCallError, json.JSONDecodeError, KeyError, ValueError) as exc:
                self.logger.warning(
                    "Veo direction enrichment degraded to bible defaults for '%s': %s",
                    episode_key,
                    exc,
                )

        script.narrative_mode = "shared_location"
        script.veo_location_prompt = compile_location_plate_prompt(script, episode.locale)
        script.veo_shots = compile_veo_shots(script, episode.locale)
        episode.script_json = script.model_dump()
        self.session.commit()
        return EpisodeDTO.obj_to_dict(episode)

    def _enrich_veo_directions(
        self,
        episode: Episode,
        script: EpisodeScriptSchema,
    ) -> dict[str, Any]:
        """Pede ao LLM cenários físicos e ações vivas para um roteiro já existente."""
        system_prompt = (
            "You are the 3D Cinematography Director for a Pixar-style satirical economic "
            "debate series. Given an existing script, enrich each turn with concrete, "
            "lived-in real-world visual storytelling (NEVER a static podcast desk!). "
            "ALWAYS use narrative_mode='shared_location' so all 3 characters collide together "
            "in ONE continuous, hyper-realistic everyday location tied to the story (e.g., "
            "Brazilian supermarket aisle, neighborhood cafe, construction sidewalk, or "
            "bank/clinic queue) using waist-up two-shot framing with expressive reactions; "
            "vary the location across episodes rather than jumping locations mid-episode. "
            "For `shared_location`, repeat the EXACT "
            "same `scene_setting` string across every turn. Describe ONE single continuous "
            "physical room (NEVER split-screen, collage, side-by-side, or two locations in "
            "one frame). ALWAYS write `scene_setting` "
            "and `physical_action` in concise ENGLISH even when the episode locale is `pt-BR` "
            "(never Portuguese). NEVER describe clothing/vests/shirts/jackets (wardrobe is "
            "locked by Character Sheets), NEVER mention neon or flashing signs, and keep props "
            "minimal (prefer natural expressive hand gestures — NEVER invent a different "
            "food/table prop on every turn, NEVER use mouth-blocking actions like sipping, "
            "drinking, eating, or laughing, NEVER add unattached furniture/props like gaming "
            "chairs, bowls, bottles, mugs, or smartphones, NEVER write meta-frame words like "
            "'video frame' or 'portrait', and NEVER mention off-screen character names in "
            "`physical_action`). Keep the top frame uncluttered (no giant floating "
            "overhead signs, no floating price tags or floating text labels), and NEVER "
            "include staring crowds, background people reacting, "
            "or vocal reaction words ('gasp', 'cheer', 'crowd shouts'). "
            "Return strict JSON with keys: narrative_mode, "
            "cliffhanger_hook (short teaser for Part 2), loop_bridge (short phrase showing "
            "how the last beat loops into Turn 0), and turns (list of {index, "
            "scene_setting, physical_action} in concise English for Veo 3)."
        )
        payload = {
            "locale": episode.locale,
            "headline_card": script.headline_card,
            "turns": [
                {"index": t.index, "speaker": t.speaker, "emotion": t.emotion, "text": t.text}
                for t in script.turns
            ],
        }
        response = self.llm_chain.generate_json(
            system_prompt=system_prompt,
            user_prompt=json.dumps(payload, ensure_ascii=False),
            temperature=0.5,
            episode_id=episode.id,
        )
        episode.total_cost_micros += response.cost_micros
        return json.loads(response.content)

    def _build_shared_context(self, episode: Episode, locale_config: LocaleConfig) -> str:
        """Monta o pacote de Context Engineering (fatos + elenco + não repetir)."""
        recent_memories = self.memory_repository.get_recent_by_locale(episode.locale, limit=15)
        do_not_repeat = [
            {"hook": mem.hook_text, "catchphrases": mem.catchphrases_used}
            for mem in recent_memories
        ]
        cast_profiles = {}
        addressing_guide = {}
        for persona_id, persona in self.personas.items():
            loc = persona.locales[episode.locale]  # type: ignore[index]
            cast_profiles[persona_id] = {
                "display_name": loc.display_name,
                "archetype": loc.archetype,
                "tone_notes": loc.tone_notes,
                "camaraderie_chassis": persona.camaraderie_chassis,
                "intellectual_lens": persona.intellectual_lens,
                "dominant_flaw": persona.dominant_flaw,
                "allowed_emotions": persona.allowed_emotions,
            }
            addressing_guide[persona_id] = {
                "you_are": loc.display_name,
                "NEVER_call_yourself": [loc.display_name, *loc.roast_nicknames],
                "how_to_address_others": {
                    other_id: {
                        "friendly_name": other.locales[episode.locale].display_name,  # type: ignore[index]
                        "optional_teasing_nicknames": other.locales[episode.locale].roast_nicknames,  # type: ignore[index]
                    }
                    for other_id, other in self.personas.items()
                    if other_id != persona_id
                },
            }

        payload = {
            "locale": episode.locale,
            "language_name": locale_config.language_name,
            "cultural_context": locale_config.cultural_context,
            "forbidden_cliches": locale_config.forbidden_cliches,
            "topic": {
                "title": episode.topic.title,
                "summary": episode.topic.summary,
                "verified_facts": episode.topic.verified_facts,
            },
            "cast": cast_profiles,
            "addressing_and_teasing_guide": addressing_guide,
            "episodic_memory_do_not_repeat": do_not_repeat,
        }
        feedback = AnalyticsController().build_llm_feedback_context(
            locale=episode.locale,
            limit=10,
        )
        if any(feedback.values()):
            payload["audience_and_retention_feedback"] = feedback
        return json.dumps(payload, ensure_ascii=False)

    def _build_part2_context(
        self,
        episode: Episode,
        parent: Episode,
        locale_config: LocaleConfig,
        location_mode: str = "new_payoff",
    ) -> str:
        """Monta contexto serializado de novela a partir da Parte 1."""
        base_payload = json.loads(self._build_shared_context(episode, locale_config))
        parent_script = parent.script_json or {}
        parent_turns = [
            {
                "index": t.get("index"),
                "speaker": t.get("speaker"),
                "text": t.get("text"),
            }
            for t in (parent_script.get("turns") or [])
            if isinstance(t, dict)
        ]
        parent_scene_setting = next(
            (
                t.get("scene_setting")
                for t in (parent_script.get("turns") or [])
                if isinstance(t, dict) and t.get("scene_setting")
            ),
            None,
        )
        parent_part1: dict[str, Any] = {
            "headline_card": parent.headline_card,
            "cliffhanger_hook": parent_script.get("cliffhanger_hook"),
            "callback_ref": parent_script.get("callback_ref"),
            "turns": parent_turns,
        }
        # Higiene de contexto: só expõe cenário da Parte 1 quando `same_location` está ativo.
        if location_mode == "same_location" and parent_scene_setting:
            parent_part1["locked_scene_setting"] = parent_scene_setting
        base_payload["part1_episode"] = parent_part1
        base_payload["part2_brief"] = {
            "location_mode": location_mode,
            "custom_direction": getattr(episode, "continuation_direction", None),
        }
        return json.dumps(base_payload, ensure_ascii=False)

    def _run_part2_beat_sheet_step(
        self,
        episode: Episode,
        context_block: str,
    ) -> LLMResponse:
        """Passo 1 (Parte 2): novelão linear de status e virada de mesa (zero debate)."""
        system_prompt = (
            "You are the Showrunner of a viral Pixar-3D mini-novela (grounded soap-opera "
            "karma drama with ONE clear cause-and-effect storyline).\n"
            "CHARACTERS (NEVER MIX THEIR VOICES):\n"
            "- `intelectual`: Calm, arrogant rich snob defending status/money in plain, "
            "clear sentences (NEVER gibberish numbers like '68 days of margin').\n"
            "- `caotico`: Simple, street-smart everyday worker. Plain spoken popular "
            "language ONLY (ZERO corporate/finance/tech words like DRE, MVP, coworking, "
            "startup, ativos, synergy, leverage).\n"
            "- `ira`: Razor-sharp eyewitness holding concrete receipts. NEVER pitches "
            "hustles and NEVER gives activist speeches.\n"
            "STRICT CONTINUITY & ZERO PLOT BLEED:\n"
            "Continue ONLY the exact bet and trick from `part1_episode.turns[-3:]` "
            "(or `part2_brief.custom_direction`). Lock ONE `exact_bet_amount` (e.g. R$ 500 "
            "or $200) and ONE `single_trick_executed`. NEVER invent unrelated topics or "
            "copy props/plots from examples (no backpacks, jackets, airports, laptops, or "
            "power strips unless Part 1 was actually about them!).\n"
            "BAN fires, smoke, explosions, sirens, police, firefighters, hospitals, and "
            "car interiors. Plan 4 tight, linear acts (8 turns total):\n"
            "- turns 0-1: `intelectual` smugly demands `exact_bet_amount` thinking "
            "`caotico` failed; `caotico` reveals `single_trick_executed` already worked.\n"
            "- turns 2-4: `ira` confirms the concrete result as eyewitness; `intelectual` "
            "scoffs at how cheap it is; `caotico` defends it calmly in plain words.\n"
            "- turns 5-6: Irony reversal — the EXACT rule/fee from Part 1 hits "
            "`intelectual` right now and he has to beg `caotico` for help.\n"
            "- turn 7: `caotico` charges `intelectual` the `exact_bet_amount` upfront.\n"
            "Return JSON with keys: headline_card (punchy chapter title <= 68 chars), "
            "bgm_mood, narrative_mode ('shared_location'), locked_scene_setting (ONE "
            "walkable/table everyday spot in concise ENGLISH; copy "
            "`part1_episode.locked_scene_setting` verbatim if same_location), "
            "exact_bet_amount, single_trick_executed, turns_outline (list of 8 short "
            "cause-and-effect beats), loop_bridge."
        )
        return self.llm_chain.generate_json(
            system_prompt=system_prompt,
            user_prompt=context_block,
            temperature=0.65,
            episode_id=episode.id,
        )

    def _run_part2_draft_step(
        self,
        episode: Episode,
        context_block: str,
        beat_sheet_json: str,
    ) -> LLMResponse:
        """Passo 2 (Parte 2): diálogo linear de novelão com vozes bem separadas."""
        gold_example = GOLD_PART2_NOVELA_FEW_SHOT_BY_LOCALE.get(
            episode.locale,
            GOLD_PART2_NOVELA_FEW_SHOT_BY_LOCALE["en-US"],
        )
        system_prompt = (
            "You are the Dialogue Writer for PART 2 of a viral 3D mini-novela. "
            "Write 8 crisp, linear turns in the target language telling ONE crystal-clear "
            "karma story directly continuing `part1_episode.turns[-3:]`.\n"
            "STRICT RULES (ZERO DEBATE, ZERO PLOT BLEED, CLEAR VOICES):\n"
            "1. FOLLOW ONE LOGICAL SPINE: Use ONLY `exact_bet_amount` and "
            "`single_trick_executed` from BEAT_SHEET. Every turn logically follows the "
            "previous one (never invent side-hustles, random math, or unrelated props).\n"
            "2. NEVER COPY THE EXAMPLE PLOT: Do NOT mention backpacks, jackets, flights, "
            "laptops, or power strips unless Part 1 itself was about them.\n"
            "3. DISTINCT CHARACTER VOICES:\n"
            "   - `intelectual`: polished, smug rich snob; gets desperate in turn 6.\n"
            "   - `caotico`: humble street-smart worker speaking plain popular language "
            "(FORBIDDEN: DRE, MVP, coworking, startup, ativos, margem, conformidade, "
            "ecossistema, equity, synergy, leverage).\n"
            "   - `ira`: sharp eyewitness confirming facts/karma (no preachy lectures).\n"
            "4. ZERO CARTOON SLAPSTICK: No fires, smoke, explosions, sirens, police, "
            "firefighters, hospitals, or car interiors.\n"
            "5. STRICT NAME & NICKNAME HYGIENE: Alternate speakers every turn, bring all "
            "3 in by turn 3, zero parroting of previous turn phrases. NEVER let a "
            "speaker say their own `display_name` or anything in `NEVER_call_yourself` "
            "(even smashed together without spaces!). Max 1-2 teasing nicknames total.\n"
            "6. PACING & VEO 3.1 REALISM: 8 turns (~125-145 total words, 15-18 words per "
            "turn). `headline_card` <= 68 chars, `part_number`: 2, `cliffhanger_hook`: "
            "null, `narrative_mode`: 'shared_location'. Repeat the exact same ENGLISH "
            "`locked_scene_setting` from BEAT_SHEET on every turn (clean everyday room, "
            "NO food/cups/props in the setting description). Write `physical_action` in "
            "concise ENGLISH focused ONLY on facial/hand gestures (NO clothing, NO props, "
            "NO furniture, NO mouth-blocking actions, NO off-screen names, NO crowds).\n"
            "Return JSON matching the script schema.\n\n"
            "GOLD_PART2_STRUCTURE_EXAMPLE (copy ONLY the linear bet -> trick -> reversal "
            "-> payback logic, NEVER its airport/backpack/jacket plot):\n"
            f"{gold_example}"
        )
        user_prompt = f"CONTEXT:\n{context_block}\n\nBEAT_SHEET:\n{beat_sheet_json}"
        return self.llm_chain.generate_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=0.65,
            episode_id=episode.id,
        )

    def _run_beat_sheet_step(self, episode: Episode, context_block: str) -> LLMResponse:
        """Passo 1 (Parte 1): debate factual linear + aposta clara de novela pra P2."""
        system_prompt = (
            "You are the Head Writer of a viral show fusing CLEAR FACTUAL DEBATE with "
            "ADDICTIVE SOAP-OPERA ('novela') STATUS DRAMA.\n"
            "CHARACTERS (NEVER MIX THEIR VOICES):\n"
            "- `intelectual`: Calm, arrogant rich snob defending the corporate/market "
            "side in plain, clear logic (price, profit, VIPs — NO gibberish buzzword "
            "soup). Looks down on `caotico`.\n"
            "- `ira`: Sharp, indignant friend bringing concrete facts/prices from "
            "`verified_facts` to expose `intelectual`'s snobbery. NEVER pitches hustles "
            "or gambiarras (that is ONLY `caotico`'s role).\n"
            "- `caotico`: Simple, street-smart everyday worker speaking plain popular "
            "language ONLY (ZERO business/tech words like DRE, MVP, coworking, startup, "
            "ativos, synergy, leverage).\n"
            "ONE SINGLE CAUSAL THREAD (NO RANDOM METAPHOR JUMPING):\n"
            "Stay strictly inside ONE concrete situation tied to `verified_facts` — NO "
            "random side-jokes about pizzas, grandmas, oxygen, or beach chairs.\n"
            "- Turns 0-4: Fast, visceral factual debate grounded in `verified_facts` "
            "(Turn 0 hooks in 3s with the concrete price/fact — never news-anchor prose).\n"
            "- Turn 5: `caotico` pitches ONE realistic, simple street trick to dodge the "
            "fee/problem from the news.\n"
            "- Turn 6: `intelectual` mocks `caotico` and bets ONE concrete money amount "
            "(`exact_bet_amount`, e.g. R$ 500 or $200) that `caotico` will fail.\n"
            "- Turn 7: `caotico` accepts the bet using that EXACT same trick.\n"
            "`cliffhanger_hook` MUST summarize the EXACT same bet and trick spoken in "
            "turns 5-7 (NEVER invent a different trick!).\n"
            "Return JSON with keys: headline_card (punchy, <= 72 chars, natural target "
            "language, zero English calques), bgm_mood, narrative_mode "
            "('shared_location'), locked_scene_setting (ONE clean standing/table everyday "
            "spot in concise ENGLISH, no food/cups/props), exact_bet_amount, "
            "single_trick_pitched, cliffhanger_hook, loop_bridge, turns_outline (8 short "
            "linked beats)."
        )
        return self.llm_chain.generate_json(
            system_prompt=system_prompt,
            user_prompt=context_block,
            temperature=0.65,
            episode_id=episode.id,
        )

    def _run_draft_step(
        self,
        episode: Episode,
        context_block: str,
        beat_sheet_json: str,
    ) -> LLMResponse:
        """Passo 2 (Parte 1): diálogo linear fundamentado que fecha numa aposta clara."""
        gold_example = GOLD_FEW_SHOT_BY_LOCALE.get(
            episode.locale,
            GOLD_FEW_SHOT_BY_LOCALE["en-US"],
        )
        system_prompt = (
            "You are the Dialogue Writer for PART 1 of a viral debate-novela series. "
            "Write 8 crisp, logical turns in the target language staying inside ONE "
            "single thread tied directly to `verified_facts`.\n"
            "HARD RULES:\n"
            "1. ONE LOGICAL SPINE (NO RANDOM JUMPS): Every turn responds to the previous "
            "turn WITHOUT parroting phrases. No random metaphors (no pizzas, grandmas, "
            "oxygen, beach chairs). Follow `turns_outline` from BEAT_SHEET strictly.\n"
            "2. DISTINCT CHARACTER VOICES:\n"
            "   - `intelectual`: calm, elitist snob using plain business logic (never "
            "gibberish buzzwords, never admitting their side is a scam).\n"
            "   - `ira`: sharp reality-checker citing concrete facts/prices (never "
            "preachy moralizing essays, never pitching hustles).\n"
            "   - `caotico`: humble street-smart worker speaking plain popular language "
            "(FORBIDDEN: DRE, MVP, coworking, startup, ativos, margem, conformidade, "
            "ecossistema, equity, synergy, leverage).\n"
            "3. EXACT BET & CLIFFHANGER SYNC (turns 5-7): Turn 5 pitches "
            "`single_trick_pitched`; Turn 6 bets `exact_bet_amount` against it; Turn 7 "
            "accepts! `cliffhanger_hook` MUST match that exact bet and trick.\n"
            "4. STRICT NAME & NICKNAME HYGIENE: Alternate speakers every turn, bring all "
            "3 in by turn 3. NEVER let a speaker say their own `display_name` or "
            "anything in `NEVER_call_yourself` (even without spaces!). Max 1-2 teasing "
            "nicknames total. Zero English calques in `pt-BR`.\n"
            "5. PACING & VEO 3.1 REALISM: 8 turns (~125-145 total words, 15-18 words per "
            "turn), `headline_card` <= 72 chars, `narrative_mode='shared_location'`, "
            "`part_number=1`. Repeat the exact same ENGLISH `locked_scene_setting` from "
            "BEAT_SHEET on every turn (clean everyday spot, NO food/cups/props in the "
            "setting description). `physical_action` in concise ENGLISH using ONLY "
            "facial/hand acting (NO clothing, NO props, NO furniture, NO mouth-blocking "
            "actions, NO off-screen names, NO crowds). Return JSON.\n\n"
            "GOLD_STRUCTURE_EXAMPLE (copy ONLY the linear debate -> trick -> bet rhythm, "
            "NEVER its airline/backpack/jacket topic):\n"
            f"{gold_example}"
        )
        user_prompt = f"CONTEXT:\n{context_block}\n\nBEAT_SHEET:\n{beat_sheet_json}"
        return self.llm_chain.generate_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=0.65,
            episode_id=episode.id,
        )

    def _run_critic_with_retry(
        self,
        episode: Episode,
        context_block: str,
        draft_json: str,
        locale_config: LocaleConfig,
        is_part2: bool = False,
    ) -> tuple[EpisodeScriptSchema, LLMResponse, int]:
        """Passo 3 (Evaluator-Optimizer + Validation-Guided Retry neuro-simbólico)."""
        allowed_emotions: dict[str, list[str]] = {
            pid: persona.allowed_emotions for pid, persona in self.personas.items()
        }
        display_names_by_speaker: dict[str, str] = {
            pid: persona.locales[episode.locale].display_name  # type: ignore[index]
            for pid, persona in self.personas.items()
        }
        roast_nicknames_by_speaker: dict[str, list[str]] = {
            pid: persona.locales[episode.locale].roast_nicknames  # type: ignore[index]
            for pid, persona in self.personas.items()
        }
        json_schema = json.dumps(
            EpisodeScriptSchema.model_json_schema(),
            ensure_ascii=False,
        )
        cta_example = (
            "'Enzo tá certo ou viajou nessa? Comenta aí! 👇'"
            if episode.locale.lower().startswith("pt")
            else "'Is Brad right or completely out of touch? Drop a comment! 👇'"
        )
        if is_part2:
            system_prompt = self._build_part2_critic_prompt(
                locale_config=locale_config,
                json_schema=json_schema,
            )
        else:
            system_prompt = (
                "You are the Ruthless Script Critic & Formatter. Punch up the satire, cut filler, "
                "remove forbidden_cliches, end on a sharp contradiction (no moral lesson), and "
                "output strict JSON conforming 100% to JSON_SCHEMA below.\n"
                "CRITICAL RULES:\n"
                "1. turns[].index MUST be 0-based sequential integers starting at 0 (0, 1, 2...).\n"
                "2. turns[0].interrupt_prev_ms MUST be 0.\n"
                "3. Write 8 or 9 snappy turns with 14-17 words each so total words across "
                "turns.text "
                "lands around 125-140 (strictly between 120 and 160, max 22 words per turn). Keep "
                "headline_card <= 72 characters so it never truncates on mobile.\n"
                "4. All 3 speakers (intelectual, ira, caotico) MUST speak using ONLY their "
                "allowed_emotions from CONTEXT, strictly alternating speakers on every turn.\n"
                "5. reaction_cutaway MUST be null or {\"speaker\", \"emotion\", \"duration_ms\"}.\n"
                "6. Include at least 2 turns (index >= 1) with interrupt_prev_ms between 120 "
                "and 240, and 1 or 2 non-null reaction_cutaway moments.\n"
                "7. Keep turns 0 and 1 free of heavy profanity (YouTube Ad-Friendly opening).\n"
                "8. Follow the 4-beat substantive debate + strategic banter rule: target the news "
                "and give intelectual & ira genuinely sharp arguments; use friendly display_names "
                "naturally to address other speakers; reserve at most 1-2 teasing nicknames from "
                "addressing_and_teasing_guide.how_to_address_others across the WHOLE script (for a "
                "mid-debate pivot hook or the final punchline). NEVER let any speaker say their "
                "own "
                "display_name or anything in their NEVER_call_yourself list. Keep JSON speaker "
                "values strictly 'intelectual', 'ira', or 'caotico'.\n"
                "9. Turn 0 MUST be an acidic, scroll-stopping spoken hook (REJECT and rewrite any "
                "dry headline-reading or TV news-anchor opener — the headline card is already on "
                "screen!) that still embeds the concrete fact. NEVER allow two consecutive turns "
                "by the same speaker. Keep dialogue crisp and spoken (no corporate essay fluff, no "
                "broken English-in-Portuguese calques like 'o shopping capabilities', no repeating "
                "crutch words like 'boleto').\n"
                "10. Conversational Continuity & Character Integrity: audit EVERY adjacent pair "
                "(turn[i-1], turn[i]) to confirm turn[i] directly advances or clashes with the "
                "MEANING of turn[i-1] WITHOUT parroting/repeating phrases from turn[i-1] (rewrite "
                "any turn that opens by echoing the previous speaker's words, and ensure all 3 "
                "cast members appear within turns 0-3). Catch and fix "
                "phantom [0]->[1] accusations (where turn[1] attacks a spin turn[0] never made), "
                "any isolated tweet-like non-sequitur, any broken-persona line (e.g. intelectual "
                "admitting their own side is 'sem ética' / 'unethical' / 'scam'), and any "
                "`caotico` "
                "line that sounds like a serious `ira` protest speech instead of a funny loophole "
                "or absurd hustle.\n"
                "11. Comedic Blackout & Transcreation: if the final turn is a serious or "
                "moralizing speech from `ira` (e.g. 'fome alheia', 'o povo sofre', 'destroying "
                "lives') instead of a laugh-out-loud punchline, rewrite the finale as a sharp "
                "comedic callback (ideally from `caotico` or an ironic `intelectual` self-own). In "
                "`pt-BR`, replace any stiff English calques in `headline_card` or turns (e.g. "
                "'vegetais festivos', 'legumes festivos', 'não-natalino', 'amor de marca') with "
                "natural spoken Brazilian Portuguese, and replace invented vocatives like "
                "'vizinho' "
                "with the peer's real `display_name`.\n"
                "12. YouTube Packaging (`youtube_title` & `engagement_cta`): set `youtube_title` "
                "to a punchy, curiosity-driven YouTube Shorts title (45-68 chars, NO '#Shorts' "
                f"tag, 100% in {locale_config.language_name} highlighting the characters' "
                "clash — "
                "NOT a dry newspaper headline). Set `engagement_cta` to 1 short provocative "
                "question "
                f"100% in {locale_config.language_name} (ZERO words from any other language) to "
                f"spark comments (e.g. {cta_example}).\n"
                "13. Grounded 3D Cinema & Loop Direction: set `narrative_mode` strictly to "
                "'shared_location', preserve `part_number` (1 or 2), "
                "`cliffhanger_hook` (Part 2 teaser), `loop_bridge` (how the finale loops back "
                "into Turn 0), and concise English `scene_setting` + `physical_action` on every "
                "turn (lived-in real environments tied to the news, NEVER a static podcast desk, "
                "written strictly in ENGLISH even for `pt-BR` episodes, identical `scene_setting` "
                "across all turns in `shared_location`, ONE single continuous physical room "
                "(NEVER split-screen, collage, or two locations in one frame), NO clothing "
                "descriptions, NO neon/flashing "
                "signs, natural expressive gestures without inventing random props per turn, "
                "NO mouth-blocking actions (no sipping/drinking/eating/laughing), NO unattached "
                "furniture/props (gaming chairs, bowls, bottles, mugs, smartphones), NO 'video "
                "frame'/'portrait' artifacts, NO off-screen character names in `physical_action`, "
                "clean uncluttered top frame (no floating price tags or floating text labels), "
                "and ZERO staring crowds, background people reacting, or 'gasp'/'cheer' cues). "
                "Leave `veo_shots` as [] (it is compiled deterministically after validation).\n"
                f"JSON_SCHEMA:\n{json_schema}"
            )
        

        feedback_error: str | None = None
        last_candidate_json = draft_json
        accumulated_cost_micros = 0

        for _attempt in range(MAX_VALIDATION_RETRIES + 1):
            user_prompt = f"CONTEXT:\n{context_block}\n\nCANDIDATE_SCRIPT:\n{last_candidate_json}"
            if feedback_error is not None:
                user_prompt += (
                    f"\n\nPREVIOUS_OUTPUT_REJECTED_BY_VALIDATOR:\n{feedback_error}\n"
                    "Fix the exact violation above while keeping the comedy sharp."
                )

            response = self.llm_chain.generate_json(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=0.3,
                episode_id=episode.id,
            )
            accumulated_cost_micros += response.cost_micros
            last_candidate_json = response.content

            validation_result = self._validate_candidate(
                raw_json=response.content,
                forbidden_cliches=locale_config.forbidden_cliches,
                allowed_emotions=allowed_emotions,
                display_names_by_speaker=display_names_by_speaker,
                roast_nicknames_by_speaker=roast_nicknames_by_speaker,
                locale=episode.locale,
            )
            if isinstance(validation_result, EpisodeScriptSchema):
                return validation_result, response, accumulated_cost_micros

            feedback_error = validation_result
            self.logger.warning("Critic output rejected by symbolic validator: %s", feedback_error)

        raise ScriptBudgetViolated(
            description=f"Writers' Room failed validation after retries: {feedback_error}",
            translation=f"Sala de Roteiro falhou na validação após retentativas: {feedback_error}",
        )

    @staticmethod
    def _build_part2_critic_prompt(
        locale_config: LocaleConfig,
        json_schema: str,
    ) -> str:
        """Constrói o prompt do Crítico/Formatter específico para Parte 2 (novela)."""
        cta_example = (
            "'O Enzo mereceu ou o Carlão passou do limite? Comenta aí! 👇'"
            if locale_config.locale.lower().startswith("pt")
            else "'Did Brad deserve that or did Steve go too far? Drop a comment! 👇'"
        )
        return (
            "You are the Ruthless Novela Showrunner & JSON Formatter for PART 2. "
            "Ensure this script plays as an ADDICTIVE, GROUNDED STATUS & KARMA NOVELA "
            "(NOT a news debate, NOT a podcast recap, NOT cartoon slapstick with fires, "
            "smoke, police, firefighters, or hospitals). Output strict valid JSON "
            "conforming 100% to JSON_SCHEMA.\n"
            "CRITICAL RULES:\n"
            "1. turns[].index MUST be 0-based sequential integers (0, 1, 2...).\n"
            "2. turns[0].interrupt_prev_ms MUST be 0.\n"
            "3. Write 8 or 9 snappy turns with 14-17 words each so total words across "
            "turns.text lands around 125-145 (strictly between 120 and 160, max 22 "
            "words per turn). Keep headline_card <= 68 chars as a punchy novela chapter "
            "title (NOT a newspaper headline).\n"
            "4. All 3 speakers (intelectual, ira, caotico) MUST speak using ONLY "
            "their allowed_emotions from CONTEXT, strictly alternating speakers on "
            "every turn and bringing all 3 in within turns 0-3.\n"
            "5. reaction_cutaway MUST be null or "
            '{"speaker", "emotion", "duration_ms"}.\n'
            "6. Include at least 2 turns (index >= 1) with interrupt_prev_ms between "
            "120 and 240, and 1 or 2 non-null reaction_cutaway moments.\n"
            "7. Keep turns 0 and 1 free of heavy profanity (YouTube Ad-Friendly).\n"
            "8. NOVELA & VOICE AUDIT: Turn 0 opens mid-confrontation with the exact bet "
            "and money amount from Part 1 (ZERO unrelated plots, ZERO backpacks/airports/"
            "laptops/power strips unless Part 1 was about them). Ensure `caotico` uses "
            "ZERO tech/MBA jargon, `ira` makes ZERO preachy speeches and never pitches "
            "hustles, and `intelectual` speaks clear elitist snobbery (never gibberish "
            "number salad). Turn 7 delivers a cold instant-karma reversal matching the "
            "exact bet amount. Zero adjacent turn parroting.\n"
            "9. STRICT SELF-REF & NICKNAME AUDIT: Check EVERY turn against "
            "addressing_and_teasing_guide — NEVER let any speaker say their own "
            "display_name or anything in their NEVER_call_yourself list (even merged "
            "without spaces)! Max 1-2 teasing nicknames across the whole script. No "
            "English calques in `pt-BR`.\n"
            "10. Packaging: set `part_number` to 2, `cliffhanger_hook` to null, "
            "`youtube_title` (45-68 chars, NO '#Shorts', 100% in "
            f"{locale_config.language_name}, highlighting the Part 2 karma twist), "
            "and `engagement_cta` (1 short question judging the characters' clash/karma "
            f"in {locale_config.language_name} — NOT Part 1's news question, e.g. "
            f"{cta_example}).\n"
            "11. Spatial & Veo 3.1 Realism: `narrative_mode='shared_location'`, "
            "identical ENGLISH-only `scene_setting` across ALL turns (ONE continuous "
            "standing/table everyday room — NEVER car interior, NEVER split-screen/"
            "collage), and ALL dialogue must physically fit inside that exact spot. "
            "`physical_action` in concise ENGLISH (expressive face/hand acting ONLY; "
            "NO clothing, NO neon/flashing signs, NO mouth-blocking actions, NO props/"
            "furniture like phones, wallets, cash, coins, cups, bottles, tools, "
            "extinguishers, cords, smoke, brooms, chairs; NO off-screen character "
            "names, NO floating text/price tags, NO crowds or 'gasp'/'cheer'). Leave "
            "`veo_shots` as [].\n"
            f"JSON_SCHEMA:\n{json_schema}"
        )

    @staticmethod
    def _validate_candidate(
        raw_json: str,
        forbidden_cliches: list[str],
        allowed_emotions: dict[str, list[str]],
        display_names_by_speaker: dict[str, str] | None = None,
        roast_nicknames_by_speaker: dict[str, list[str]] | None = None,
        locale: str = "pt-BR",
    ) -> EpisodeScriptSchema | str:
        """Executa validação JSON + Pydantic + manchete + calques + travas de persona."""
        try:
            parsed = json.loads(raw_json)
            script = EpisodeScriptSchema.model_validate(parsed)
        except (json.JSONDecodeError, ValidationError) as err:
            return str(err)

        headline_len = len(script.headline_card.strip())
        if headline_len > MAX_HEADLINE_CARD_CHARS:
            return (
                f"headline_card is {headline_len} chars (max {MAX_HEADLINE_CARD_CHARS}). "
                "Shorten headline_card into a punchy mobile headline <= 72 characters."
            )

        if locale.lower().startswith("pt"):
            all_pt_text = " ".join(
                [script.headline_card.lower(), *(turn.text.lower() for turn in script.turns)]
            )
            calques_found = [
                phrase for phrase in PT_BR_FORBIDDEN_CALQUES if phrase in all_pt_text
            ]
            if calques_found:
                return (
                    f"Literal English calques found in pt-BR: {calques_found}. "
                    "Rewrite them into natural spoken Brazilian Portuguese."
                )

        if locale.lower().startswith("en"):
            packaging_en_text = " ".join(
                [
                    (script.youtube_title or "").lower(),
                    (script.engagement_cta or "").lower(),
                ]
            )
            pt_leaks = [
                marker
                for marker in EN_US_FORBIDDEN_PT_MARKERS
                if marker in packaging_en_text
            ]
            if pt_leaks:
                return (
                    f"Portuguese text leaked into en-US packaging: {pt_leaks}. "
                    "Rewrite youtube_title and engagement_cta 100% in natural American English."
                )

        cliches = script.find_forbidden_cliches(forbidden_cliches)
        if cliches:
            return f"Forbidden clichés found: {cliches}. Remove them completely."

        emotion_errors = script.find_invalid_persona_emotions(allowed_emotions)
        if emotion_errors:
            return "; ".join(emotion_errors)

        opening_profanity = script.find_opening_profanity()
        if opening_profanity:
            return (
                f"Heavy profanity in opening turns (0-1) hurts monetization: "
                f"{opening_profanity}. Rewrite turns 0-1 with sharp irony instead."
            )

        parroting_errors = script.find_adjacent_parroting_violations()
        if parroting_errors:
            return "; ".join(parroting_errors)

        if display_names_by_speaker and roast_nicknames_by_speaker:
            self_ref_errors = script.find_self_reference_violations(
                display_names_by_speaker=display_names_by_speaker,
                roast_nicknames_by_speaker=roast_nicknames_by_speaker,
            )
            if self_ref_errors:
                return "; ".join(self_ref_errors)

            collapsed_self_refs: list[str] = []
            for turn in script.turns:
                collapsed_text = re.sub(r"[\s\-]+", "", turn.text.lower())
                for nickname in roast_nicknames_by_speaker.get(turn.speaker, []):
                    collapsed_nick = re.sub(r"[\s\-]+", "", nickname.strip().lower())
                    if collapsed_nick and collapsed_nick in collapsed_text:
                        collapsed_self_refs.append(
                            f"Turn {turn.index}: speaker '{turn.speaker}' used their own "
                            f"roast nickname '{nickname}' (even merged without spaces). "
                            "Never use a speaker's own nickname."
                        )
            if collapsed_self_refs:
                return "; ".join(collapsed_self_refs)

            roast_budget_errors = script.find_excessive_roasts(
                roast_nicknames_by_speaker=roast_nicknames_by_speaker,
            )
            if roast_budget_errors:
                return "; ".join(roast_budget_errors)

        caotico_jargon_errors: list[str] = []
        for turn in script.turns:
            if turn.speaker != "caotico":
                continue
            text_lower = turn.text.lower()
            for term in CAOTICO_FORBIDDEN_JARGON:
                if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text_lower):
                    caotico_jargon_errors.append(
                        f"Turn {turn.index}: speaker 'caotico' used corporate/finance "
                        f"jargon '{term}'. 'caotico' is a simple everyday worker — "
                        "rewrite in plain popular everyday speech without business/tech "
                        "buzzwords."
                    )
                    break
        if caotico_jargon_errors:
            return "; ".join(caotico_jargon_errors)

        return script