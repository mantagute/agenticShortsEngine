"""Sala de Roteiro Agêntica em 3 passos (Beat Sheet -> Draft -> Crítico/Punch-Up).

Combina Prompt Chaining, Memória Episódica (CoALA), ancoragem factual (Grounding)
e Validation-Guided Retry neuro-simbólico sobre `EpisodeScriptSchema`.
"""

import json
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

PROMPT_VERSION = "writers_room_v5.0"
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

GOLD_FEW_SHOT_BY_LOCALE: dict[str, str] = {
    "pt-BR": (
        "[0] ira: Enzo, agora tão cobrando vinte reais por hora só pra abrir o notebook "
        "na cafeteria?\n"
        "[1] intelectual: Não é abuso nenhum, Sol. Eles só estão monetizando o metro "
        "quadrado ocioso com inteligência.\n"
        "[2] ira: Monetizando o metro quadrado, Enzo? O sujeito já pagou vinte e cinco reais "
        "num café que esfriou.\n"
        "[3] caotico: E ainda tem que pedir licença pra usar a tomada como se estivesse "
        "roubando energia do vizinho.\n"
        "[4] intelectual: Viu? O mercado filtra quem gera valor. Quem reclama da taxa devia "
        "faturar mais por hora sentada.\n"
        "[5] ira: Beleza, coach de LinkedIn. Então quem trabalha lá em pé no balcão ganha "
        "desconto ou paga aluguel?\n"
        "[6] intelectual: Em pé não ocupa cadeira, então a produtividade sobe e o giro de mesa "
        "melhora imediatamente.\n"
        "[7] caotico: Show, amanhã eu vou lá com um notebook desligado só pra ocupar a mesa "
        "e pedir água."
    ),
    "en-US": (
        "[0] ira: Brad, they are really charging ten bucks an hour just to open a laptop "
        "at a cafe?\n"
        "[1] intelectual: That is not greed, River. They are just pricing idle square "
        "footage like any smart business.\n"
        "[2] ira: Pricing square footage, Brad? People already paid nine dollars for a "
        "lukewarm latte in a paper cup.\n"
        "[3] caotico: And they still guard the wall outlets like you are siphoning "
        "electricity straight off the grid.\n"
        "[4] intelectual: Exactly, scarcity filters signal. If ten bucks hurts your margin, "
        "raise your hourly rate first.\n"
        "[5] ira: Sure, LinkedIn lunatic. So if I answer emails standing at the counter, "
        "do I get equity?\n"
        "[6] intelectual: Standing frees the chair, speeds up table turnover, and doubles "
        "revenue per foot every single morning.\n"
        "[7] caotico: Great, tomorrow I am bringing a dead laptop and ordering tap water "
        "just to ruin their spreadsheet."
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

    def generate_for_episode(self, episode_key: str) -> dict[str, Any]:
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
        context_block = self._build_shared_context(episode, locale_config)

        beat_response = self._run_beat_sheet_step(episode, context_block)
        draft_response = self._run_draft_step(episode, context_block, beat_response.content)
        validated_script, final_response, step3_cost = self._run_critic_with_retry(
            episode=episode,
            context_block=context_block,
            draft_json=draft_response.content,
            locale_config=locale_config,
        )

        validated_script.narrative_mode = "shared_location"
        validated_script.veo_location_prompt = compile_location_plate_prompt(
            validated_script,
            episode.locale,
        )
        validated_script.veo_shots = compile_veo_shots(validated_script, episode.locale)

        episode.headline_card = validated_script.headline_card
        episode.bgm_mood = validated_script.bgm_mood
        episode.script_json = validated_script.model_dump()
        episode.prompt_version = PROMPT_VERSION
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
            reason=f"Script generated via {final_response.provider_name}/{final_response.model_id}",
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

    def _run_beat_sheet_step(self, episode: Episode, context_block: str) -> LLMResponse:
        """Passo 1 (Prompt Chaining): escada única de diálogo encadeado nos fatos."""
        system_prompt = (
            "You are the Head Writer of a smart satirical debate show starring 3 witty friends "
            "(intelectual, ira, caotico). Build a JSON beat sheet grounded strictly in "
            "verified_facts. Never repeat hooks from episodic_memory.\n"
            "Plan ONE single, cohesive, escalating conversation (NOT disconnected jokes):\n"
            "1. single_thread_premise: Turn 0 MUST be an acidic, scroll-stopping 0-3s hook "
            "(NEVER read the headline like a TV news anchor — the headline card is already "
            "on screen!). Open in medias res with a sharp reaction, provocative challenge to "
            "a peer, or visceral contrast that STILL embeds the concrete news fact plainly "
            "(no profanity, no vague buzzwords). Vary the opener across episodes: `ira` "
            "challenging `intelectual` with disbelief, `intelectual` dropping a shameless "
            "hot take defending the absurd news, or `caotico` reacting with an absurd "
            "shortcut (always keeping Turn 1 grounded in what Turn 0 actually said).\n"
            "2. play_it_straight_angle: how intelectual genuinely believes and defends the "
            "corporate/market spin with a straight face (never admitting wrongdoing).\n"
            "3. relay_chain: ordered list of 8-9 beats where EACH beat explicitly states "
            "how it escalates, challenges, or twists the MEANING of the previous turn with "
            "a FRESH angle (NEVER parroting/repeating the previous speaker's phrase). Ensure "
            "all 3 speakers (intelectual, ira, caotico) enter by Turn 3 so caotico does not "
            "sit silent for half the episode.\n"
            "4. mid_tease_hook: where ONE playful teasing nickname lands mid-conversation "
            "attached directly to the point being argued.\n"
            "5. callback_blackout: MUST be a funny, laugh-out-loud comedic punchline that "
            "directly pays off an earlier claim from the same thread — strongly preferring "
            "`caotico` pitching a ridiculous loophole/callback or `intelectual` accidentally "
            "exposing their own hypocrisy. NEVER a serious or preachy moral speech from `ira`.\n"
            "6. serialized_novela_direction: design a 60s+ grounded economic mini-drama "
            "(NOT generic AI slop). ALWAYS set narrative_mode='shared_location' (all 3 "
            "characters colliding in ONE single continuous real-world spot tied to the "
            "news — never split-screen, never parallel_worlds). Also plan cliffhanger_hook "
            "(setup for Part 2) and loop_bridge (how "
            "the final beat flows seamlessly back into Turn 0 for infinite replay loop).\n"
            "Return JSON with keys: headline_card (punchy, <= 72 chars, 100% natural in the "
            "target language with zero English calques), bgm_mood, narrative_mode, "
            "cliffhanger_hook, loop_bridge, single_thread_premise, play_it_straight_angle, "
            "relay_chain, mid_tease_hook, callback_blackout."
        )
        return self.llm_chain.generate_json(
            system_prompt=system_prompt,
            user_prompt=context_block,
            temperature=0.8,
            episode_id=episode.id,
        )

    def _run_draft_step(
        self,
        episode: Episode,
        context_block: str,
        beat_sheet_json: str,
    ) -> LLMResponse:
        """Passo 2 (Prompt Chaining): diálogo encadeado com few-shot e Play It Straight."""
        gold_example = GOLD_FEW_SHOT_BY_LOCALE.get(
            episode.locale,
            GOLD_FEW_SHOT_BY_LOCALE["en-US"],
        )
        system_prompt = (
            "You are the Dialogue Writer. Write a fast-paced 8 or 9 turn debate in the target "
            "language as 3 witty friends actually LISTENING to each other at a table — NOT "
            "8 isolated tweets. All 3 speakers (intelectual, ira, caotico) must speak.\n"
            "HARD COMEDY & CONTINUITY RULES:\n"
            "1. CONVERSATIONAL RELAY: Every turn i >= 1 MUST react to the MEANING or "
            "implication of turn i - 1 with a fresh escalation, counter-example, or absurd "
            "twist — NEVER parrot or start a turn by repeating a phrase from turn i - 1 "
            "(e.g. ban 'Friction removal?', 'Scale my mindset?', 'Intermittent fasting...'). "
            "Bring all 3 speakers into turns 0-3. NEVER drop unrelated side-topics (like "
            "random bills/taxes nobody brought up) and NEVER ignore what the previous speaker "
            "just said.\n"
            "2. PLAY IT STRAIGHT: intelectual MUST genuinely believe their corporate/market "
            "spin — NEVER break character by calling their own side 'sem ética', 'unethical', "
            "or a 'scam'. The comedy comes from their straight-faced confidence.\n"
            "3. ESCALATING SINGLE THREAD: Build ONE unified comedic situation across all 8-9 "
            "turns that culminates in a sharp callback blackout paying off an earlier claim.\n"
            "4. ACIDIC 0-3s HOOK (NO NEWS-ANCHOR READING): The headline card is already "
            "visible on screen, so NEVER open Turn 0 by stiffly reading the news summary. "
            "Launch in medias res with a sharp, provocative, acidic first line aimed straight "
            "at the absurdity (e.g. calling out a peer by name with disbelief, a smug corporate "
            "hot take, or an outrageous loophole) while weaving in the concrete fact so viewers "
            "get the context in 3 seconds.\n"
            "5. Alternate speakers on EVERY turn (NEVER two consecutive turns by the same "
            "speaker).\n"
            "6. Write natural spoken bar-table dialogue (punchy, rhythmic, real Brazilian "
            "Portuguese / American English) — ban slide-deck/essay prose, ban awkward "
            "untranslated English chunks in Portuguese (like 'o shopping capabilities'), and "
            "avoid repeating crutch words (like 'boleto') across multiple turns.\n"
            "7. Use each other's friendly display_name naturally (2-3 times) instead of "
            "generic 'você'/'you' or invented vocatives like 'vizinho'. Use at most 1 or 2 "
            "playful teasing nicknames across the ENTIRE script, placed strategically as a "
            "mid-debate pivot hook or finale punchline. Follow addressing_and_teasing_guide "
            "STRICTLY: NEVER let a speaker say their own display_name or anything inside their "
            "NEVER_call_yourself list.\n"
            "8. NO PHANTOM REPLIES: Turn i may ONLY quote or react to something actually spoken "
            "in Turn i - 1 (never accuse Turn 0 of calling something 'brilliant' if Turn 0 only "
            "stated the fact). Rotate who opens Turn 0 (`ira`, `intelectual`, or `caotico`) so "
            "every video does not start the same way.\n"
            "9. STRICT `caotico` VOICE: `caotico` NEVER gives serious social protests or "
            "activist complaints like `ira`; `caotico` always hijacks the logic for a hilarious "
            "personal loophole, lazy shortcut, or absurd hustle.\n"
            "10. COMEDIC BLACKOUT ENDING: The final turn MUST end on a genuine joke/ironic "
            "punchline (prefer `caotico` or an `intelectual` self-own), NEVER a tragic or "
            "preachy speech from `ira` (no 'fome alheia', 'o povo sofre', 'destroying lives').\n"
            "11. TRANSCREATION, NOT TRANSLATION: For `pt-BR`, write natural spoken Brazilian "
            "Portuguese in BOTH `headline_card` AND every turn — never literal English calques "
            "like 'vegetais festivos', 'legumes festivos', 'não-natalino', or 'amor de marca'.\n"
            "12. Keep headline_card punchy and <= 72 characters. Keep the JSON speaker field "
            "strictly 'intelectual', 'ira', or 'caotico'. Aim for 8-9 snappy turns (~125-145 "
            "total words, 14-17 words per turn) so 8s Veo clips cross 60s+ for TikTok "
            "monetization. Also include top-level `narrative_mode` (ALWAYS "
            "'shared_location' — one continuous lived-in everyday location per episode with "
            "two-shot framing and authentic local context, varying locations from episode "
            "to episode), `part_number` (1), "
            "`cliffhanger_hook`, `loop_bridge`, and "
            "on EVERY turn include concise ENGLISH-only `scene_setting` + `physical_action` "
            "(even for `pt-BR` episodes — NEVER Portuguese!) showing the characters LIVING "
            "the news (never a static podcast desk!). In `shared_location`, repeat the EXACT "
            "same `scene_setting` string on every turn. Describe ONE single continuous "
            "physical room (NEVER split-screen, collage, side-by-side, or two locations in "
            "one frame). NEVER describe clothing/vests/jackets "
            "(locked by Character Sheets), NEVER mention neon/flashing signs, and use natural "
            "expressive hand gestures (NEVER invent a different food/table prop per turn, "
            "NEVER use mouth-blocking actions like sipping/drinking/eating/laughing, NEVER add "
            "unattached furniture/props like gaming chairs, bowls, bottles, mugs, or "
            "smartphones, NEVER write 'video frame' or 'portrait', and NEVER mention off-screen "
            "character names in `physical_action`). "
            "Keep clean top headroom (no floating overhead signs, no floating price tags or "
            "floating text labels), and NEVER "
            "staring crowds, background people reacting, or words like "
            "'gasp'/'cheer'/'crowd shouts'. "
            "Return JSON.\n\n"
            "GOLD_RHYTHM_EXAMPLE (copy ONLY the conversational relay, continuity, and spoken "
            "rhythm — NEVER reuse its topic or jokes):\n"
            f"{gold_example}"
        )
        user_prompt = f"CONTEXT:\n{context_block}\n\nBEAT_SHEET:\n{beat_sheet_json}"
        return self.llm_chain.generate_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=0.8,
            episode_id=episode.id,
        )

    def _run_critic_with_retry(
        self,
        episode: Episode,
        context_block: str,
        draft_json: str,
        locale_config: LocaleConfig,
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
        system_prompt = (
            "You are the Ruthless Script Critic & Formatter. Punch up the satire, cut filler, "
            "remove forbidden_cliches, end on a sharp contradiction (no moral lesson), and "
            "output strict JSON conforming 100% to JSON_SCHEMA below.\n"
            "CRITICAL RULES:\n"
            "1. turns[].index MUST be 0-based sequential integers starting at 0 (0, 1, 2...).\n"
            "2. turns[0].interrupt_prev_ms MUST be 0.\n"
            "3. Write 8 or 9 snappy turns with 14-17 words each so total words across turns.text "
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
            "mid-debate pivot hook or the final punchline). NEVER let any speaker say their own "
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
            "admitting their own side is 'sem ética' / 'unethical' / 'scam'), and any `caotico` "
            "line that sounds like a serious `ira` protest speech instead of a funny loophole "
            "or absurd hustle.\n"
            "11. Comedic Blackout & Transcreation: if the final turn is a serious or "
            "moralizing speech from `ira` (e.g. 'fome alheia', 'o povo sofre', 'destroying "
            "lives') instead of a laugh-out-loud punchline, rewrite the finale as a sharp "
            "comedic callback (ideally from `caotico` or an ironic `intelectual` self-own). In "
            "`pt-BR`, replace any stiff English calques in `headline_card` or turns (e.g. "
            "'vegetais festivos', 'legumes festivos', 'não-natalino', 'amor de marca') with "
            "natural spoken Brazilian Portuguese, and replace invented vocatives like 'vizinho' "
            "with the peer's real `display_name`.\n"
            "12. YouTube Packaging (`youtube_title` & `engagement_cta`): set `youtube_title` "
            "to a punchy, curiosity-driven YouTube Shorts title (45-68 chars, NO '#Shorts' "
            f"tag, 100% in {locale_config.language_name} highlighting the characters' clash — "
            "NOT a dry newspaper headline). Set `engagement_cta` to 1 short provocative question "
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
                temperature=0.4,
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

            roast_budget_errors = script.find_excessive_roasts(
                roast_nicknames_by_speaker=roast_nicknames_by_speaker,
            )
            if roast_budget_errors:
                return "; ".join(roast_budget_errors)

        return script