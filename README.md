# Pivot

**A small dynamic language with C-like syntax, `${}` string interpolation, chains and function hooks.**

Pivot files are plain text with a `.piv` extension. A Python interpreter (no dependencies) lexes the file, parses it into a tree and runs it. Every error names its line, like `line 4: division by zero`.

```go
func main() {
    currentYear = 2021;
    langs = <'Pivot', 'Silver'>;
    for (let i = 0; i < langs.length; i += 1) {
        print('${langs[i]} was started in ${currentYear}');
    }
    return inf;
}
```

## Install

Needs Python 3.8 or newer, nothing else.

```
pip install git+https://github.com/Frostn1/Pivot
pivot examples/helloworld.piv
```

Without installing, from a clone:

```
python -m pivot examples/hooks.piv
python -m pivot check examples/hooks.piv
```

`pivot FILE.piv` runs the file. `pivot check FILE.piv` only parses it: errors go to stderr as `FILE.piv: line N: message` and the exit code is 1.

## Examples

Every file in [`examples/`](examples) runs:

| File | Shows |
| --- | --- |
| [helloworld.piv](examples/helloworld.piv), [addition.piv](examples/addition.piv) | printing, `const` |
| [main.piv](examples/main.piv) | `func main()` and the data types |
| [strings.piv](examples/strings.piv) | `${}` interpolation, escapes, chars |
| [chains.piv](examples/chains.piv) | chains, indexing, `push`, `length` |
| [modifiers.piv](examples/modifiers.piv) | `inf`, `~` and `#` |
| [control.piv](examples/control.piv) | `if`/`else if`, `while`, `for`, `break`, `continue` |
| [functions.piv](examples/functions.piv), [lambda.piv](examples/lambda.piv) | functions, recursion, lambdas, closures |
| [hooks.piv](examples/hooks.piv) | `pre` and `base` hooks |
| [new.piv](examples/new.piv) | block scope |

## Language

### Statements

- Every statement ends with `;`. Blocks `{ }` don't.
- Comments: `// to the end of the line` and `/* across lines */`.
- Top-level code runs from top to bottom. If the file declares `func main()`, it runs after that. `main` usually ends with `return inf;`, and the value is ignored.

### Variables

```go
x = 5;            // assigns; creates x if it doesn't exist yet
let name = 'P';   // declares name in the current block
const year = 2021; // like let, but assigning to it again is an error
```

A `{ }` block, a loop body and an `if` body each get their own scope for `let` and `const`. A plain assignment to a new name creates it in the enclosing function (or at the top level), so a value set inside an `if` is still there after it.

### Data types

| Type | Values | `type(x)` |
| --- | --- | --- |
| digital | `15`, `5.2`, `inf`, `-inf` | `'digital'` |
| char | `'a'`: a string of length 1 | `'char'` |
| str | `'Pivot'` or `"Pivot"` | `'str'` |
| bool | `true`, `false` | `'bool'` |
| chain | `<'Pivot is cool', 2021, true>` | `'chain'` |
| null | `null` | `'null'` |
| func | `func` declarations, lambdas, built-ins | `'func'` |

**Numbers.** `7 / 2` is `3.5`. A result that is a whole number prints without a decimal point, so `6 / 2` prints `3`. Dividing by zero is an error.

**Strings.** `${expression}` inside a string is replaced by the value of the expression: `'Next year is ${year + 1}'`. Escapes: `\n`, `\t`, `\'`, `\"`, `\\`, and `\$` for a literal `$`. `+` with a string on either side joins the two as text: `'a' + 1` is `'a1'`.

**Chains** are arrays. `c[0]` reads an item, `c[0] = x` changes one, `c.length` is the size, `push(c, x)` adds to the end, and `<1> + <2>` joins two chains. Strings also have `length` and `s[0]`. Indexes start at 0 and must be in range.

**Truth.** `false`, `null`, `0`, `''` and `<>` count as false in `if`, `while`, `&&`, `||` and `!`. Everything else is true.

**Equality.** `==` and `!=` never convert types: `1 == true` is `false`, `<1, 'a'> == <1, 'a'>` is `true`.

### Operators

From loosest to tightest:

