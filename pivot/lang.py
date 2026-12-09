"""Pivot: lex and parse a .piv file into a tree, then run it."""
import re
import sys
from dataclasses import dataclass, field

VERSION = "2.0.0"
INF = float("inf")
ESCAPES = {"n": "\n", "t": "\t"}
BLANKS = {"digital": 0, "char": "", "str": "", "bool": False, "null": None}


class PivotError(Exception):
    pass


@dataclass
class Token:
    kind: str  # str, num, name, op, end
    text: str
    line: int


TOKEN = re.compile(r"""
    (?P<skip>\s+|//[^\n]*|/\*[\s\S]*?\*/)
  | (?P<str>'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*")
  | (?P<bad>/\*|['"])
  | (?P<num>\d+(?:\.\d+)?)
  | (?P<name>[A-Za-z_]\w*)
  | (?P<op>=>|==|!=|<=|>=|&&|\|\||[-+*/%]=|[-+*/%=<>!~#&(){}\[\],;.])
""", re.X)


def lex(text, line=1):
    tokens, pos = [], 0
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m:
            raise PivotError(f"line {line}: unexpected `{text[pos]}`")
        # Not m.lastgroup: Brython, which runs the browser playground, lacks it.
        kind = next(k for k, v in m.groupdict().items() if v is not None)
        if kind == "bad":
            raise PivotError(f"line {line}: unclosed {'comment' if m.group() == '/*' else 'string'}")
        if kind != "skip":
            tokens.append(Token(kind, m.group(), line))
        line += m.group().count("\n")
        pos = m.end()
    tokens.append(Token("end", "end of file", line))
    return tokens


def number(text):
    value = float(text)
    return int(value) if value.is_integer() else value


