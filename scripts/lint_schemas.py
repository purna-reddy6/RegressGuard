#!/usr/bin/env python3
"""
CI Schema Linter — validates prompt templates and model config schemas.
Run as part of fast_pr_lint job (Phase 1, target: 90s).
"""
import json
import sys
import re
from pathlib import Path

PROMPTS_DIR = Path("prompts")
AGENTS_DIR = Path("agents")
CONFIG_FILE = Path("config/model_configs.json")

ERRORS = []
WARNINGS = []


def check_prompt_file(filepath: Path) -> None:
    """Validate a prompt template file."""
    content = filepath.read_text()

    # 1. Check for common injection risks
    injection_patterns = [
        r"ignore previous instructions",
        r"disregard all",
        r"you are now",
    ]
    for pattern in injection_patterns:
        if re.search(pattern, content, re.IGNORECASE):
            ERRORS.append(f"{filepath}: Potential prompt injection pattern: '{pattern}'")

    # 2. Check for unmatched template variables {variable}
    open_braces = content.count("{")
    close_braces = content.count("}")
    if open_braces != close_braces:
        ERRORS.append(f"{filepath}: Unmatched template braces ({open_braces} open, {close_braces} close)")

    # 3. Check minimum length
    if len(content.strip()) < 20:
        WARNINGS.append(f"{filepath}: Very short prompt ({len(content)} chars)")

    print(f"  ✓ {filepath}")


def check_model_config(filepath: Path) -> None:
    """Validate model configuration JSON."""
    try:
        configs = json.loads(filepath.read_text())
    except json.JSONDecodeError as e:
        ERRORS.append(f"{filepath}: Invalid JSON: {e}")
        return

    required_fields = ["model", "temperature", "max_tokens"]
    for config_name, config in configs.items():
        for field in required_fields:
            if field not in config:
                ERRORS.append(f"{filepath}[{config_name}]: Missing required field '{field}'")

        # Validate temperature range
        temp = config.get("temperature", 0)
        if not (0.0 <= temp <= 2.0):
            ERRORS.append(f"{filepath}[{config_name}]: Temperature {temp} out of range [0.0, 2.0]")

        # Validate max_tokens
        max_tok = config.get("max_tokens", 0)
        if max_tok <= 0 or max_tok > 128000:
            ERRORS.append(f"{filepath}[{config_name}]: max_tokens {max_tok} is invalid")

    print(f"  ✓ {filepath} ({len(configs)} configs)")


def main():
    print("=" * 60)
    print("RegressGuard Schema Linter")
    print("=" * 60)

    found_files = 0

    # Lint prompt files
    if PROMPTS_DIR.exists():
        print(f"\nChecking prompts in {PROMPTS_DIR}/")
        for f in PROMPTS_DIR.rglob("*.txt"):
            check_prompt_file(f)
            found_files += 1
        for f in PROMPTS_DIR.rglob("*.md"):
            check_prompt_file(f)
            found_files += 1

    # Lint agent configs
    if AGENTS_DIR.exists():
        print(f"\nChecking agents in {AGENTS_DIR}/")
        for f in AGENTS_DIR.rglob("*.json"):
            check_model_config(f)
            found_files += 1

    # Lint model configs
    if CONFIG_FILE.exists():
        print(f"\nChecking model configs at {CONFIG_FILE}")
        check_model_config(CONFIG_FILE)
        found_files += 1

    print("\n" + "=" * 60)
    print(f"Scanned {found_files} file(s)")

    if WARNINGS:
        print(f"\n⚠️  {len(WARNINGS)} warning(s):")
        for w in WARNINGS:
            print(f"  - {w}")

    if ERRORS:
        print(f"\n❌ {len(ERRORS)} error(s):")
        for e in ERRORS:
            print(f"  - {e}")
        print("\nSchema lint FAILED")
        sys.exit(1)
    else:
        print("\n✅ Schema lint PASSED")
        sys.exit(0)


if __name__ == "__main__":
    main()
