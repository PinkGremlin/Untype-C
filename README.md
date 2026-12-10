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

    if __name__ == "__main__":
        print(add(2, 3))

Build and run it:

    python3 src/main.py examples/demo.py
    ./build/demo

The default output is a Linux ELF executable linked to CPython. The input
script is embedded, but external imports are not.

Use `--emit-c` to keep the generated C, or `-o DIR` to set the output directory.
For a file containing just one supported function, `--extension` produces an
importable `.so` and `--dump-ir` prints the lowered instructions.

The executable specializes the first eligible top-level function returning
`a + b`, `a - b`, or `a * b`.
Exact integers and floats use native paths. Overflow, other operands, and
the rest of the script run through CPython.

Run the tests with `python3 -m unittest discover -s tests -v`.
