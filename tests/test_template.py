import unittest

from aimgr.template import TemplateError, render

FACTS = {"tool": "codex", "os": "linux"}


class RenderTest(unittest.TestCase):
    def test_if_else_picks_branch_and_drops_directive_lines(self):
        text = "a\n<!-- @if tool=claude -->\nclaude\n<!-- @else -->\nother\n<!-- @end -->\nz\n"
        self.assertEqual(render(text, FACTS, {}, "t"), "a\nother\nz\n")

    def test_value_list_and_nesting(self):
        text = "<!-- @if tool=claude,codex -->\n<!-- @if os=windows -->\nwin\n<!-- @end -->\nboth\n<!-- @end -->\n"
        self.assertEqual(render(text, FACTS, {}, "t"), "both\n")

    def test_variables_only_required_in_active_lines(self):
        text = "{{home}}\n<!-- @if os=windows -->\n{{perfrun}}\n<!-- @end -->\n"
        self.assertEqual(render(text, FACTS, {"home": "/h"}, "t"), "/h\n")

    def test_unknown_variable_in_active_line_fails(self):
        with self.assertRaisesRegex(TemplateError, r"t:1: unknown variable \{\{nope\}\}"):
            render("{{nope}}\n", FACTS, {}, "t")

    def test_typo_in_condition_value_fails(self):
        with self.assertRaisesRegex(TemplateError, "unknown tool value"):
            render("<!-- @if tool=cladue -->\nx\n<!-- @end -->\n", FACTS, {}, "t")

    def test_else_and_end_take_no_condition(self):
        for line in ("<!-- @else tool=codex -->", "<!-- @end tool=claude -->"):
            text = f"<!-- @if tool=claude -->\nx\n{line}\ny\n<!-- @end -->\n"
            with self.assertRaisesRegex(TemplateError, "takes no condition"):
                render(text, FACTS, {}, "t")

    def test_unbalanced_blocks_fail(self):
        with self.assertRaises(TemplateError):
            render("<!-- @if os=linux -->\nx\n", FACTS, {}, "t")
        with self.assertRaises(TemplateError):
            render("x\n<!-- @end -->\n", FACTS, {}, "t")


if __name__ == "__main__":
    unittest.main()
