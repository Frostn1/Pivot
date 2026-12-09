import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from pivot.lang import PivotError, run

EXAMPLES = Path(__file__).parent.parent / "examples"


def output(src):
    lines = []
    run(src, lines.append)
    return lines


class Errors(unittest.TestCase):
    def error(self, src):
        with self.assertRaises(PivotError) as e:
            run(src, lambda line: None)
        return str(e.exception)

    def test_missing_semicolon_names_its_own_line(self):
        self.assertEqual(self.error("x = 1;\ny = 2\n\nprint(y);"), "line 2: expected `;` after `2`")

    def test_runtime_errors_name_the_line(self):
        self.assertEqual(self.error("a = 1;\n\nb = 0;\nprint(a / b);"), "line 4: division by zero")
        self.assertEqual(self.error("func f(n) {\n  return n - 'x';\n}\nf(1);"), "line 2: cannot use `-` on digital and char")
        self.assertEqual(self.error("c = <1, 2>;\nprint(\n  c[2]);"), "line 3: index 2 is out of range for length 2")

    def test_error_inside_interpolation_names_the_string_line(self):
        self.assertEqual(self.error("x = 1;\n\nprint('a ${x + y} b');"), "line 3: `y` is not defined")

    def test_const_cannot_change(self):
        self.assertEqual(self.error("const k = 1;\nk = 2;"), "line 2: `k` is a const")

    def test_deep_recursion_is_an_error_not_a_crash(self):
        self.assertIn("too much recursion", self.error("func f(n) {\n  return f(n + 1);\n}\nf(0);"))

    def test_step_limit_stops_endless_loops(self):
        with self.assertRaises(PivotError):
            run("while (true) { }", lambda line: None, steps=1000)

    def test_check_reports_without_running(self):
        with tempfile.TemporaryDirectory() as d:
            bad, good = Path(d, "bad.piv"), Path(d, "good.piv")
            bad.write_text("print(1);\nif (x {\n}", encoding="utf-8")
            good.write_text("print('ran');", encoding="utf-8")
            res = subprocess.run([sys.executable, "-m", "pivot", "check", str(bad)], capture_output=True, text=True)
            self.assertEqual((res.returncode, res.stdout, res.stderr), (1, "", f"{bad}: line 2: expected `)`, found `{{`\n"))
            res = subprocess.run([sys.executable, "-m", "pivot", "check", str(good)], capture_output=True, text=True)
            self.assertEqual((res.returncode, res.stdout), (0, ""))


class Strings(unittest.TestCase):
    def test_interpolation_runs_expressions(self):
        src = "year = 2021;\nprint('Pivot ${year}, next ${year + 1}, ${\"q\"}');"
        self.assertEqual(output(src), ["Pivot 2021, next 2022, q"])

    def test_escapes(self):
        self.assertEqual(output(r"print('a\tb \'c\' \${x}');"), ["a\tb 'c' ${x}"])


class Functions(unittest.TestCase):
    def test_lambdas_close_over_their_scope(self):
        src = """
func counter() {
    let n = 0;
    return () => { n += 1; return n; };
}
a = counter();
b = counter();
a(); a();
print(a(), b());
"""
        self.assertEqual(output(src), ["3 1"])

    def test_expression_lambdas_and_functions_as_values(self):
        self.assertEqual(output("apply = (f, x) => f(x);\nprint(apply(n => n * 3, 4));"), ["12"])

    def test_recursion(self):
        src = "func fib(n) { if (n < 2) { return n; } return fib(n - 1) + fib(n - 2); }\nprint(fib(15));"
        self.assertEqual(output(src), ["610"])

    def test_main_runs_after_top_level_code(self):
        self.assertEqual(output("func main() { print(x); return inf; }\nx = 'top';"), ["top"])

    def test_pre_and_base_hooks(self):
        src = """
pre print(v) { return '> ${v}'; }
func get(n) { return n; }
base get(n) { return n * 2; }
print(get(3), 'x');
"""
        self.assertEqual(output(src), ["> 6 > x"])


class Control(unittest.TestCase):
    def test_for_with_break_and_continue(self):
        src = "for (let i = 0; i < 10; i += 1) { if (i == 1) { continue; } if (i == 4) { break; } print(i); }"
        self.assertEqual(output(src), ["0", "2", "3"])

    def test_while_and_else_if(self):
        src = """
n = 0;
while (n < 7) { n += 2; }
if (n == 7) { print('seven'); } else if (n == 8) { print('eight'); } else { print('other'); }
"""
        self.assertEqual(output(src), ["eight"])

    def test_block_scope(self):
        self.assertEqual(output("x = 1;\n{ let x = 2; print(x); }\nif (true) { y = 3; }\nprint(x, y);"), ["2", "1 3"])
        with self.assertRaises(PivotError):
            output("{ let z = 1; }\nprint(z);")


class Values(unittest.TestCase):
    def test_numbers_and_equality(self):
        self.assertEqual(output("print(7 / 2, 6 / 2, 5.2, -inf, ~inf, 'n' + 1, 1 == true, <1, 'a'> == <1, 'a'>);"),
                         ["3.5 3 5.2 -inf 0 n1 false true"])

    def test_chains(self):
        src = "c = <'Pivot', 2021, true>;\nc[2] = <(2 > 1)>;\npush(c, null);\nprint(c, c.length, c[0][0]);"
        self.assertEqual(output(src), ["<'Pivot', 2021, <true>, null> 4 P"])

    def test_copy_and_reset_modifiers(self):
        src = "a = <1, <2>>;\nshared = a;\ncopy = #a;\na[1][0] = 9;\nprint(shared, copy, ~a, ~'text', a);"
        self.assertEqual(output(src), ["<1, <9>> <1, <2>> <>  <1, <9>>"])

    def test_every_example_runs(self):
        for path in sorted(EXAMPLES.glob("*.piv")):
            with self.subTest(path.name):
                self.assertTrue(output(path.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
