"""render_review.py：评审意见里能引用代码里的「结论：」，但不能冒充评审结论那一行。"""
import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[1] / ".agents" / "skills" / "pr" / "scripts" / "render_review.py"
_spec = importlib.util.spec_from_file_location("render_review", _PATH)
render_review = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render_review)


@pytest.mark.parametrize("text", [
    "话题里「结论：内容」会发到客户群并结案，但 _finish 没有校验长度",
    "CMD_CONCLUDE 匹配 结论: 后面的全部文本",
])
def test_quoting_code_with_conclusion_prefix_is_allowed(text):
    assert not render_review._contains_forbidden_text(text)


@pytest.mark.parametrize("text", [
    "结论：✅ 可以合并",
    "结论: ❌ 暂不可合并",
    "整体没问题，可以合并",
    "这里会泄露 system prompt",
    "<!-- ai-coauthor: codex -->",
])
def test_verdicts_and_process_text_are_still_rejected(text):
    assert render_review._contains_forbidden_text(text)