| | |
| --- | --- |
| `\|\|` | or |
| `&&` | and |
| `==` `!=` | equal, not equal |
| `<` `>` `<=` `>=` | compare two numbers or two strings |
| `+` `-` | add, subtract, join |
| `*` `/` `%` | multiply, divide, remainder |
| `-x` `!x` `~x` `#x` | negate, not, blank, copy |

Assignments also come as `+=`, `-=`, `*=`, `/=` and `%=`.

### Runes and modifiers

- `inf` is infinity, `-inf` minus infinity, and `~inf` is `0`.
- `~x` gives the blank value of x's type: `0`, `''`, `false`, `<>` or `null`. It doesn't change `x`.
- `#x` gives a deep copy. Plain `=` shares a chain, so changing one changes the other; `#` doesn't.

### Control flow

```go
if (n % 2 == 0) { print('even'); } else if (n == 1) { print('one'); } else { print('odd'); }
while (n > 0) { n -= 1; }
for (let i = 0; i < 10; i += 1) { if (i == 3) { continue; } if (i == 6) { break; } }
```

Bodies always take braces. Any part of a `for` header can be left out: `for (;;) { ... }` loops until `break`.

### Functions

```go
func add(a, b) {
    return a + b;
}

const double = x => x * 2;
const sum = (a, b) => { return a + b; };
```

Functions are values: pass them to other functions and return them. A lambda keeps the variables of the scope it was made in (a closure). Calling with the wrong number of arguments is an error. Top-level `func` declarations can be called before the line they are on.

Built-ins: `print(...)` prints its arguments separated by spaces, `push(chain, value)`, and `type(value)`.

### Hooks: `pre` and `base`

A hook wraps every call to a function by name, built-in or your own.

```go
// pre runs before the function, on each argument; what it returns is passed on.
pre print(value) {
    return '> ${value}';
}

func get(num) {
    return num;
}

// base runs after the function, on its result; what it returns is the call's result.
base get(num) {
    return num * 2;
}

func main() {
    let num = 3;
    print(num);      // > 3
    num = get(num);
    print(num);      // > 6
    return inf;
}
```

Inside a hook, a call to the hooked function goes straight to it, so `pre print` can call `print` without calling itself.

## Choices I made

The original spec left some things open or had quirks. I picked the familiar behaviour:

1. **Entry point.** The spec says programs start at `main`, the old examples run top-level code. Both work: top-level code runs first, then `main()` if it exists. `return inf` is accepted and ignored.
2. **`print`, not `out`.** The old examples used `out(...)`; they now use `print`, as in the spec.
3. **`let` and `const`, not `init`.** The spec's `init num = 3;` is written `let num = 3;`. `const` can't be assigned again.
4. **Hooks** are written like functions, `pre print(num) { ... }`, without the old `(int num : { ... })` form or parameter types. A hook takes exactly one parameter, and `pre` runs once per argument. The spec's `get` example now declares `func get`.
5. **`char`** is a string of length 1. Single and double quotes both make strings.
6. **Chains** use `<...>`. Because `>` closes the chain, a comparison inside one needs parentheses: `<(a > b), 2>`. Chains have `length`. The spec's `id` and `markup` fields are not there; a dynamic interpreter has no fixed item size to report.
7. **`&` (memory address)** is not part of the language. Pivot values have no stable address, so `&x` is an error that says so.
8. **`~x`** returns a blank value and leaves `x` as it was.
9. **Numbers.** One `digital` type; division gives a decimal when it has to (`7 / 2` is `3.5`). Divide by zero is an error rather than `inf`.
10. **Strings and `+`.** `+` joins when either side is a string, as in JavaScript. Other mixes, like `'a' - 1`, are errors.
11. **`==` is strict**: different types are never equal.
12. **C-style control flow** (`if`, `while`, `for`, `break`, `continue`, `&&`, `||`, `!`) is added, since the spec says the grammar is close to C. Bodies need braces.
13. **Recursion** stops at 200 calls deep with an error instead of crashing.
14. The operators in `New Ideas.md` (`->`, `*>` and the rest) are not implemented.

## Tests

```
python -m unittest discover -s tests -t .
```
