/**
 * Module: vite-plugins/blocklyMedia
 *
 * Serves the Blockly library's own images and cursors (zoom controls, delete and resize handles) from the application.
 *
 * Design decisions:
 * - Blockly otherwise reads them from a public host, which the Content-Security-Policy refuses and which would tell a
 *   third party that the designer was opened.
 * - The folder name carries the library's version, because everything under `/assets/` is cached as unchanging.
 * - Sounds are left out: the workspace is created with sounds off.
 * Dependencies: the `blockly` package's `media` folder.
 */
import fs from "node:fs";
import path from "node:path";

import type { Plugin } from "vite";

const packageDir = path.join(import.meta.dirname, "../node_modules/blockly");
const { version } = JSON.parse(fs.readFileSync(path.join(packageDir, "package.json"), "utf8")) as { version: string };
const mediaDir = path.join(packageDir, "media");
const folder = `assets/blockly-${version}/`;
const files = fs.readdirSync(mediaDir).filter((name) => !name.endsWith(".mp3")).sort();
const CONTENT_TYPES: Record<string, string> = { ".svg": "image/svg+xml", ".png": "image/png", ".gif": "image/gif", ".cur": "image/x-icon" };

/**
 * Emits the media files with a build, answers requests for them on the development server, and defines
 * `__BLOCKLY_MEDIA__`, the folder's path below the application's base address.
 *
 * @returns The Vite plugin.
 */
export function blocklyMedia(): Plugin {
  return {
    name: "blockly-media",
    config: () => ({ define: { __BLOCKLY_MEDIA__: JSON.stringify(folder) } }),
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const name = files.find((file) => request.url?.split("?")[0].endsWith(`/${folder}${file}`));
        if (!name) return next();
        response.setHeader("Content-Type", CONTENT_TYPES[path.extname(name)] ?? "application/octet-stream");
        response.end(fs.readFileSync(path.join(mediaDir, name)));
      });
    },
    generateBundle() {
      for (const name of files) this.emitFile({ type: "asset", fileName: `${folder}${name}`, source: fs.readFileSync(path.join(mediaDir, name)) });
    },
  };
}
