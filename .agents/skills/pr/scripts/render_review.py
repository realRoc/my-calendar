#!/usr/bin/env python3
"""Validate Claude structured output and render a deterministic PR review."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


SEVERITIES = ("P0", "P1", "P2")
# P0 and P1 block the merge; P2 is advice the author may take or leave.
BLOCKING = {"P0", "P1"}
# Review aspects in the order the comment shows them, with their visible names.
CATEGORIES = {
    "correctness": "正确性与安全",
    "complexity": "系统复杂度",
    "performance": "性能影响",
    "repo_conflict": "与仓库现有内容冲突",
    "comments": "代码注释",
    "pr_description": "PR 说明",
}
FORBIDDEN_TEXT = (
    "ai-coauthor:",
    "pr-watcher-head-sha:",
    "pr-review-model:",
    "结论：",
    "review_validation_feedback",
    "chain-of-thought",
    "system prompt",
    "output format",
)


class ReviewValidationError(ValueError):
    pass


def _require_single_line(value: object, label: str, max_length: int) -> str:
    if not isinstance(value, str):
        raise ReviewValidationError(f"{label} must be a string")
    text = value.strip()
    if not text or len(text) > max_length or "\n" in text or "\r" in text:
        raise ReviewValidationError(
            f"{label} must be a non-empty single line of at most {max_length} characters"
        )
    return text


def _contains_forbidden_text(value: str) -> bool:
    lowered = value.lower()
    return any(token.lower() in lowered for token in FORBIDDEN_TEXT)


def load_changed_files(path: Path) -> set[str]:
    files = {line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}
    if not files:
        raise ReviewValidationError("changed file list is empty")
    return files


def _repo_file_lines(repo_dir: Path, file_name: str) -> int | None:
    """Line count of a file in the reviewed checkout, or None when it is not one.

    The reviewer may cite unchanged files it read (a caller, a rule in
    AGENTS.md); the citation must still point at a real file inside the
    checkout, so a made-up or escaping path is rejected and retried.
    """
    if file_name.startswith("/") or "\\" in file_name:
        return None
    root = repo_dir.resolve()
    candidate = root / file_name
    try:
        resolved = candidate.resolve()
    except (OSError, RuntimeError):
        return None
    if root not in resolved.parents or not resolved.is_file() or candidate.is_symlink():
        return None
    try:
        with resolved.open("rb") as handle:
            return sum(1 for _ in handle)
    except OSError:
        return None


def load_review(
    path: Path, changed_files: set[str], repo_dir: Path | None = None
) -> tuple[dict[str, str], list[dict[str, object]]]:
    try:
        wrapper = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReviewValidationError("Claude output is not valid JSON") from exc

    if not isinstance(wrapper, dict) or wrapper.get("is_error") is True:
        raise ReviewValidationError("Claude result wrapper reports an error")
    structured = wrapper.get("structured_output")
    if not isinstance(structured, dict):
        raise ReviewValidationError("Claude result has no structured_output object")
    if set(structured) != {"assessment", "findings"}:
        raise ReviewValidationError("structured_output must hold exactly assessment and findings")
    raw_assessment = structured.get("assessment")
    if not isinstance(raw_assessment, dict) or set(raw_assessment) != set(CATEGORIES):
        raise ReviewValidationError("assessment must have exactly one line per review aspect")
    assessment: dict[str, str] = {}
    for key in CATEGORIES:
        text = _require_single_line(raw_assessment.get(key), f"assessment.{key}", 400)
        if _contains_forbidden_text(text):
            raise ReviewValidationError(f"assessment.{key} contains caller-owned or process text")
        assessment[key] = text
    findings = structured.get("findings")
    if not isinstance(findings, list) or len(findings) > 20:
        raise ReviewValidationError("findings must be an array with at most 20 entries")

    validated: list[dict[str, object]] = []
    seen: set[tuple[str, int, str]] = set()
    for index, finding in enumerate(findings):
        label = f"findings[{index}]"
        if not isinstance(finding, dict):
            raise ReviewValidationError(f"{label} must be an object")
        if set(finding) != {"severity", "category", "title", "file", "line", "body"}:
            raise ReviewValidationError(f"{label} has unexpected or missing fields")

        severity = finding.get("severity")
        if severity not in SEVERITIES:
            raise ReviewValidationError(f"{label}.severity must be one of {', '.join(SEVERITIES)}")
        category = finding.get("category")
        if category not in CATEGORIES:
            raise ReviewValidationError(f"{label}.category is not a review aspect")
        title = _require_single_line(finding.get("title"), f"{label}.title", 140)
        body = _require_single_line(finding.get("body"), f"{label}.body", 1200)
        file_value = finding.get("file")
        line = finding.get("line")
        if not isinstance(file_value, str):
            raise ReviewValidationError(f"{label}.file must be a string")
        if not isinstance(line, int) or isinstance(line, bool) or line < 0:
            raise ReviewValidationError(f"{label}.line must be a non-negative integer")
        file_name = file_value.strip()
        if category == "pr_description" and not file_name:
            # About the PR title/body, which has no file or line.
            if line != 0:
                raise ReviewValidationError(f"{label} has a line but no file")
        else:
            file_name = _require_single_line(file_name, f"{label}.file", 500)
            if line < 1:
                raise ReviewValidationError(f"{label}.line must be a positive integer")
            if file_name not in changed_files:
                file_lines = _repo_file_lines(repo_dir, file_name) if repo_dir else None
                if file_lines is None:
                    raise ReviewValidationError(
                        f"{label}.file is neither changed by this PR nor a file in the checkout: {file_name}"
                    )
                if line > file_lines:
                    raise ReviewValidationError(f"{label}.line is past the end of {file_name}")
        if _contains_forbidden_text(title) or _contains_forbidden_text(body):
            raise ReviewValidationError(f"{label} contains caller-owned or process text")
        # The renderer prints the severity; one inside the title could contradict it.
        if re.search(r"(^|\s)P[0-3](\s|$)", title, flags=re.IGNORECASE):
            raise ReviewValidationError(f"{label}.title contains a severity")

        dedupe_key = (file_name, line, title)
        if dedupe_key in seen:
            raise ReviewValidationError(f"{label} duplicates an earlier finding")
        seen.add(dedupe_key)
        validated.append(
            {
                "severity": severity,
                "category": category,
                "title": title,
                "file": file_name,
                "line": line,
                "body": body,
            }
        )

    return assessment, validated


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def _location(finding: dict[str, object]) -> str:
    if not finding["file"]:
        return "PR 标题和正文"
    return f"`{finding['file']}:{finding['line']}`"


# Most names the comment lists before summarising the rest.
OMITTED_SHOWN_MAX = 20


def load_omitted_files(path: Path) -> list[tuple[int, str]]:
    """Read diff_budget.py's "<bytes>\t<path>" list of files left out of the diff."""
    out: list[tuple[int, str]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        size, sep, name = line.partition("\t")
        if not sep or not size.isdigit() or not name:
            raise ReviewValidationError(f"malformed omitted-file line: {line!r}")
        out.append((int(size), name))
    return out


def _human_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"


def _safe_file_name(name: str) -> str:
    """A path from the PR is untrusted: it must not break out of its code span,
    add HTML (a fake marker comment) or carry caller-owned text."""
    if (
        any(ch in name for ch in "`<>|")
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in name)
        or _contains_forbidden_text(name)
    ):
        return "（文件名含特殊字符，不显示）"
    return f"`{name}`"


