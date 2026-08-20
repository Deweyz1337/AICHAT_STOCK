import { readdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const testsDir = new URL(".", import.meta.url);
const testsPath = fileURLToPath(testsDir);
const testFiles = readdirSync(testsDir)
  .filter((file) => file.endsWith(".test.ts") && file !== "run-all.test.ts")
  .sort();

for (const file of testFiles) {
  await import(pathToFileURL(join(testsPath, file)).href);
}

console.log(`ran ${testFiles.length} frontend test files`);
