/**
 * @file Funções puras e determinísticas de resolução temporal e de cena.
 *
 * Contém zero dependências de React ou APIs do Remotion, permitindo reuso e
 * testes unitários diretos em Node sobre os dados da timeline absoluta (`ms`).
 */

import { TIMING_CONSTANTS } from "../theme";
import {
  ActiveTurnResolution,
  AlignedWordProp,
  CameraTransform,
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

/**
 * Deslocamento horizontal (em px locais antes do `scale`) para centralizar cada
 * personagem do trio em `x = 540px`.
 *
 * Cada slot da bancada ocupa `680 - 125 - 125 = 430px` de pitch horizontal, logo os
 * centros ficam em `-430` (`intelectual`), `0` (`ira`) e `+430` (`caotico`).
 */
export const SPEAKER_CENTER_PAN_X: Record<SpeakerId, number> = {
  intelectual: 430,
  ira: 0,
  caotico: -430,
};

/**
 * Calcula zoom e deslocamento horizontal da câmera virtual sobre o trio ancorado.
 *
 * Mantém os 3 personagens sempre 100% opacos lado a lado na mesma bancada com
 * planos bem distintos (`medium` trio aberto, `split` dupla, `closeup` individual
 * e `cutaway` fechado na reação). Para que o enquadramento seja exato em qualquer
 * zoom, o CSS deve aplicar `scale(scale) translateX(panX)` nessa ordem com
 * `transformOrigin: "50% 100%"`.
 *
 * @param turn Turno atualmente em exibição.
 * @param currentMs Posição temporal atual em milissegundos.
 * @returns Par `(scale, panX)` alvo da câmera neste instante.
 */
export function computeCameraTransform(
  turn: TurnProp,
  currentMs: number,
): CameraTransform {
  if (isInReactionCutaway(turn, currentMs) && turn.reactionCutaway !== null) {
    return {
      scale: 1.64,
      panX: SPEAKER_CENTER_PAN_X[turn.reactionCutaway.speaker],
    };
  }

  if (turn.cameraShot === "closeup") {
    return {
      scale: 1.56,
      panX: SPEAKER_CENTER_PAN_X[turn.speaker],
    };
  }

  if (turn.cameraShot === "split") {
    return {
      scale: 1.24,
      panX: Math.round(SPEAKER_CENTER_PAN_X[turn.speaker] * 0.52),
    };
  }

  return {
    scale: 0.96,
    panX: 0,
  };
}

/**
 * Retorna a posição final da câmera ao término de um turno.
 *
 * Usada como ponto de partida da interpolação do próximo turno para eliminar
 * saltos ("snap-back") para `(1.0, 0)` durante as trocas de fala.
 *
 * @param turn Turno imediatamente anterior na timeline.
 * @returns Par `(scale, panX)` em que a câmera encerrou esse turno.
 */
export function computeCameraTransformForTurnEnd(turn: TurnProp): CameraTransform {
  if (turn.reactionCutaway !== null) {
    return {
      scale: 1.64,
      panX: SPEAKER_CENTER_PAN_X[turn.reactionCutaway.speaker],
    };
  }
  return computeCameraTransform(turn, turn.startMs);
}