def _omitted_section(omitted: list[tuple[int, str]], repo_access: bool) -> str:
    if repo_access:
        how = "评审可以在仓库检出里按需搜索、分段读取它们（PR 删掉的文件除外），但看不到逐行改动"
    else:
        how = "这次没拉到仓库代码，评审没看到它们的内容"
    lines = [
        f"**没放进 diff 的文件**：整个 diff 太大，下面 {len(omitted)} 个文件（多半是生成的构建产物）"
        f"没放进给评审看的 diff；{how}："
    ]
    ranked = sorted(omitted, key=lambda item: item[0], reverse=True)
    for size, name in ranked[:OMITTED_SHOWN_MAX]:
        lines.append(f"- {_safe_file_name(name)}（diff {_human_size(size)}）")
    if len(ranked) > OMITTED_SHOWN_MAX:
        lines.append(f"- ……还有 {len(ranked) - OMITTED_SHOWN_MAX} 个")
    return "\n".join(lines)


def render(
    assessment: dict[str, str],
    findings: list[dict[str, object]],
    *,
    repo_access: bool,
    omitted: list[tuple[int, str]] | None = None,
) -> str:
    """Render the comment body. The last line is the only 结论 line.

    The aspect table is always there, so a pass says what was checked instead
    of a bare "nothing found" that cannot be told apart from not looking.
    """
    if repo_access:
        scope = "**评审范围**：PR 改动，加上 head commit 上相关的调用方、存储、配置、仓库规则和文档"
    else:
        scope = "**评审范围**：⚠️ 这次没拉到仓库代码，只看了 diff，没发现问题也只是弱证据"
    parts = [scope]
    if omitted:
        parts.append(_omitted_section(omitted, repo_access))
    parts += ["| 方面 | 查了什么、怎么看 |\n| --- | --- |\n" + "\n".join(
        f"| {name} | {_cell(assessment[key])} |" for key, name in CATEGORIES.items()
    )]
    order = {severity: index for index, severity in enumerate(SEVERITIES)}
    ranked = sorted(findings, key=lambda f: order[str(f["severity"])])
    blocking = [f for f in ranked if f["severity"] in BLOCKING]
    advice = [f for f in ranked if f["severity"] not in BLOCKING]
    if blocking:
        parts.append("### 合并前要改")
        for finding in blocking:
            parts.append(
                f"#### {finding['severity']} · {CATEGORIES[str(finding['category'])]} — {finding['title']}\n\n"
                f"{_location(finding)}\n\n"
                f"{finding['body']}"
            )
    if advice:
        parts.append("### 建议（P2，不挡合并）")
        parts.append("\n".join(
            f"- **{CATEGORIES[str(f['category'])]}** — {f['title']}（{_location(f)}）：{f['body']}" for f in advice
        ))
    if not findings:
        parts.append("没有发现需要改的问题。")
    conclusion = "结论：❌ 暂不可合并" if blocking else "结论：✅ 可以合并"
    return "\n\n".join(parts) + f"\n\n{conclusion}\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--changed-files", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--repo-dir",
        type=Path,
        help="checkout of the reviewed commit; without it the review was diff-only",
    )
    parser.add_argument(
        "--omitted-files",
        type=Path,
        help="diff_budget.py's list of changed files left out of the prompt diff",
    )
    args = parser.parse_args()

    try:
        changed_files = load_changed_files(args.changed_files)
        assessment, findings = load_review(args.input, changed_files, args.repo_dir)
        omitted = load_omitted_files(args.omitted_files) if args.omitted_files else []
        args.output.write_text(
            render(assessment, findings, repo_access=args.repo_dir is not None, omitted=omitted),
            encoding="utf-8",
        )
    except (OSError, ReviewValidationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"REVIEW_FINDING_COUNT={len(findings)}")
    print(f"REVIEW_BLOCKING_COUNT={sum(1 for f in findings if f['severity'] in BLOCKING)}")
    print("REVIEW_RENDER=ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
