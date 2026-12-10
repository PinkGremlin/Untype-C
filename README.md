# Untype

Untype translates a small subset of ordinary, unannotated Python into C.
It can also run a script with guarded native calls, using the original
Python body whenever a native assumption doesn't hold.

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
`and`, `or`, and `not` in conditions. Loops aren't compiled.

### Standalone scripts

Save this as `hello.py`:

```python
print("Hello world")
```

```sh
python3 src/main.py --exe hello.py
./build/hello
```

Standalone scripts allow top-level positional calls to earlier functions
and the usual `if __name__ == "__main__":` guard. They can print string
literals and integer expressions. Strings are written as UTF-8. Omitting
`--exe` still emits C, including a C entry point for supported scripts.

Standalone builds don't fall back to Python. Use `--run` for scripts that
need imports, loops, dynamic values, or other unsupported operations.
With `--run`, printing stays in Python.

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
