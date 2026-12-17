/**
 * @file Entrypoint registrado pelo bundler Webpack/CLI do Remotion.
 */

import { registerRoot } from "remotion";
import { RemotionRoot } from "./Root";

registerRoot(RemotionRoot);
