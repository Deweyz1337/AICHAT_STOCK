import { gzipSync } from "node:zlib";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

interface BundleAsset {
  file: string;
  bytes: number;
  gzipBytes: number;
}

interface BundleBaseline {
  totalJsGzipBytes: number;
  assets: BundleAsset[];
}

const baselinePath = join(process.cwd(), "output", "bundle-baseline.json");
const distAssets = join(process.cwd(), "dist", "assets");

if (!existsSync(baselinePath)) {
  throw new Error("Missing output/bundle-baseline.json. Run npm run bundle:baseline after a production build.");
}

const baseline = JSON.parse(readFileSync(baselinePath, "utf8")) as BundleBaseline;
const currentAssets = readdirSync(distAssets)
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

const currentTotal = currentAssets.reduce((sum, asset) => sum + asset.gzipBytes, 0);
const delta = currentTotal - baseline.totalJsGzipBytes;

console.log(JSON.stringify({ baseline: baseline.totalJsGzipBytes, current: currentTotal, delta }, null, 2));
