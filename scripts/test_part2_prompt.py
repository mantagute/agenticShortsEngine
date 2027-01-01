"""Dry-run de prompt Parte 1 (Debate-Novela) e Parte 2 (Virada de Mesa) no LLM real.

Uso:
    .venv/bin/python scripts/test_part2_prompt.py
    .venv/bin/python scripts/test_part2_prompt.py --full-chain
    .venv/bin/python scripts/test_part2_prompt.py --full-chain --locale en-US
    .venv/bin/python scripts/test_part2_prompt.py --episode-key <PART1_UUID>
    .venv/bin/python scripts/test_part2_prompt.py --direction "Carlão cobra o triplo do Enzo"
"""

import argparse
import json
import sys
from pathlib import Path
from types import SimpleNamespace

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.controllers.llm_factory import build_llm_provider_chain  # noqa: E402
from src.controllers.writers_room import WritersRoomController  # noqa: E402
from src.database import Context, SessionLocal, request_context_var  # noqa: E402
from src.engines.veo_prompt_compiler import (  # noqa: E402
    compile_location_plate_prompt,
    compile_veo_shots,
)
from src.repositories.episode_repository import EpisodeRepository  # noqa: E402

SAMPLE_PART1_PT_BR = {
    "headline_card": "Empresa cobra taxa de assinatura para aquecer banco do carro",
    "cliffhanger_hook": (
        "Enzo aposta mil reais que Carlão não aguenta o frio sem pagar a assinatura da montadora."
    ),
    "callback_ref": "assinatura mensal para esquentar o banco",
    "turns": [
        {
            "index": 0,
            "speaker": "ira",
            "text": (
                "Enzo, a montadora agora cobra mensalidade pra ligar o aquecedor "
                "do banco que já veio no carro?"
            ),
            "scene_setting": (
                "Warm neighborhood Brazilian corner cafe with wooden tables and sunlit window"
            ),
        },
        {
            "index": 1,
            "speaker": "intelectual",
            "text": (
                "Quem tem dinheiro paga o conforto, Sol. Não é abuso nenhum cobrar "
                "pelo calor nos meses de frio."
            ),
        },
        {
            "index": 2,
            "speaker": "caotico",
            "text": (
                "Pois eu não dou um centavo. Já boto uma manta térmica no banco e "
                "ainda ganho gorjeta na corrida."
            ),
        },
        {
            "index": 3,
            "speaker": "intelectual",
            "text": (
                "Aposto mil reais que nenhum passageiro entra no seu carro improvisado "
                "na frente da minha empresa, Carlão."
            ),
        },
    ],
}

SAMPLE_PART1_EN_US = {
    "headline_card": "Automaker locks heated car seats behind a monthly subscription",
    "cliffhanger_hook": (
        "Brad bets five hundred bucks Steve cannot beat the $18/month seat heater fee."
    ),
    "callback_ref": "heated seat paywall",
    "turns": [
        {
            "index": 0,
            "speaker": "ira",
            "text": (
                "Brad, this automaker is really charging eighteen bucks a month "
                "to unlock seat heaters already inside the car?"
            ),
            "scene_setting": "Sunlit neighborhood coffee shop with wooden counter and brick wall",
        },
        {
            "index": 1,
            "speaker": "intelectual",
            "text": (
                "People who afford luxury pay for comfort, River. Charging monthly "
                "for warmth is just smart pricing."
            ),
        },
        {
            "index": 2,
            "speaker": "caotico",
            "text": (
                "Watch me keep my cash, bring a heated blanket from home, and "
                "charge riders five bucks extra."
            ),
        },
        {
            "index": 3,
            "speaker": "intelectual",
            "text": (
                "I bet five hundred bucks no client of mine ever steps into your "
                "cheap setup, Steve."
            ),
        },
    ],
}

FULL_CHAIN_TOPICS: dict[str, dict[str, object]] = {
    "pt-BR": {
        "title": "Restaurantes batem recorde de 790 falências e testam taxa por hora na mesa",
        "summary": (
            "Com custos altos e 790 pedidos de falência em 2026, redes passam a cobrar "
            "taxa extra por permanência prolongada na mesa."
        ),
        "verified_facts": [
            "O setor registrou recorde de 790 pedidos de falência em 2026.",
            "Restaurantes passam a testar taxa de permanência por hora para girar mesas.",
        ],
    },
    "en-US": {
        "title": "Restaurant bankruptcies hit 790 filings as chains test table-stay fees",
        "summary": (
            "Amid a record 790 restaurant bankruptcy filings, some chains test hourly "
            "table-stay fees to speed up table turnover."
        ),
        "verified_facts": [
            "Restaurant bankruptcy filings hit a record 790 cases in 2026.",
            "Some chains are testing hourly fees for diners lingering at tables.",
        ],
    },
}


def _build_dummy_pair(
    locale: str,
    direction: str | None,
) -> tuple[SimpleNamespace, SimpleNamespace]:
    sample = SAMPLE_PART1_PT_BR if locale == "pt-BR" else SAMPLE_PART1_EN_US
    topic = SimpleNamespace(
        title=sample["headline_card"],
        summary=sample["headline_card"],
        verified_facts=[sample["headline_card"]],
    )
    parent = SimpleNamespace(
        id=None,
        episode_key="sample-part1",
        locale=locale,
        headline_card=sample["headline_card"],
        script_json=sample,
        topic=topic,
    )
    child = SimpleNamespace(
        id=None,
        episode_key="sample-part2-dryrun",
        locale=locale,
        part_number=2,
        parent_episode=parent,
        continuation_direction=direction,
        topic=topic,
    )
    return parent, child


