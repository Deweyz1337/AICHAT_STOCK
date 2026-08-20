import { gzipSync } from "node:zlib";
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const distAssets = join(process.cwd(), "dist", "assets");
const outputDir = join(process.cwd(), "output");
const outputPath = join(outputDir, "bundle-baseline.json");

const assets = readdirSync(distAssets)
  .filter((file) => file.endsWith(".js"))
  .sort()
  .map((file) => {
    const content = readFileSync(join(distAssets, file));
    return {
      file: `assets/${file}`,
      bytes: content.length,
      gzipBytes: gzipSync(content).length,
    };
  });

mkdirSync(outputDir, { recursive: true });
writeFileSync(
  outputPath,
  JSON.stringify(
    {
      createdAt: new Date().toISOString(),
      buildCommand: "npm run build",
      assets,
      totalJsGzipBytes: assets.reduce((sum, asset) => sum + asset.gzipBytes, 0),
    },
    null,
    2,
  ),
);

console.log(`wrote ${outputPath}`);
