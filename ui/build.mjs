import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { build, transform } from "esbuild";

const __dirname = dirname(fileURLToPath(import.meta.url));
const outPath = resolve(__dirname, "../src/second_brain/assets/explorer.html");

const jsResult = await build({
  entryPoints: [resolve(__dirname, "src/main.ts")],
  bundle: true,
  minify: true,
  format: "iife",
  target: "es2020",
  write: false,
});

const rawCss = readFileSync(resolve(__dirname, "src/styles.css"), "utf8");
const cssResult = await transform(rawCss, {
  loader: "css",
  minify: true,
});

const jsCode = jsResult.outputFiles[0].text.replace(/<\/script>/gi, "<\\/script>");
const cssCode = cssResult.code.replace(/<\/style>/gi, "<\\/style>");

const html = `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Second Brain Explorer</title>
  <style>${cssCode}</style>
</head>
<body>
  <div id="app"></div>
  <script>${jsCode}</script>
</body>
</html>
`;

mkdirSync(dirname(outPath), { recursive: true });
writeFileSync(outPath, html, "utf8");
console.log(`Built ${outPath} (${(Buffer.byteLength(html, "utf8") / 1024).toFixed(1)} KB)`);
