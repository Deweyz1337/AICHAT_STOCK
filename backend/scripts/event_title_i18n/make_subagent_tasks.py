from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def load_manifest(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def build_prompt(batch: dict[str, Any], rules_path: Path) -> str:
    input_path = batch["input_path"]
    output_path = batch["expected_output_path"]
    row_count = batch["row_count"]
    batch_id = batch["batch_id"]
    return f"""# Event Title Translation Task: {batch_id}

Read the rules file first:

```text
{rules_path}
```

Input JSONL:

```text
{input_path}
```

Output JSONL:

```text
{output_path}
```

Translate exactly {row_count} input rows into English, Simplified Chinese, and Traditional Chinese.

Required steps:

1. Read every JSON object from the input JSONL.
2. Create one output JSON object per input object.
3. Preserve `translation_id`, `symbol`, and `event_title_vi` exactly.
4. Fill `title_en`, `title_cn`, and `title_tw`.
5. Fill `confidence`, `needs_review`, and `translation_notes`.
6. Write JSONL to the output path.
7. Do not modify source files or database state.
"""


def make_subagent_tasks(manifest_path: Path, task_dir: Path, rules_path: Path) -> dict[str, Any]:
    manifest = load_manifest(manifest_path)
    task_dir.mkdir(parents=True, exist_ok=True)
    tasks: list[dict[str, Any]] = []
    for batch in manifest["batches"]:
        prompt = build_prompt(batch, rules_path)
        task_path = task_dir / f"{batch['batch_id']}.prompt.md"
        task_path.write_text(prompt, encoding="utf-8")
        tasks.append(
            {
                "batch_id": batch["batch_id"],
                "task_path": str(task_path),
                "input_path": batch["input_path"],
                "expected_output_path": batch["expected_output_path"],
                "row_count": batch["row_count"],
            }
        )
    return {
        "task_count": len(tasks),
        "tasks": tasks,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Create one subagent prompt file per event title translation batch.")
    parser.add_argument("--manifest", default="output/event_title_i18n/batch_manifest.json")
    parser.add_argument("--task-dir", default="output/event_title_i18n/subagent_tasks")
    parser.add_argument("--rules", default="docs/event_title_i18n_subagent_rules.md")
    args = parser.parse_args()
    result = make_subagent_tasks(Path(args.manifest), Path(args.task_dir), Path(args.rules))
    print(f"created {result['task_count']} subagent task prompts")
    for task in result["tasks"][:10]:
        print(f"{task['batch_id']}: {task['task_path']}")


if __name__ == "__main__":
    main()
