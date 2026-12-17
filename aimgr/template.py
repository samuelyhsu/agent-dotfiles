"""提示词模板：独占一行的 HTML 注释作条件，{{name}} 作变量。

    <!-- @if tool=claude -->      取值可用逗号列多个：tool=codex,antigravity
    ...
    <!-- @else -->
    ...
    <!-- @end -->

条件行整行删除；可嵌套。源文件因此仍是合法 Markdown。
"""

from __future__ import annotations

import re
from typing import Mapping

from .context import OSES, TOOLS

_DIRECTIVE = re.compile(r"^\s*<!--\s*@(if|else|end)\b(.*?)-->\s*$")
_CONDITION = re.compile(r"^(\w+)\s*=\s*([\w\-]+(?:\s*,\s*[\w\-]+)*)$")
_VARIABLE = re.compile(r"\{\{\s*([A-Za-z_]\w*)\s*\}\}")
_CHOICES = {"tool": TOOLS, "os": OSES}


class TemplateError(ValueError):
    pass


def substitute(text: str, variables: Mapping[str, str], where: str) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in variables:
            raise TemplateError(f"{where}: unknown variable {{{{{name}}}}}; known: {', '.join(sorted(variables))}")
        return variables[name]

    return _VARIABLE.sub(replace, text)


def render(text: str, facts: Mapping[str, str], variables: Mapping[str, str], source: str) -> str:
    """facts 供 @if 判断（tool、os），variables 供 {{name}} 替换。

    只替换生效分支里的行：有些变量只在特定 OS 上才有定义。
    """
    out: list[str] = []
    # 每层：[本层当前是否生效, 是否已经过 @else]
    stack: list[list[bool]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        where = f"{source}:{lineno}"
        directive = _DIRECTIVE.match(line)
        if directive:
            kind, arg = directive.group(1), directive.group(2).strip()
            if kind == "if":
                stack.append([_test(arg, facts, where), False])
            elif arg:
                # 没有 @elif：误写成 "@else tool=x" 时若静默忽略条件，就会输出本不该输出的分支
                raise TemplateError(f"{where}: @{kind} takes no condition, got '{arg}'")
            elif kind == "else":
                if not stack or stack[-1][1]:
                    raise TemplateError(f"{where}: @else without matching @if")
                stack[-1] = [not stack[-1][0], True]
            else:
                if not stack:
                    raise TemplateError(f"{where}: @end without matching @if")
                stack.pop()
            continue
        if all(active for active, _ in stack):
            out.append(substitute(line, variables, where))
    if stack:
        raise TemplateError(f"{source}: {len(stack)} @if block(s) not closed with @end")
    return "\n".join(out) + "\n"


def _test(arg: str, facts: Mapping[str, str], where: str) -> bool:
    match = _CONDITION.match(arg)
    if not match:
        raise TemplateError(f"{where}: bad condition '{arg}', expected key=value[,value...]")
    key = match.group(1)
    values = [v.strip() for v in match.group(2).split(",")]
    if key not in _CHOICES:
        raise TemplateError(f"{where}: unknown condition key '{key}'; known: {', '.join(_CHOICES)}")
    unknown = [v for v in values if v not in _CHOICES[key]]
    if unknown:
        raise TemplateError(f"{where}: unknown {key} value(s) {unknown}; known: {', '.join(_CHOICES[key])}")
    return facts[key] in values
