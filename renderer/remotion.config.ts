/**
 * @file Configurações globais de build e saída da CLI do Remotion.
 *
 * Usa JPEG nos frames intermediários do Chromium por menor uso de memória I/O
 * e sobrescreve o arquivo final de forma idempotente em re-renders.
 */

import { Config } from "@remotion/cli/config";

Config.setVideoImageFormat("jpeg");
Config.setOverwriteOutput(true);
