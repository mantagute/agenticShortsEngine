/**
 * @file Funções puras e determinísticas de resolução temporal e de cena.
 *
 * Contém zero dependências de React ou APIs do Remotion, permitindo reuso e
 * testes unitários diretos em Node sobre os dados da timeline absoluta (`ms`).
 */

import { ALL_SPEAKERS, TIMING_CONSTANTS } from "../theme";
import {
  ActiveTurnResolution,
  AlignedWordProp,
  EmotionId,
  MouthState,
  MouthVisualState,
  ScreenShakeOffset,
  SpeakerId,
  TurnProp,
} from "../types";

/**
 * Seleciona o turno ativo e o turno imediatamente anterior para `currentMs`.
 *
 * Como turnos podem possuir sobreposição controlada (`interrupt_prev_ms`),
 * percorre a lista ordenada assumindo sempre o último turno cujo `startMs`
 * já tenha começado — dando foco visual imediato a quem interrompeu a fala.
 *
 * @param turns Lista ordenada de turnos na linha do tempo absoluta.
 * @param currentMs Posição temporal atual da reprodução em milissegundos.
 * @returns Par contendo `activeTurn` e `previousTurn`.
 */
export function resolveActiveTurn(
  turns: readonly TurnProp[],
  currentMs: number,
): ActiveTurnResolution {
  if (turns.length === 0) {
    return { activeTurn: null, previousTurn: null };
  }

  let chosenIndex = 0;
  for (let turnIndex = 0; turnIndex < turns.length; turnIndex += 1) {
    if (currentMs >= turns[turnIndex].startMs) {
      chosenIndex = turnIndex;
    }
  }

  return {
    activeTurn: turns[chosenIndex],
    previousTurn: chosenIndex > 0 ? turns[chosenIndex - 1] : null,
  };
}

/**
 * Consulta o keyframe RMS de boca e piscada correspondente a `currentMs`.
 *
 * @param turn Turno ativo contendo os keyframes pré-calculados em Python.
 * @param currentMs Posição temporal atual em milissegundos.
 * @returns Estado bucal (`closed`, `half` ou `open`) e flag de piscada.
 */
export function resolveMouthState(
  turn: TurnProp,
  currentMs: number,
): MouthVisualState {
  for (const keyframe of turn.mouthKeyframes) {
    if (currentMs >= keyframe.startMs && currentMs < keyframe.endMs) {
      return {
        mouthState: keyframe.mouthState,
        isBlinking: keyframe.isBlinking,
      };
    }
  }
  return { mouthState: "closed", isBlinking: false };
}

/**
 * Verifica se a reprodução entrou na janela final de `reactionCutaway` do turno.
 *
 * @param turn Turno ativo avaliado.
 * @param currentMs Posição temporal atual em milissegundos.
 * @returns `true` quando o corte silencioso de reação deve assumir a tela.
 */
export function isInReactionCutaway(turn: TurnProp, currentMs: number): boolean {
  if (turn.reactionCutaway === null) {
    return false;
  }
  const cutawayStartMs = turn.endMs - turn.reactionCutaway.durationMs;
  return currentMs >= cutawayStartMs;
}

/**
 * Define quem aparece como ouvinte em planos divididos (`cameraShot === "split"`).
 *
 * Prioriza quem acabou de falar antes da interrupção para reforçar o conflito;
 * no primeiro turno da cena, seleciona deterministicamente outro integrante.
 *
 * @param activeSpeaker Personagem que está falando agora.
 * @param previousSpeaker Personagem do turno anterior, caso exista.
 * @returns Identificador do personagem ouvinte diferente de `activeSpeaker`.
 */
export function resolveListenerSpeaker(
  activeSpeaker: SpeakerId,
  previousSpeaker: SpeakerId | null,
): SpeakerId {
  if (previousSpeaker !== null && previousSpeaker !== activeSpeaker) {
    return previousSpeaker;
  }
  return ALL_SPEAKERS.find((candidate) => candidate !== activeSpeaker) ?? "caotico";
}

/**
 * Retorna o bloco de palavras visível na legenda karaokê no instante `currentMs`.
 *
 * @param words Palavras alinhadas do turno em milissegundos absolutos.
 * @param currentMs Posição temporal atual em milissegundos.
 * @param wordsPerChunk Quantidade máxima de palavras por bloco na tela.
 * @returns Fatia de palavras do bloco ativo para destaque dinâmico.
 */
export function findActiveWordChunk(
  words: readonly AlignedWordProp[],
  currentMs: number,
  wordsPerChunk: number = TIMING_CONSTANTS.wordsPerSubtitleChunk,
): AlignedWordProp[] {
  if (words.length === 0 || wordsPerChunk <= 0) {
    return [];
  }

  let activeWordIndex = 0;
  for (let wordIndex = 0; wordIndex < words.length; wordIndex += 1) {
    if (currentMs >= words[wordIndex].startMs) {
      activeWordIndex = wordIndex;
    }
  }

  const chunkStart = Math.floor(activeWordIndex / wordsPerChunk) * wordsPerChunk;
  return words.slice(chunkStart, chunkStart + wordsPerChunk);
}

/**
 * Calcula micro tremor de câmera determinístico nos `240ms` iniciais de SFX de impacto.
 *
 * @param turn Turno em exibição.
 * @param currentMs Posição temporal atual em milissegundos.
 * @param frame Índice do frame atual no Remotion (garante oscilação determinística).
 * @returns Deslocamento `(offsetX, offsetY)` em pixels para `transform: translate(...)`.
 */
export function computeImpactShakeOffset(
  turn: TurnProp,
  currentMs: number,
  frame: number,
): ScreenShakeOffset {
  const hasImpactSfx = turn.sfx === "vine_boom" || turn.sfx === "record_scratch";
  const elapsedInTurnMs = currentMs - turn.startMs;
  const withinImpactWindow =
    hasImpactSfx &&
    elapsedInTurnMs >= 0 &&
    elapsedInTurnMs < TIMING_CONSTANTS.impactShakeDurationMs;

  if (!withinImpactWindow) {
    return { offsetX: 0, offsetY: 0 };
  }

  return {
    offsetX: Math.sin(frame * 2.7) * 14,
    offsetY: Math.cos(frame * 3.1) * 10,
  };
}

/**
 * Monta o caminho relativo dentro da pasta `--public-dir` para um sprite do elenco.
 *
 * @param speaker Persona dona do sprite.
 * @param emotion Emoção facial exibida.
 * @param mouthState Estado de abertura bucal.
 * @returns Caminho relativo pronto para ser envolvido por `staticFile(...)`.
 */
export function buildSpriteAssetPath(
  speaker: SpeakerId,
  emotion: EmotionId,
  mouthState: MouthState,
): string {
  return `sprites/${speaker}/${emotion}_${mouthState}.png`;
}
