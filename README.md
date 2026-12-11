# Untype

Untype translates a small subset of ordinary, unannotated Python into C.
It can also run a script with guarded native calls, using the original
Python body whenever untype can't resolve the code.

### Try it

Save this as `calc.py`:

```python
def adjust(a, b):
    offset = a + 7
    return -(offset * b)
```

```sh
python3 src/main.py calc.py
cc -std=c11 -c build/calc.c -o build/calc.o
```

The output is C source, not a standalone executable. It needs GCC or Clang
and GMP headers, but no Python headers or libraries. Eligible integer
functions have two C entry points:

- `untype_big_v_adjust(const untype_int *a, const untype_int *b,
  untype_int *out)` uses arbitrary-precision integers. When including the
  generated C in the calling translation unit, initialize each value with
  `untype_int_new()`, populate it with `untype_int_literal()`, and release it
  with `untype_int_drop()`. Link the generated code with `-lgmp`.
- `untype_v_adjust(int64_t a, int64_t b, int64_t *out)` is the existing
  checked 64-bit ABI. It returns false on overflow or division by zero.

Both entry points return true when they write a result. The GMP entry point
is generated when the function can be specialized for integer arguments and
an integer return; it is not available for every Python function.

### Current subset

Functions can take positional integers, assign locals, and return integers.
Expressions support literals, `+`, `-`, `*`, `//`, `%`, and unary minus.
Branches support `if`/`elif`/`else`, integer comparisons, and short-circuit
`and`, `or`, and `not` in conditions.

### Range loops

```python
total = 0
for i in range(1, 6):
    total += i * 3
print(total)
```

This is a standalone script. Build it with `--exe`, or omit that flag to
inspect the generated C. Untype supports all three forms of `range`,
including negative steps, nested loops, `break`, `continue`, and `for`/`else`.
If a range may be empty, its target isn't considered assigned unless it
was initialized before the loop. C output assumes the built-in `range`;
`--run` falls back to Python when that name has been rebound. Standalone
scripts can also iterate over strings by Unicode code point; the iterable is
evaluated once, even if its original variable changes inside the loop. Other
iterators, comprehensions, and generator expressions are not yet lowered.

### While loops

Supported `while` conditions are evaluated again on every iteration. Nested
loops, `break`, `continue`, and `while`/`else` are supported. A variable first
assigned in the loop body is not considered assigned after the loop, because
the condition may be false before the first iteration.

### Standalone scripts

Standalone built-ins currently include `len` for strings, scalar `str`,
`bool`, `int` for integers and booleans, `abs` for integers and booleans,
and one-argument `type` for supported scalars and type values. Type values
can be printed, passed, returned, and compared for equality; arbitrary class
objects and the three-argument form of `type` are not supported.
For standalone scripts, Untype uses GMP-backed integers, including
arithmetic, comparisons, function calls, and `range` loops. These values can
grow beyond signed 64-bit limits without annotations. GMP development headers
and the library are required; compile standalone generated C with `-lgmp`
after the source file. Unsupported standalone constructs are rejected rather
than retried with limited-width integers. The legacy function-only C ABI
and guarded `--run` specialization remain `int64_t`-based. Without `--exe`,
when a whole script cannot be translated, the output can instead contain only
eligible functions, including GMP entry points where supported. These built-ins
are not specialized by `--run`; unsupported code continues in Python there.

Finite float literals can be stored, passed, returned, truth-tested and compared
with other floats in standalone scripts. Float arithmetic, formatting,
non-finite literals and mixed float/integer comparisons are not yet lowered.

Save this as `hello.py`:

```python
def hello(name):
    print("Hello", name, "!!")

def main():
    hello("God")

main()
```

```sh
python3 src/main.py --exe hello.py
./build/hello
```

Standalone scripts support direct calls between functions, simple module-level
assignments, and the usual `if __name__ == "__main__":` guard. Parameter types
are inferred from calls. Functions can pass and return integers, booleans,
strings, and `None`. They support ordinary keyword arguments and literal
defaults.

### Native strings

Strings can be built with `+`, `+=`, scalar `str()`, and f-strings without
format specifications (including `!s`). Constructed strings can be assigned,
returned, and passed to functions. Text buffers are reference-counted; emitted
C uses the GCC/Clang cleanup attribute to release them at scope exit.

Strings support equality, ordering, truth tests, membership, `len(s)`,
indexing, and slices without an explicit step. Lengths and positions count
Unicode code points, not UTF-8 bytes. Embedded NULs are preserved; lone
surrogates aren't lowered. An out-of-range index reports an `IndexError`
diagnostic in the executable.

Native methods: `find`, `rfind`, `index`, `rindex`, `count`, `startswith`,
`endswith`, `removeprefix`, `removesuffix`, `replace`, `strip`, `lstrip`,
`rstrip`, `isspace`, and `isascii`. Affix matching accepts a string, not a tuple.

This is a subset. Case conversion, stepped slices, collection-returning
methods such as `split`, encodings, and general formatting aren't yet lowered.
`--run` still executes string operations in Python.

Omitting `--exe` emits C, including an entry point for supported scripts.
Standalone builds don't fall back to Python. Use `--run` for imports,
unsupported iterators, or code that changes types dynamically.

### Recursion

Standalone scripts support direct and mutual recursion. Argument types
must stay stable across recursive calls and every return path must agree
on a result type. For example:

```python
def factorial(n):
    if n <= 1:
        return 1
    return n * factorial(n - 1)

print(factorial(10))
```

Save this as `factorial.py`. Run `python3 src/main.py --exe factorial.py`,
then `./build/factorial`. Integer arithmetic is still checked at 64 bits.
The C executable reports an error if a call chain exceeds 256 frames.

With `--run`, printing and calls between functions, including recursion,
still run in Python.

## Layout

- `src/compiler/api.py` - the two entry points
- `src/compiler/backend.py` - C includes and runtime helpers
- `src/compiler/common.py` - errors, names, AST helpers
- `src/compiler/lowering/base.py` - control flow and plain functions
- `src/compiler/lowering/integers.py` - integers, arithmetic, comparisons
- `src/compiler/lowering/values.py` - booleans, strings, printing, typed locals
- `src/compiler/lowering/loops.py` - `for ... in range(...)`
- `src/compiler/lowering/calls.py` - calls, recursion, specialisation
- `src/runner.py` - guarded Python fallback for `--run`
- `src/main.py` - command line
- `tests/` - one file per feature