class Parser:
    """Statements are tuples (kind, line, ...); so are expressions."""

    def __init__(self, text, line=1):
        self.tokens, self.i = lex(text, line), 0
        self.in_func, self.loops, self.hooks = False, 0, set()

    def peek(self, ahead=0):
        return self.tokens[min(self.i + ahead, len(self.tokens) - 1)]

    def next(self):
        tok = self.tokens[self.i]
        self.i = min(self.i + 1, len(self.tokens) - 1)
        return tok

    def fail(self, message, tok=None):
        raise PivotError(f"line {(tok or self.peek()).line}: {message}")

    def at(self, text):
        tok = self.peek()
        return tok.kind == "op" and tok.text == text

    def accept(self, text):
        if self.at(text):
            self.next()
            return True
        return False

    def expect(self, text):
        if not self.accept(text):
            self.fail(f"expected `{text}`, found `{self.peek().text}`")

    def end(self):
        """A missing `;` is reported on the line it belongs to, not where the next statement starts."""
        if not self.accept(";"):
            self.fail(f"expected `;` after `{self.tokens[self.i - 1].text}`", self.tokens[self.i - 1])

    def name(self):
        if self.peek().kind != "name":
            self.fail(f"expected a name, found `{self.peek().text}`")
        return self.next().text

    def program(self):
        body = []
        while self.peek().kind != "end":
            body.append(self.statement())
        return body

    def block(self):
        self.expect("{")
        body = []
        while not self.accept("}"):
            if self.peek().kind == "end":
                self.fail("missing `}`")
            body.append(self.statement())
        return body

    def params(self):
        self.expect("(")
        params = []
        while not self.accept(")"):
            params.append(self.name())
            if not self.accept(","):
                self.expect(")")
                break
        return params

    def body(self):
        """A function body: a `{ }` block, or for a lambda a single expression."""
        outer = self.in_func, self.loops
        self.in_func, self.loops = True, 0
        body = self.block() if self.at("{") else self.expr()
        self.in_func, self.loops = outer
        return body

    def declared(self, what):
        params = self.params()
        if not self.at("{"):
            self.fail(f"expected `{{` to start the body of {what}, found `{self.peek().text}`")
        return params, self.body()

    def statement(self):
        tok = self.peek()
        word = tok.text if tok.kind == "name" else None
        if word == "func" and self.peek(1).kind == "name":
            self.next()
            name = self.name()
            return ("func", tok.line, name, *self.declared(f"`{name}`"))
        if word in ("pre", "base") and self.peek(1).kind == "name":
            self.next()
            name = self.name()
            if (word, name) in self.hooks:
                self.fail(f"`{word} {name}` is declared twice", tok)
            self.hooks.add((word, name))
            params, body = self.declared(f"`{word} {name}`")
            if len(params) != 1:
                self.fail(f"`{word} {name}` takes exactly one parameter", tok)
            return ("hook", tok.line, word, name, params, body)
        if word in ("let", "const"):
            self.next()
            name = self.name()
            value = ("lit", tok.line, None)
            if self.accept("="):
                value = self.expr()
            elif word == "const":
                self.fail(f"`const {name}` needs a value")
            self.end()
            return ("let", tok.line, name, value, word == "const")
        if word == "if":
            self.next()
            cond, body, other = self.condition(), self.block(), []
            if self.peek().text == "else" and self.peek().kind == "name":
                self.next()
                other = [self.statement()] if self.peek().text == "if" else self.block()
            return ("if", tok.line, cond, body, other)
        if word == "while":
            self.next()
            cond = self.condition()
            return ("while", tok.line, cond, self.loop_body(), None)
        if word == "for":
            self.next()
            self.expect("(")
            init = None if self.at(";") else self.statement() if self.peek().text in ("let", "const") else self.simple()
            if init is None or init[0] != "let":
                self.expect(";")
            cond = ("lit", tok.line, True) if self.at(";") else self.expr()
            self.expect(";")
            step = None if self.at(")") else self.simple()
            self.expect(")")
            return ("for", tok.line, init, ("while", tok.line, cond, self.loop_body(), step))
        if word == "return":
            if not self.in_func:
                self.fail("`return` outside a function")
            self.next()
            value = ("lit", tok.line, None) if self.at(";") else self.expr()
            self.end()
            return ("return", tok.line, value)
        if word in ("break", "continue"):
            if not self.loops:
                self.fail(f"`{word}` outside a loop")
            self.next()
            self.end()
            return (word, tok.line)
        if self.at("{"):
            return ("block", tok.line, self.block())
        node = self.simple()
        self.end()
        return node

    def condition(self):
        self.expect("(")
        cond = self.expr()
        self.expect(")")
        return cond

    def loop_body(self):
        self.loops += 1
        body = self.block()
        self.loops -= 1
        return body

    def simple(self):
        """An expression, or an assignment to a name or a chain item."""
        node = self.expr()
        tok = self.peek()
        if tok.kind == "op" and tok.text in ("=", "+=", "-=", "*=", "/=", "%="):
            if node[0] not in ("name", "index"):
                self.fail(f"cannot assign to this; only to a name or `chain[i]`", tok)
            self.next()
            value = self.expr()
            if tok.text != "=":
                value = ("bin", tok.line, tok.text[0], node, value)
            return ("assign", tok.line, node, value)
        return ("expr", node[1], node)

    def binary(self, ops, operand):
        node = operand()
        while self.peek().kind == "op" and self.peek().text in ops:
            tok = self.next()
            node = ("bin", tok.line, tok.text, node, operand())
        return node

    # Precedence, loosest first: || && equality comparison sum product unary postfix atom.
    def expr(self):
        return self.binary(("||",), self.conj)

    def conj(self):
        return self.binary(("&&",), self.equality)

    def equality(self):
        return self.binary(("==", "!="), self.comparison)

    def comparison(self):
        return self.binary(("<", ">", "<=", ">="), self.sum)

    def sum(self):
        return self.binary(("+", "-"), self.product)

    def product(self):
        return self.binary(("*", "/", "%"), self.unary)

    def unary(self):
        tok = self.peek()
        if tok.kind == "op" and tok.text == "&":
            self.fail("`&` (memory address) is not part of Pivot")
        if tok.kind == "op" and tok.text in ("-", "!", "~", "#"):
            self.next()
            return ("unary", tok.line, tok.text, self.unary())
        return self.postfix()

    def postfix(self):
        node = self.atom()
        while True:
            tok = self.peek()
            if self.accept("("):
                args = []
                while not self.accept(")"):
                    args.append(self.expr())
                    if not self.accept(","):
                        self.expect(")")
                        break
                node = ("call", tok.line, node, args)
            elif self.accept("["):
                node = ("index", tok.line, node, self.expr())
                self.expect("]")
            elif self.accept("."):
                node = ("field", tok.line, node, self.name())
            else:
                return node

    def atom(self):
        tok = self.peek()
        if tok.kind == "num":
            return ("lit", tok.line, number(self.next().text))
        if tok.kind == "str":
            return self.string(self.next())
        if tok.kind == "name":
            words = {"true": True, "false": False, "null": None, "inf": INF}
            if tok.text in words:
                return ("lit", self.next().line, words[tok.text])
            if self.peek(1).text == "=>":
                self.next()
                self.next()
                return ("lambda", tok.line, [tok.text], self.body())
            return ("name", self.next().line, tok.text)
        if self.at("("):
            # `(a, b) => ...` is a lambda: look past the matching `)` for `=>`.
            depth, j = 0, self.i
            while self.tokens[j].kind != "end":
                if self.tokens[j].kind == "op" and self.tokens[j].text in ("(", ")"):
                    depth += 1 if self.tokens[j].text == "(" else -1
                    if depth == 0:
                        break
                j += 1
            if self.tokens[j].kind != "end" and self.tokens[j + 1].text == "=>":
                params = self.params()
                self.next()
                return ("lambda", tok.line, params, self.body())
            self.next()
            node = self.expr()
            self.expect(")")
            return node
        if self.accept("<"):
            # Items stop below comparison level, so the `>` that follows closes the chain.
            items = []
            while not self.accept(">"):
                if self.peek().kind == "end":
                    self.fail("missing `>` to close the chain", tok)
                items.append(self.sum())
                if not self.accept(","):
                    self.expect(">")
                    break
            return ("chain", tok.line, items)
        self.fail(f"expected a value, found `{tok.text}`")

    def string(self, tok):
        body, parts, text, i = tok.text[1:-1], [], "", 0
        while i < len(body):
            if body[i] == "\\":
                text += ESCAPES.get(body[i + 1], body[i + 1])
                i += 2
            elif body.startswith("${", i):
                depth, j = 1, i + 2
                while j < len(body) and depth:
                    depth += {"{": 1, "}": -1}.get(body[j], 0)
                    j += 1
                if depth:
                    self.fail("unclosed `${` in string", tok)
                inner = Parser(body[i + 2:j - 1], tok.line)
                inner.in_func = self.in_func
                parts += [text, inner.expr()]
                if inner.peek().kind != "end":
                    inner.fail(f"unexpected `{inner.peek().text}` inside `${{}}`")
                text, i = "", j
            else:
                text += body[i]
                i += 1
        if not parts:
            return ("lit", tok.line, text)
        return ("interp", tok.line, parts + [text])


