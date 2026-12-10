# Untype

Untype translates a small subset of ordinary, unannotated Python into C.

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

Run the tests with `python3 -m unittest discover -s tests -v`.
