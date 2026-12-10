# Untype

A Python-to-C compiler that works on ordinary, unannotated Python code.

## Why you should use Untype
Most Python-to-C tools only get you real speed if you annotate your code with types.
Untype skips that step! It analyzes unmodified Python, infers as much static type information as it safely can, and compiles the inferable parts straight to C. For the code it can't prove the types for falls back to normal Python execution, so nothing breaks; it just speeds up whatever it can.

## Current prototype

On Linux, use CPython 3.10+ with its development headers and GCC or Clang.

Save this in `examples/demo.py`:

    def add(a, b):
        return a + b

Build and import it from the output directory:

    python3 src/main.py examples/demo.py
    (cd build && python3 -c 'import demo; print(demo.add(2, 3))')

To see the lowered instructions without building the extension:

    python3 src/main.py examples/demo.py --dump-ir

The prototype accepts one unannotated two-argument function returning
`a + b`, `a - b`, or `a * b` in parameter order.
Exact integers and floats get native paths. Overflow and other operands use
the matching CPython operation. No speedup is claimed yet.

Run the integration test with `python3 -m unittest discover -s tests -v`.
