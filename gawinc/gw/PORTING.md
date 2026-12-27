(History: how gawinc was translated from C++ to Gawin. The C++ version is gone, and so is the test that compared the two; the notes on how the Gawin source is
organised still hold.)

# How the C++ compiler maps to the Gawin one (gawinc/src/*.hpp, *.inc -> gawinc/gw/src/*.gw)
Rule: `--emit-ir` writes the same bytes as the C++ gawinc for every program and target (tools/test_selfhost.py).
* One struct `Compiler` (types.gw), one method per C++ method, snake_case. `fs` -> `c.f()` (entry 0 = no function).
  `fs->module` / `fs->file` -> `c.cur_module` / `c.cur_file`. `V` -> `Val`, `LV` -> `Place`, `Local*` -> index into c.locals.
* C++ exceptions: `c.fail(pos, msg, hint)` keeps the first error and sets `c.failed`; everything after it does nothing
  until a statement (or whatever had the try block) takes the error with `c.caught()`.
* Names must be made (new_tmp, new_label) in the same order as in C++.
* `main.gw` only starts `driver.gw` (the command line), because gawinls contains the compiler too (gawinls/gw/src/main.gw).
* `tools.gw` has no C++ counterpart in gawinc: it is what gawinls needs, and off (`c.rec.on`) when gawinc runs.