@dataclass
class Func:
    name: str
    params: list
    body: object  # a list of statements, or one expression for `x => x * 2`
    scope: object


@dataclass
class Builtin:
    name: str
    run: object


class Scope:
    def __init__(self, parent=None, function=False):
        self.vars, self.consts, self.parent = {}, set(), parent
        self.function = function

    def find(self, name):
        scope = self
        while scope and name not in scope.vars:
            scope = scope.parent
        return scope


class Return(Exception):
    def __init__(self, value):
        self.value = value


class Break(Exception):
    pass


class Continue(Exception):
    pass


def kind(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "digital"
    if isinstance(v, str):
        return "char" if len(v) == 1 else "str"
    if isinstance(v, list):
        return "chain"
    return "func"


def show(v, nested=False):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return f"'{v}'" if nested else v
    if isinstance(v, float):
        return "inf" if v == INF else "-inf" if v == -INF else repr(v)
    if isinstance(v, list):
        return "<" + ", ".join(show(x, True) for x in v) + ">"
    if isinstance(v, (Func, Builtin)):
        return f"<func {v.name}>"
    return str(v)


def truthy(v):
    return v not in (None, False, 0, "") and v != []


def same(a, b):
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return kind(a) == kind(b) and a == b


def deep(v):
    return [deep(x) for x in v] if isinstance(v, list) else v


def digital(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


class Interpreter:
    """Runs a parsed program. Printed lines go to `write`; `steps` caps loop turns and calls."""

    def __init__(self, write, steps=None):
        self.write, self.steps, self.depth = write, steps, 0
        self.hooks, self.hooking = {}, set()
        builtins = Scope()
        builtins.vars = {
            "print": Builtin("print", lambda args, line: self.write(" ".join(show(a) for a in args))),
            "push": Builtin("push", self.push),
            "type": Builtin("type", lambda args, line: kind(self.arity("type", args, 1, line)[0])),
        }
        self.globals = Scope(builtins, function=True)

    def fail(self, line, message):
        raise PivotError(f"line {line}: {message}")

    def arity(self, name, args, count, line):
        if len(args) != count:
            self.fail(line, f"`{name}` takes {count} argument{'s' if count != 1 else ''}, got {len(args)}")
        return args

    def push(self, args, line):
        chain, value = self.arity("push", args, 2, line)
        if not isinstance(chain, list):
            self.fail(line, f"`push` needs a chain first, got {kind(chain)}")
        chain.append(value)

    def tick(self, line):
        if self.steps is not None:
            self.steps -= 1
            if self.steps < 0:
                self.fail(line, "stopped: the program ran too long")

    def run(self, program):
        for stmt in program:
            if stmt[0] in ("func", "hook"):
                self.execute(stmt, self.globals)
        for stmt in program:
            if stmt[0] not in ("func", "hook"):
                self.execute(stmt, self.globals)
        main = self.globals.vars.get("main")
        if isinstance(main, Func):
            self.call(main, [], 0)

    def block(self, body, scope):
        for stmt in body:
            self.execute(stmt, scope)

    def execute(self, stmt, scope):
        kind_, line = stmt[0], stmt[1]
        if kind_ == "expr":
            self.eval(stmt[2], scope)
        elif kind_ == "let":
            name = stmt[2]
            if name in scope.vars:
                self.fail(line, f"`{name}` is already declared in this block")
            scope.vars[name] = self.eval(stmt[3], scope)
            if stmt[4]:
                scope.consts.add(name)
        elif kind_ == "assign":
            self.assign(stmt[2], self.eval(stmt[3], scope), scope)
        elif kind_ == "func":
            scope.vars[stmt[2]] = Func(stmt[2], stmt[3], stmt[4], scope)
        elif kind_ == "hook":
            self.hooks[stmt[2], stmt[3]] = Func(f"{stmt[2]} {stmt[3]}", stmt[4], stmt[5], scope)
        elif kind_ == "if":
            self.block(stmt[3] if truthy(self.eval(stmt[2], scope)) else stmt[4], Scope(scope))
        elif kind_ == "while":
            while truthy(self.eval(stmt[2], scope)):
                self.tick(line)
                try:
                    self.block(stmt[3], Scope(scope))
                except Break:
                    break
                except Continue:
                    pass
                if stmt[4]:
                    self.execute(stmt[4], scope)
        elif kind_ == "for":
            inner = Scope(scope)
            if stmt[2]:
                self.execute(stmt[2], inner)
            self.execute(stmt[3], inner)
        elif kind_ == "block":
            self.block(stmt[2], Scope(scope))
        elif kind_ == "return":
            raise Return(self.eval(stmt[2], scope))
        elif kind_ == "break":
            raise Break()
        else:
            raise Continue()

    def assign(self, target, value, scope):
        line = target[1]
        if target[0] == "index":
            chain, i = self.item(target, scope)
            if not isinstance(chain, list):
                self.fail(line, f"cannot change a {kind(chain)} by index; only chains")
            chain[i] = value
            return
        name = target[2]
        home = scope.find(name)
        if home is None:
            home = scope
            while not home.function:
                home = home.parent
        elif name in home.consts:
            self.fail(line, f"`{name}` is a const")
        elif home.parent is None:
            self.fail(line, f"`{name}` is built in; declare your own with `func {name}` or `let {name}`")
        home.vars[name] = value

    def item(self, node, scope):
        seq, i = self.eval(node[2], scope), self.eval(node[3], scope)
        if not isinstance(seq, (list, str)):
            self.fail(node[1], f"cannot index a {kind(seq)}")
        if not digital(i) or i != int(i):
            self.fail(node[1], f"an index must be a whole number, got {show(i, True)}")
        if not 0 <= i < len(seq):
            self.fail(node[1], f"index {show(i)} is out of range for length {len(seq)}")
        return seq, int(i)

    def eval(self, node, scope):
        kind_, line = node[0], node[1]
        if kind_ == "lit":
            return node[2]
        if kind_ == "name":
            home = scope.find(node[2])
            if home is None:
                self.fail(line, f"`{node[2]}` is not defined")
            return home.vars[node[2]]
        if kind_ == "interp":
            return "".join(p if isinstance(p, str) else show(self.eval(p, scope)) for p in node[2])
        if kind_ == "chain":
            return [self.eval(x, scope) for x in node[2]]
        if kind_ == "lambda":
            return Func("lambda", node[2], node[3], scope)
        if kind_ == "index":
            seq, i = self.item(node, scope)
            return seq[i]
        if kind_ == "field":
            value = self.eval(node[2], scope)
            if node[3] != "length" or not isinstance(value, (list, str)):
                self.fail(line, f"a {kind(value)} has no field `{node[3]}`; chains and strings have `length`")
            return len(value)
        if kind_ == "call":
            return self.call_node(node, scope)
        if kind_ == "unary":
            op, v = node[2], self.eval(node[3], scope)
            if op == "!":
                return not truthy(v)
            if op == "#":
                return deep(v)
            if op == "~":
                if isinstance(v, (Func, Builtin)):
                    self.fail(line, "cannot reset a func with `~`")
                return [] if isinstance(v, list) else BLANKS[kind(v)]
            if not digital(v):
                self.fail(line, f"cannot negate a {kind(v)}")
            return -v
        op = node[2]
        if op in ("&&", "||"):
            left = truthy(self.eval(node[3], scope))
            if left == (op == "||"):
                return left
            return truthy(self.eval(node[4], scope))
        return self.binary(op, self.eval(node[3], scope), self.eval(node[4], scope), line)

    def binary(self, op, a, b, line):
        if op == "==":
            return same(a, b)
        if op == "!=":
            return not same(a, b)
        if op == "+" and (isinstance(a, str) or isinstance(b, str)):
            return show(a) + show(b)
        if op == "+" and isinstance(a, list) and isinstance(b, list):
            return a + b
        if op in ("<", ">", "<=", ">=") and (digital(a) and digital(b) or isinstance(a, str) and isinstance(b, str)):
            return {"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]
        if not (digital(a) and digital(b)) or op in ("<", ">", "<=", ">="):
            self.fail(line, f"cannot use `{op}` on {kind(a)} and {kind(b)}")
        if op in ("/", "%") and b == 0:
            self.fail(line, "division by zero")
        result = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b,
                  "/": lambda: a / b, "%": lambda: a % b}[op]()
        return int(result) if isinstance(result, float) and result.is_integer() else result

    def call_node(self, node, scope):
        f, args, line = self.eval(node[2], scope), [self.eval(a, scope) for a in node[3]], node[1]
        name = node[2][2] if node[2][0] == "name" else None
        if not isinstance(f, (Func, Builtin)):
            self.fail(line, f"`{name}` is not a function" if name else f"cannot call a {kind(f)}")
        pre, base = self.hooks.get(("pre", name)), self.hooks.get(("base", name))
        if name in self.hooking or not (pre or base):
            return self.call(f, args, line)
        # Calls to `name` inside its own hooks go straight to the function, or a hook would call itself.
        self.hooking.add(name)
        try:
            if pre:
                args = [self.call(pre, [a], line) for a in args]
            result = self.call(f, args, line)
            return self.call(base, [result], line) if base else result
        finally:
            self.hooking.discard(name)

    def call(self, f, args, line):
        if isinstance(f, Builtin):
            return f.run(args, line)
        self.arity(f.name, args, len(f.params), line)
        self.tick(line)
        if self.depth >= 200:
            self.fail(line, f"too much recursion: `{f.name}` is 200 calls deep")
        scope = Scope(f.scope, function=True)
        scope.vars = dict(zip(f.params, args))
        self.depth += 1
        try:
            if not isinstance(f.body, list):
                return self.eval(f.body, scope)
            self.block(f.body, scope)
        except Return as r:
            return r.value
        finally:
            self.depth -= 1


def parse(text):
    return Parser(text).program()


def run(text, write, steps=None):
    """Parses and runs Pivot source; each printed line is passed to `write` without its newline."""
    program = parse(text)
    # Each Pivot call is about a dozen Python frames; 200 calls deep needs more than the default 1000.
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 6000))
    Interpreter(write, steps).run(program)