def _print_script(label: str, script, loc_prompt: str, last_shot_prompt: str) -> None:
    print(f"\n=== {label} ===")
    print(f"Headline/Title: {script.headline_card}")
    print(f"YouTube title:  {script.youtube_title}")
    print(f"CTA:            {script.engagement_cta}")
    if script.cliffhanger_hook:
        print(f"Cliffhanger:    {script.cliffhanger_hook}")
    print(f"Total words:    {script.total_words} ({len(script.turns)} turns)")
    print(f"Location:       {script.turns[0].scene_setting}\n")
    for turn in script.turns:
        print(
            f"[{turn.index}] {turn.speaker.upper():11} ({turn.emotion:9} | "
            f"{turn.word_count:2}w): {turn.text}"
        )
        print(f"    action: {turn.physical_action}")
    print("\n--- LOCATION PLATE PROMPT ---")
    print(loc_prompt)
    print("\n--- LAST VEO SHOT PROMPT ---")
    print(last_shot_prompt)


def main() -> None:
    parser = argparse.ArgumentParser(description="Live dry-run for Part 1 + Part 2 Novela prompts.")
    parser.add_argument(
        "--episode-key",
        type=str,
        default=None,
        help="Real Part 1 UUID in Postgres",
    )
    parser.add_argument("--locale", type=str, default="pt-BR", choices=["pt-BR", "en-US"])
    parser.add_argument("--direction", type=str, default=None, help="Optional custom Part 2 twist")
    parser.add_argument(
        "--location-mode",
        type=str,
        default="new_payoff",
        choices=["new_payoff", "same_location"],
    )
    parser.add_argument(
        "--full-chain",
        action="store_true",
        help="Generate Part 1 (debate-novela) and chain directly into Part 2 (karma reversal).",
    )
    args = parser.parse_args()

    session = SessionLocal()
    context = Context(request_id="part2-prompt-dryrun", db_session=session)
    reset_token = request_context_var.set(context)
    try:
        llm_chain = build_llm_provider_chain(context)
        writer = WritersRoomController(llm_chain=llm_chain)

        if args.full_chain:
            topic_data = FULL_CHAIN_TOPICS[args.locale]
            topic = SimpleNamespace(**topic_data)
            parent_stub = SimpleNamespace(
                id=None,
                episode_key="dryrun-part1",
                locale=args.locale,
                part_number=1,
                parent_episode=None,
                continuation_direction=None,
                topic=topic,
            )
            locale_config = writer.locales[args.locale]
            p1_context = writer._build_shared_context(parent_stub, locale_config)
            p1_beat = writer._run_beat_sheet_step(parent_stub, p1_context)
            p1_draft = writer._run_draft_step(parent_stub, p1_context, p1_beat.content)
            p1_script, p1_resp, _ = writer._run_critic_with_retry(
                episode=parent_stub,
                context_block=p1_context,
                draft_json=p1_draft.content,
                locale_config=locale_config,
                is_part2=False,
            )
            p1_script.part_number = 1
            p1_script.narrative_mode = "shared_location"
            p1_loc = compile_location_plate_prompt(p1_script, args.locale)
            p1_shots = compile_veo_shots(p1_script, args.locale)
            print(f"\n=== PART 1 MODEL === {p1_resp.provider_name}/{p1_resp.model_id}")
            _print_script("PART 1 (DEBATE-NOVELA)", p1_script, p1_loc, p1_shots[-1].veo_prompt)

            parent = SimpleNamespace(
                id=None,
                episode_key="dryrun-part1",
                locale=args.locale,
                headline_card=p1_script.headline_card,
                script_json=p1_script.model_dump(),
                topic=topic,
            )
            child = SimpleNamespace(
                id=None,
                episode_key="dryrun-part2",
                locale=args.locale,
                part_number=2,
                parent_episode=parent,
                continuation_direction=args.direction,
                topic=topic,
            )
        elif args.episode_key:
            repo = EpisodeRepository(context)
            real_parent = repo.get_by_key(args.episode_key)
            if real_parent is None or real_parent.script_json is None:
                raise SystemExit(f"Parent episode '{args.episode_key}' not found or has no script.")
            parent = real_parent
            child = SimpleNamespace(
                id=None,
                episode_key="dryrun-part2",
                locale=real_parent.locale,
                part_number=2,
                parent_episode=real_parent,
                continuation_direction=args.direction,
                topic=real_parent.topic,
            )
        else:
            parent, child = _build_dummy_pair(args.locale, args.direction)

        locale_config = writer.locales[child.locale]
        context_block = writer._build_part2_context(
            episode=child,
            parent=parent,
            locale_config=locale_config,
            location_mode=args.location_mode,
        )
        beat = writer._run_part2_beat_sheet_step(child, context_block)
        draft = writer._run_part2_draft_step(child, context_block, beat.content)
        script, final_resp, _ = writer._run_critic_with_retry(
            episode=child,
            context_block=context_block,
            draft_json=draft.content,
            locale_config=locale_config,
            is_part2=True,
        )
        script.part_number = 2
        script.cliffhanger_hook = None
        script.narrative_mode = "shared_location"
        loc_prompt = compile_location_plate_prompt(script, child.locale)
        shots = compile_veo_shots(script, child.locale)

        print(f"\n=== PART 2 MODEL === {final_resp.provider_name}/{final_resp.model_id}")
        print("=== PART 2 BEAT SHEET ===")
        print(json.dumps(json.loads(beat.content), indent=2, ensure_ascii=False))
        _print_script("PART 2 (VIRADA DE MESA NOVELA)", script, loc_prompt, shots[-1].veo_prompt)
    finally:
        request_context_var.reset(reset_token)
        session.close()


if __name__ == "__main__":
    main()
