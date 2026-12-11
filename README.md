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
for checked arithmetic, but no Python headers or libraries. C callers pass
two `int64_t` values and an `int64_t *` to `untype_v_adjust`. A true return
means the result was written. False means overflow or division by zero.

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
`--run` falls back to Python when that name has been rebound. Other
iterators, comprehensions, generator expressions, and `while` stay in Python.

### Standalone scripts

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
defaults. Strings support equality, truth tests, and UTF-8 output; simple
f-strings work inside `print`.

Omitting `--exe` emits C, including an entry point for supported scripts.unsupported iterators, recursion, or code that changes types dynamically.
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

With `--run`, printing and calls between functions still run in Python.

Run the tests with `python3 -m unittest discover -s tests -v`.

### Guarded execution

Run a script with `python3 src/main.py --run calc.py`. Arguments after
`--` go to the script. The runner builds a temporary shared library using
`cc`; the original Python code handles everything outside the native subset.

Only exact `int` arguments in the signed 64-bit range enter C. Other types,
overflow, and tracing or profiling use Python. For now, the runner only
accepts native results in CPython's small-integer cache (-5 through 256);
larger results are replayed in Python to preserve object identity.

The runner preserves function signatures, but it changes their bytecode.
It is not a standalone executable.
