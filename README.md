# Untype

A Python-to-C compiler that works on ordinary, unannotated Python code.

## Why you should use Untype
Most Python-to-C tools only get you real speed if you annotate your code with types.
Untype skips that step! It analyzes unmodified Python, infers as much static type information as it safely can, and compiles the inferable parts straight to C. For the code it can't prove the types for falls back to normal Python execution, so nothing breaks; it just speeds up whatever it can.