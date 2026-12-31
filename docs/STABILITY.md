# What Gawin promises

From now on (0.5.0), a program that compiles with one version of Gawin compiles with every later one, and does the same.

## The rules

1. **The syntax never changes.** Everything that can be written today keeps its meaning: keywords, operators, `!!E`,
   `?void(!!E)`, `*mut`, `pub` / `exposed` / `#name`, receivers, `const if` / `const for`, the `__` intrinsics. New syntax
   can be added, if it does not change what existing code means.
2. **std only grows.** A module, type, function, method, constant or field of std that exists stays, with the same name,
   parameters and result. New ones can be added; nothing is removed or renamed.
3. **Deprecated is not removed.** What should no longer be used gets `__DEPRECATED("use x instead")`. It still compiles and
   works exactly as before; every use gets a warning with that text, in every new compilation. It is never taken out.
4. **The defaults stay.** `str` is UTF-16 on Windows and in the browser and UTF-8 elsewhere; `__OS_DEFAULT` follows that.
   Another default can only be chosen by a compiler option.
5. **Behaviour stays.** What a std function does (its result, its errors, when it panics) is part of its promise. Making
   something faster, or a message clearer, is allowed.

## What may still change

* **Fixes.** When the compiler accepts something the language rules forbid, or gives a wrong result, that is fixed, even if
  a program relied on it (it was never promised). The fix is listed in CHANGES.md.
* **Warnings.** New warnings can come. A warning never stops a build.
* Names that start with `__` and are not documented in LANGUAGE.md belong to the compiler and the runtime (`grt`).
* The text of error messages, the layout of `--dump` outputs, and the code that is generated.

## How to retire something in std

```
__DEPRECATED("use add() instead") pub func plus(a: i32, b: i32) -> i32 { return add(a, b) }
```

Works for functions, methods, structs, constants and globals. The warning is not given inside std, nor inside code
that is deprecated itself.

## Still to do for 1.0

* run the macOS tests on a real Intel Mac, and the C ABI tests (`tools/test_abi.py`) on real Macs
* compile-time: const and variadic type parameters, `Vector` and `String`
* a while with only fixes (no new features), and programs by other people
