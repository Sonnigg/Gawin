# Gawin language reference (as implemented by gawinc)

This describes what the compiler accepts and checks. Everything already defined by Gawin keeps its meaning; the
additions made while building the compiler are marked **(addition)**.

## Basics
* Files are UTF-8. `//` and `/* */` comments. A `//@GRT-GW` comment marks a std file that is always included.
* `module a::b` names the module of a file; `import name` loads a module.
* **`module acme::shop, shop, store`** **(addition)**: one module with several names. They all mean the same everywhere:
  `import store`, `shop::pay()`, `acme::shop::Cart`. The first one is the main name, the one that error messages show.
  * The names belong to the module, not to the file: once one file says so, another file that only says `module store`
    is part of the same module (and sees what is not `pub`). It does not matter which file is loaded first.
  * Two modules that share a name are therefore one module. If both define the same thing, that is the usual "defined twice".
  * A module of your program goes before another name of a std module: with your own `module vector`, `vector::` is yours.
  * A second `module` line is something else: it starts another module from there on.
* **Modules and imports** **(addition)**:
  * A module is **all its files**: every file in a folder that says `module shop` belongs to `shop`, and importing
    one of them (or `import shop`) loads them all. Since 0.6.0 that holds for std too, and for folders named after a system
    (`windows linux macos browser none`) inside of a module's folder: their files belong to the folder above, and only the one of the
    system that is compiled for is loaded. A module can also have files in other folders (they say
    `module shop` and are imported by their path, like `tests/modules/bad/visbad.gw`).
  * **Which one is meant (0.6.0):** what a module declares itself goes before what it imports, whether that is a struct, an
    enum, a variant or an alias; and what others make `pub` goes before what they keep private. `import json` in a file
    that is called `json.gw` itself finds the other one.
  * `import a::b::c` is looked up in the importing file's folder and in every `-I` folder (gwpm adds each
    dependency's `src`): `a/b/c.gw`, the folder `a/b/c/` (its files of that module), a file named `c.gw`, and any file
    that says `module a::b::c` whatever its file name. Then the standard library, where the path picks the file
    (`import win32::ui::shell::common` loads `.../win32/ui/shell/common.gw`). Folder and file names match regardless
    of case. Modules may import each other (cycles are fine).
  * **`import "path"`** **(addition)**: a path from the importing file's folder (or an absolute one, `/` or `\`):
    a file (`import "../modules/shop"`, the `.gw` may be left out) or a folder (all its `.gw` files). Shell patterns
    work in every part: `*` and `?` in a name, `[ab]`, and `**` for any number of folders
    (`import "../modules/*"`, `import "lib/**/*_util"`). Names match regardless of case. The modules of the files
    found are what becomes nameable (`import "../modules/renamed_module"` gives `fancy_name::...` if that file says
    `module fancy_name`). No match is an error: `no file or folder matches the import "..."`.
  * A module of the program can only be **named** where it is imported: `shop::Item` in a file of module `app` needs
    `import shop` in some file of `app`. Values that arrive from elsewhere need no import: if `mid::item()` returns a
    `shop::Item`, its pub fields and methods are usable without importing `shop`. (Standard-library modules that are
    always loaded, like `core::vector`, need no import.)
  * Errors say which case it is: `there is no module 'shp'` (with a suggestion), `module 'shop' has no function
    'with_taxes'`, `... is in module 'shop', which is not imported here`, `... is private to module 'shop'`.
  * A qualifier must name the declaring module: `kit::Item` is an error even when only `shop` has an `Item`.
* Every name belongs to its module **(addition)**: two modules may both declare `Point`; write `alpha::Point` /
  `beta::Point`. An unqualified name means the current module's declaration, then the runtime's; if several imported
  modules declare it and neither applies, the compiler asks you to write the module.
* Statements end at a newline (or `;`). Blocks use `{ }`.
* Names: structs/enums/variants PascalCase, functions/variables snake_case, constants SCREAMING_SNAKE_CASE, enum members
  lowercase. The compiler warns about violations (Gawin Style Guide).

## Types
`i8..i128 u8..u128 isize usize f32 f64 f128 bool char void`, `str` (string view), `ptr[T]` (raw pointer), `&T`
(reference), `[]T` (slice), `[N]T` (array), `?T` (optional), `!!E` (error path), structs, enums, variants, `type` aliases.

* **No implicit conversions** between numeric types; literals take the type their context expects. Use `as`.
* `str` is `str[__OS_DEFAULT]`: UTF-16 (`str[u16]`) on Windows and in the browser, UTF-8 (`str[u8]`) elsewhere. String literals are
  encoded for the type they are used as. `.to_utf8()` / `.to_utf16()` convert **(addition)**.
* `f128` is IEEE binary128 everywhere (software implementation in `std/grt/Quad.gw`).
* `0 as T` is the empty value of any `T` (0, `none`, `""`, zero-filled struct); `0 as ptr[T]` is the null pointer.
* `T {}` is a zero-filled struct; otherwise a struct literal must give every field (or the field needs a default), or
  end with `..`: the fields not written take their default, or zero **(addition)**: `WNDCLASSEXW { cbSize: 80, .. }`.
* Function pointers **(addition)**: `func(T, U) -> R`, `stdcall func(hwnd: HWND, msg: u32) -> LRESULT` (parameter names
  are optional). A function name used as a value is its address; call through any value of that type, also a struct
  field: `vtbl.Release(obj)`. The calling convention is part of the type. Turning a raw pointer into one needs `unsafe`.
* `==` / `!=` **(addition)** compare structs, arrays, optionals and variants by their parts. A type with
  `func equals(other: &T) -> bool` is compared by it: `Vector` (same length, equal elements) and `String` (same text) have one, so a struct
  of them compares what it holds. A struct with a `drop()` of its own and no `equals()` cannot be compared (compile error): its fields
  may only say where its memory is.
* Constant arrays **(addition)**: `const TABLE: [4]u32 = [1, 2, 4, 8]` is a read-only global, indexed in place.

## Functions
    func name[type T, const n: i32 = 2](a: T, l, r: f64, f64, rest: Types...) -> T, !!str { ... }
* Generic parameters are inferred from the arguments or given explicitly (`root[3](x)`, `Duo[i32, str]::new(..)`), also those of a
  method: `b.conv[f64](1)`, `t.as_str[u8]()` **(addition)**. (`x.list[0]()` stays an index when `list` is a field of `x`.)
* `const` generic parameters are compile-time values (`const if n == 2`, `const match mode`).
* Types can be compared **(addition)**: `T == u8`, `T != str`, `Vector[i32] == T` is a `bool` known at compile time (an alias is the
  type it names), in `const if`, in ordinary code and in functions that run at compile time. `const match T { u8, u16 then ...
  Vector[i32] then ...  Display then ...  default then ... }` picks by type, or by a trait the type has. (`$(T) == "u8"` compares the
  names as text and still works, but a misspelt name never matches; `T == u8` is checked.)
* `type... Types` / `args: Types...` are variadic type packs (used by `Tuple`); `sizeof(Types)` is their count.
* Receivers: `for x: T => { func f() }` (methods, `x.f()`), `for static T => { }` (`T::f()`), `for mut x: T` and
  `for *mut x: T` (methods that change `x`, see References), several types at once (`for c: u8, u16 =>`). `func () -> T` inside a receiver is the call operator
  (`x()`). Static functions of a generic type called without type arguments use the `for static T[default, ...]` block.
* Named and default arguments: `f(1, b = 2)`.
* A function whose result type is not `void` must return on every path (checked).
* `__DEPRECATED("use add() instead") func plus(...)` **(addition)**: the function (method, struct, constant, global) still works as
  before, and every place that uses it gets a warning with the text. Not inside std, and not inside something that is deprecated
  itself. This is how std retires something without removing it (see STABILITY.md).
* **A module defines a function once.** A second one with the same name (or a second method for the same receiver type) is
  an error. Allowed: the same name in another module (yours wins over the std's), for another receiver type
  (`Vector[u8]` beside `Vector[type T]`: the more specific one wins), static beside method, a `#name` of another file, the
  branches of a `const if`, and repeated `extern` declarations.

## Traits **(addition)**
A trait is a `for` block with a name and functions without bodies:

    pub for Display => { func as_str() -> str }          // methods: x.as_str()
    pub for static Default => { func default() -> Self }  // static functions: T::default()

* Traits are **structural**: a type has a trait when it has every listed function with the same parameters and result
  (`Self` stands for the type). There is no `impl Display for T` - writing the methods is enough.
* Bounds on generic parameters: `func show[type T: Display](v: T)`, several with `+`: `[type K: Hash + Display]`.
  A call or a struct instantiation with a type that lacks a function is a compile error naming the missing one.
* Bounds on the type variables of a **receiver**: `for d: Duo[type A: Cloneable, type B: Cloneable] => { func reverse() ... }`.
  The methods of the block exist only for types whose parts have the traits; for others the call is an error that names the
  missing function. Also in parameters: `func swap(p: Pair[type A: Cloneable, type B])`. Only traits can be asked for here.
  On a pack (`Tuple[type... Ts: Cloneable]`) the bound is about each of its types.
  When several blocks have the method, the most specific one is used: a concrete type (`Vector[u8]`), then the block that
  asks for the most traits, then the plain `Vector[type T]`, then `type T` (every type). Two that ask for equally many is an error at the call.
  Built-in `clone()` of plain values (numbers, `bool`, `str`, slices, pointers, enums) counts as `func clone() -> Self`,
  and so does one that returns `Self, ?void(!!E)`.
* A generic function that nothing uses is checked too, for everything that is wrong whatever `T` is: unknown names, wrong types that have
  nothing to do with `T`, a missing `return`, a method that no type has. What depends on `T` (`a + b`, `x.name`) is checked when the
  function is used, or when a bound says what `T` can do. Functions that decide something at compile time (`const if`, `const match`,
  `const for`) are only checked for unknown names and methods until they are used.
* Inside a generic function: `T::default()` calls a static function of the type parameter; `f[Point]()` gives type
  arguments explicitly; `if T: Display { }` / `const if T: A + B` and `__IMPLEMENTS(T, A + B)` ask at compile time.
* A method that fulfils a `pub` trait is visible wherever that trait is used, even if the method itself is not `pub`.
* `core::traits` has `Display` (`as_str`), `Hash` (`hash() -> u64`, required for `HashMap` / `HashSet` keys) and
  `Default`. `print` / `println` use `Display`.
* A function with a body inside a trait is an error; put code in a `for x: Type => { }` block.
* **Methods of every type** **(addition)**: `for x: type T => { ... }` gives a method to all types (`for static type T` a static
  function). A type's own method of the same name goes first. A reference looks through to its value: `r.clone()` of a
  `&Vector[i32]` is Vector's `clone()`. std has these in `std/core/auto/Auto.gw`, so every program has them:
  * `x.clone() -> T`: values without a `drop()` are copied; a struct is built again field by field, and a field that owns
    memory is cloned with its own `clone()`. A struct that has a `drop()` of its own needs a `clone()` of its own (compile error).
  * `x.as_str() -> str`: the text that `println(x)` and `"$(x)"` write. `"$(x)"` never calls this one, only a type's own `as_str()`.
  * `x.hash() -> u64`: for numbers, `char`, `bool`, enums, `str`, floats (`-0.0` and `0.0` alike), pointers (the address), arrays and
    structs (every field's `hash()`, combined). The same values as `core::map`'s hashes, so a struct can be a `HashMap` key as it is.
  * `x.show(lin: i32 = __LINE, fil: str = __FILE) -> str`: `u:12:"main.gw" = User { ... }`.
  * `x.equals(other: &T) -> bool`: the same as `x == *other`.
  * `T::default() -> T`: a struct with the default values of its fields (`age: i32 = 18`), the rest zero; other types zero.

  So every type is `Display`, `Hash` (if hash() compiles for it), `Cloneable` and `Default`; a bound on these traits now only says that
  the method is there. The methods of every type in std see all fields of a struct, also private ones of another module (`clone()` has to
  copy them); a method of every type outside std sees what its module sees.
* **`dyn Trait`** **(addition, 0.5.0)**: a value of *any* type that has the trait, for collections and fields that hold
  different types: `shapes: Vector[dyn Shape]`, `shapes.push_back(Circle { r: 1.0 })`, `shapes.push_back(Rect { ... })`,
  `for s in shapes.as_slice() { total = total + s.area() }`. A value converts to `dyn Trait` wherever one is expected
  (a variable, an argument, a return value, `push_back`); the value moves into a heap box and calls go through a table
  of the type's methods (one per type and trait, made at compile time). A `dyn` has one owner, like a value with a
  `drop()`: it moves, and dropping it drops the boxed value and frees the box. `&dyn Shape` borrows one.
  `?dyn Shape` is "maybe one". Not possible (compile errors that say why): traits with static functions, a method
  that uses `Self` or is generic (use `[type T: Trait]` there), and a reference as the value (`&c`: pass `c` or a clone).

## Optionals and errors
* `?T` holds a `T` or `none`. `none` exists only where an optional is expected. `opt == none`, `if opt { }`,
  `opt else fallback`, `match opt { none then .. x then .. }`, `.unwrap() .unwrap_or(v) .is_none() .not_none() .unpack()`.
  Inside `if opt { }` (or `opt != none`, `opt.not_none()`) the variable is narrowed to `T` **(addition)**. Also
  **(0.5.0)**: on the right of `opt != none && opt.len > 3`, in `if a != none && b != none { }` (both), and after a
  guard that leaves: `if opt == none { return }` (or `if x > 9 || opt == none { continue }`) narrows `opt` for the rest
  of the block. Comparing a narrowed variable with `none` again is an error, as it is never none there.
  A global optional can start empty: `mut cache: ?Config = none`.
* `!!E` is the **error path only**. A fallible function lists it after the success type: `-> T, !!E` (or `-> !!E` for
  "nothing or an error"). `return !!Error(value)` fails, `return x` succeeds.
* A caller must handle the error: `f() else { ... }` (the error is `err`, or `else name { }`), `match f() { !!e then .. v then .. }`,
  or pass it on with `else { return !!Error(err) }`. Ignoring it, or using the result as a plain `T`, is a compile error.
* `-> T, ?void(!!E)` marks an error the caller may leave unhandled: if it happens, the program panics with the error.
* **Error constructors** **(addition)**: `Error` is not built into the compiler, it is std code (`std/core/errors/Errors.gw`):
  ```
  pub struct !!func Error[type T = default](val: T) -> !!T { return !!T { .__data: val } }
  ```
  `struct !!func` makes a function that is called with `!!` in front and gives an error. `!!T { .__data: x }` is the error of
  type `!!T` that holds `x`. Your own work the same way, for your own error types:
  ```
  struct FileError { code: Code, path: str }
  pub struct !!func NotFound(path: str) -> !!FileError { return !!FileError { .__data: FileError { code: Code::missing, path: path } } }

  func open(path: str) -> File, !!FileError { ... return !!NotFound(path) }
  ```
  The `T` of `!!Error(5)` is what the function returns (`!!u8`), or given: `!!Error[u8](5)`. Calling one without `!!`
  (`Error(5)`) is an error, as is one that does not return `!!T`.
* `else` also works on raw pointers (null is the failure).

## Variants (tagged unions)
    variant Shape { Circle (i32)  Rect (i32, i32)  Empty }
`Shape::Rect(2, 3)`, `match s { Shape::Rect(w, h) then w * h ... }`, generic variants `Result[T, E]`.

## match
Literals, ranges (`1..10`, `1..=9`), enum members (`.red`), variant cases with bindings, `none`, `!!err`, or-patterns
(`1, 2 then`), guards (`x if x > 3 then`), `default`. **Every match must be exhaustive**: enums list all members, `bool`
both values, variants/optionals/errors all cases; other types need `default`. `const match` picks its arm at compile time.
`match r` with a reference looks at the value behind it **(0.5.0)**. A name in a pattern borrows its part of the value;
using it by value moves it out: the matched variable then counts as moved (its other parts still get dropped). That is an
error when the value belongs to somebody else (a reference, a field, an element, a receiver).

## Safety
* Integer `+ - *`, unary `-`, `/ %` (zero divisor, `MIN / -1`) and shifts panic on overflow at run time (with the line).
  Overflowing constant expressions are compile errors. `+% -% *%` wrap **(addition)**; `unsafe { }` or `--unchecked`
  remove the checks.
* Array, slice and string indexing is bounds-checked.
* Raw pointers: dereference, indexing, pointer arithmetic, integer-to-pointer casts and method calls through them need
  `unsafe { }` (or an `unsafe` function).
* Variables are immutable unless declared `mut`; methods that change their receiver need a `mut` value. References: below.
* Visibility has three levels, for functions, structs, enums, variants, type aliases, constants, globals and fields:

  | written | visible |
  |---|---|
  | `pub X` | wherever the module is imported |
  | `X` (`exposed`, the default) | inside its module (all files that say `module m`) |
  | `#X` (the "fuzzy operator") | only inside the file that declares it |

  Struct fields are `exposed` by default as well; a `pub:` label (or `pub` before a field) makes them public, and
  `exposed:` switches back (a label covers every field after it). `exposed` may be written before any declaration.
  What is checked, from another module: structs, fields (read, write, struct literals), enums and their members,
  variants and their constructors, type aliases, constants, globals, functions, static functions, methods, generic
  functions, traits (also in bounds), and `for x: other::Type` blocks (only for a type you can see). Every file may
  have its own `#name`: two files of one module can each declare `func #note()`. Default
  arguments and field defaults are checked where they are declared, so `func new(cap: usize = #INITIAL)` works from
  every caller. The runtime module `grt` is always visible.

## References
A `&T` looks at one value, always the same one. There is no `&mut T`; what changes a value through a reference says so with
`*mut`, in front of the whole place:

    func poke(p: &Point) {
        *mut p.x = 20                  // a field;  p.x = 20 is an error
        *mut p.items[0] += 1           // an element
        *mut p = Point { x: 1, .. }    // the whole value
    }

* `r = &other` is an error: a reference is not pointed at something else. What has to be, is a `?&T`.
* Methods say in the receiver what they may do:

  | written | may change the value | works on |
  |---|---|---|
  | `for v: T => { }` | no | everything |
  | `for mut v: T => { }` | yes | a `mut` variable (and its parts) |
  | `for *mut v: T => { }` | yes | a `mut` variable, and through a `&T` |

  `v.push_back(1)` with `v: &Vector[i32]` needs no mark: `Vector` declares it with `for *mut`.
* What is not `mut` cannot be changed through a reference either. `n := 1; poke(&n)` is an error when `poke` changes what its
  parameter looks at (also when it passes it on), and fine when it only reads it. A function pointer could do anything, so
  it only takes references to `mut` values. Not followed: references stored in structs, optionals and other containers.
* The elements of a slice (`[]T`) can always be changed; raw pointers need `unsafe`.

## Ownership (SRC - static reference counting)
A value whose type has a `drop` (`for x: T => { func drop() }` or `for static T => { func drop(v: T) }`) is owned by
the variable holding it. Using that variable by value - assigning it, passing it as an argument, returning it, putting
it into a struct - moves ownership. Its `drop` runs automatically when the owner's scope ends (end of block, `return`,
`break`, `continue`), or when the variable is assigned a new value. Structs, variants, optionals and arrays that contain
such values drop their parts automatically. Compile-time errors: use of a moved value, use of a value moved on some
paths, moving inside a loop, moving a value out of a field or element (use `.clone()`). A path that leaves the function
(`return`) after moving a value does not count: `if found { return take(v) }` keeps `v` usable after the `if`, also
inside a loop. Receivers are borrowed, never
moved.

**0.5.0** **(addition)** - the rules above now hold in every corner:
* Assigning to a field or an element drops the value that was there: `b.items = words(5)`, `list.as_slice()[i] = x`,
  `*mut r = v`, a global. (In `unsafe` code an element of a raw pointer may be uninitialised memory, so it is not dropped.)
* A type with its own `drop()` still drops its parts afterwards: `struct Res { name: str }` with a `drop()` releases
  `name`. A `drop()` in an `unsafe` block manages its parts itself (as `String` does for its `Vector`).
* `Vector[T]` drops elements that only need their parts dropped (`Vector[Vector[str]]`, a Vector of structs holding
  Vectors); `HashMap.insert` called as a statement drops the old value it gives back.
* Conditional values move: `return if c then a else b`, `match k { 0 then a ... }`, `x := opt else fallback` move the
  variable they pick (only on that path), and `{ v := make(); ...; v }` hands its own `v` out of the block.
* `match` arms are separate paths: an arm that moves a variable and then leaves (`0 then { return take(v) }`) does not
  count for the code after the match, and every arm starts with the variable still there.
* An `else` handler that leaves (`return`, `break`) moves nothing for the code after it:
  `found := find(&v, w) else { return v }` keeps `v` usable afterwards.
* Temporaries live as long as the statement that made them, also when it has a body: `for w in words(3).as_slice() { }`
  keeps the Vector until the loop ends; a condition's temporaries end with the condition (also in `else if`), and
  `break` / `continue` drop the temporaries of the loop body on their path.
* `for x in v` goes through a `Vector` (any type with `as_slice()`), also a temporary one or behind a reference:
  `for part in line.split(',') { }`.
* A variable declared without a value (`mut v: Vector[i32]`) owns the empty value and is dropped like any other.
* The same holds for `if opt { }` (moving the narrowed value moves the optional). A loop variable borrows its element,
  so it cannot be moved; what an iterator's `next()` returns belongs to the round. An array literal owns its elements.
* **Views do not outlive what they look into**: returning (or storing in something that lives longer) `&x`,
  `x.as_slice()`, `x.as_str()` of a `String`, or a local array as a slice is an error when `x` is a local, also through a
  variable, a struct literal or a branch. Return the value, a `.clone()`, or `"$(x)"`, which is always a text of its own.
  Not found: a view of a local that is returned through another function or inside a collection.
* **Views get old** **(addition)**: a reference, a slice, a text from `String.as_str()` or an iterator looks into memory that another
  variable owns. Once that variable is moved, assigned, or changed by something that may move its memory (`push_back`,
  `insert`, `s.push(...)`), using the view is an error. Taking it again, or not using it any more, is fine:

      s := v.as_slice()
      v.push_back(4)
      println(s[0])            // error: 's' looks into 'v', and 'v.push_back(...)' in line 2 may have moved what it looks at

  This also holds for a change in a loop that goes through the value (`for x in v { v.push_back(x) }`, unless the loop is left
  after it), through functions and methods that do it for you, and for views in structs and collections. The compiler knows which
  part changes: after `p.step()`, which only does `p.pos += 1`, a view into `p.tokens` is still good.
  Not found: a change through a function pointer, or through a second reference to the same value
  (`func f(a: &Vector[i32], b: &Vector[i32])` called as `f(&v, &v)`). In `unsafe` code nothing is reported, and a method that
  hands out its result from an `unsafe` block promises that it stays where it is.
* `.to_own()` **(addition)** makes a copy that depends on nothing: of a slice an `OwnSlice[T]` (elements on the heap, used like a
  slice: `s[0]`, `s.len`, `for x in s`, as an argument for `[]T`; it frees them itself), of a `&T` a `T`, of a `str` a `str` with its own
  text. Elements with a `drop()` need a `clone()`. `for x in v.as_slice().to_own() { v.push_back(x) }` is fine.
* `"$(x)"` has the text type that is expected, like a literal: UTF-8 for `str[u8]`, else `str`. Literals also adapt inside
  `?T` and `T, !!E`: `return 0` from `-> usize, !!E`. A `-> !!E` function may end in a call that gives a value
  (`list.push_back(x)`); it is a statement there, not the result.
* The heap panics on a block freed twice ("a heap block was freed twice ...") instead of corrupting memory.

**Strings** **(addition)**: `str` is a view (`data`) plus `__owner`, the counted block that holds the text. Literals and
text borrowed from elsewhere have no owner and are never freed. `a + b` joins strings **(0.5.0)** (a chain is joined
once; `"n: " + 5` is an error: write `"n: $(5)"`; constants fold: `const P := "a" + "b"`); `a < b`, `<=`, `>`, `>=`
compare strings by code units. Strings built at run time (interpolation, `+`,
`to_upper`, `substr` of such a string, `readln`, ...) are reference counted: copying a `str` adds an owner, the end of
the owner's scope or a new assignment removes one, and the last one frees the text. A view (`substr`, `trim`, `split`)
shares its parent's block, so it stays valid after the parent is gone. The compiler skips the count for temporaries
it can hand over directly, and `__FORMAT` functions and the runtime borrow their arguments. `s.ref_count()` tells how
many owners share the text (0: not counted); `grt::live_allocations()` counts heap blocks, for leak tests.
`Vector` and `HashMap` drop their elements. `__DROP_IN_PLACE(place)` (in `unsafe`) runs the drop of what a place holds,
for containers that own raw buffers. A double release panics with a message instead of corrupting memory.

## Compile time
`const if cond { } const else { }` at item and statement level, `const for` field generators in structs and struct
literals, `sizeof(T)`, `typeof(expr)` (the value type of an expression; references are looked through), intrinsics
`__MYOS __ARCH __TARGET __PTR_SIZE __OS_DEFAULT`.

* `const for i := 0; i < N { ... }` and `const for i := 0; type T in Ts { ... }` in function bodies **(addition)**: the
  body is repeated at compile time, once per value of `i` (which counts up by itself) or per type of the pack `Ts`;
  every round has its own scope. `values[i]` reads one value of a variadic parameter.
* `const for f in x { ... }` **(addition)**: a round for every field of the struct `x` (a reference is looked through), at compile
  time. In the body `f` *is* the field: `f`, `f.len()`, `*mut f = 0`, `&f` work as with `x.name`. Also `f.__name` (the field's name as
  text), `f.__index` and `f.__count` (its position, and how many fields there are). `const for f, type F in x` names the field's type
  too. Fields that the code cannot see (private fields of another module) are left out. In a struct literal it makes the fields:

  ```
  for x: type T => {
      pub func describe() -> str {
          mut s: str = "$(T) {"
          const for f in x { s = "$(s) $(f.__name): $(f)" }
          return "$(s) }"
      }
      pub func copy() -> T { return T { const for f, type F in x { F { .__name: f.__name, .__data: (const if __COPYABLE(F) then f else f.clone()) } } } }
  }
  ```
* Ordinary functions run at compile time **(addition)**: wherever a value must be known at compile time (a `const`, a global's value,
  `const if`, `const match`, an array length, a const parameter), a call is run by the compiler. `const A := sq(7)`, `[size()]u8`,
  `const if fib(10) == 55`. A function that returns an array makes an array constant like a written one:

  ```
  func crc_table() -> [256]u32 {
      mut t: [256]u32
      for n in 0..256 { mut c := n as u32; for k in 0..8 { c = if (c & 1) != 0 then 0xEDB88320 ^ (c >> 1) else c >> 1 }; t[n] = c }
      return t
  }
  const CRC := crc_table()           // 256 numbers in the program, none computed when it runs
  ```

  What runs: integers, floats, `bool`, `str`, enums, arrays, structs (of these), local variables, `if`, `match`, all loops, `break`,
  `continue`, interpolation, `as`, `.len`, constants, and calls of other such functions (also recursive; the same call with the same
  values runs once), methods (`v.len2()`, `for *mut v` ones too), static functions (`Vec2::unit()`, `Vec2.unit()`), `&x` (to read), and
  functions with errors: `!!Error(...)`, `f() else { ... }`, `else e { return -1 }`, `const X := parse("12") else { 0 }`. An error that
  nothing handles is a compile error with its text. The rules are those of the running program: an overflow, a division by zero, an index
  out of bounds or a `panic(...)` is an error of the compilation, with the line where it happened. A constant can also be
  `if`, `match` or an index into an array constant (`const U := CRC[2]`). Generic functions run too (`biggest(4, 9)`, `zero[u8]()`,
  `const if __KIND(T)` inside), and the methods of generic types (`Box[type T]`), and error constructors (`!!Error`, your own). What needs
  the running program cannot run: pointers, memory (`Vector`, `String`), files, printing, const and variadic type parameters (for now).
  The error then says which line stopped it. Limits: 20 million steps, 1000 calls deep (about 700 when every level is an `if` plus a call: the compiler's stack is the limit), 16 million array elements.
* Questions about a type **(addition)**, for `const if` and as values:
  `__KIND(T)` - `"int" "float" "bool" "char" "str" "ptr" "ref" "func" "struct" "union" "enum" "variant" "result"
  "optional" "array" "slice" "void" "never"`; `__SIGNED(T)`; `__BITS(T)` (integer / float width, 32 for `char`, 1 for
  `bool`, 8 or 16 for a string's code unit, the pointer width for pointers); `__HAS(T, "method")`.
* `$(T)` **(addition)**: the name of a type as text, inside a string (`"no $(T)"`) or on its own (`$(T)` is `"$(T)"`):
  `$(i32)` is `"i32"`, `$(Vector[T])` with `T` = `str` is `"Vector[str]"`, `$([]u8)`, `$(?T)`, `$(typeof(x))`. A type alias gives
  the type it stands for. It is known at compile time: `const if $(T) == "i32" { }`. With a value, `$(x)` is the same as `"$(x)"`;
  a value and a type of the same name: the value.
* `__COPYABLE(T)` **(addition)**: whether a value of `T` can be copied without a `clone()` (nothing in it has its own `drop()`).
* `__SENDABLE(T)` **(addition)**: whether a value of `T` may go to another thread (see Threads).
* `__HAS_DROP(T)` **(addition)**: whether a value of `T` has one owner that drops it, because `T` has a `drop()` or something
  inside of it does (a `Vector`, a struct with a `Vector`). A trait with `func drop()` only sees the type's own method. It is
  `false` for `str` and structs of strings: these are counted, and every copy is fine.
* `__COMPILE_STOP(msg)` **(addition)** ends the compilation with `msg` as the error. It counts when the compiler gets there: in
  the branch of a `const if` or `const match` that is taken, in a generic function that is used, or at the top level of a file.
  (In a plain `if` it always counts, as that is decided when the program runs.) `msg` has to be known at compile time. In generic code
  and in std the error is shown where the function was asked for, not inside it:

  ```
  func half[type T](x: T) -> T {
      const if __KIND(T) != "int" { __COMPILE_STOP("half() is for integers, $(T) is none") }
      return x / 2
  }
  const if __MYOS != "Windows" { __COMPILE_STOP("this file is only for Windows, not $(__MYOS)") }
  ```
* `x.__name` **(addition)**: the name of a variable as a compile-time string (`count.__name` is `"count"`,
  `a.b.__name` is `"a.b"`), usable in `const if` and as a value. For a parameter or receiver it is the name of the
  *caller's* variable: in `for t: Tuple[...] => { func as_str() ... t.__name ... }`, `tuple.as_str()` sees
  `"tuple"`. Such a function is made once per name it is called with; an argument that is not a variable gives `""`.
* `__LINE`, `__FILE` **(addition)**: where they are written; as a default argument (`line: i32 = __LINE`) the caller's.
* `-> never` **(addition)**: the function does not return (`panic`, `exit`). A call to it ends the code path, so
  `if x { return 1 } panic("...")` needs no `return` after it. A `never` function that runs off its end traps.
* `__FORMAT func` **(addition)**: the function borrows its arguments (nothing is moved into it, and it does not drop
  them), and an interpolated string passed to its variadic parameter arrives in pieces: `print("a $(x) b")` receives
  `"a "`, `x`, `" b"`. That is how `print` and `println` avoid building a string.

## Low level
* `p.volatile_read()` / `p.volatile_write(v)` on a typed `ptr[T]` (in `unsafe`): loads and stores that the optimiser
  never merges, reorders or removes, for memory-mapped hardware registers **(addition)**.
* `unsafe` means Gawin cannot guarantee what the code does; it unlocks raw pointers. An `unsafe func` (also `pub` or
  exposed) may be called from safe code.
* `__UNSAFE` **(addition)** marks a function or struct that only unsafe code may use: inside `unsafe { }`, an `unsafe func`
  or another `__UNSAFE func`. Everything else is an error.

  ```
  __UNSAFE func poke(p: ptr[u8], v: u8) { *p = v }      // the body is unsafe code too
  __UNSAFE pub struct RawFile { handle: usize }
  unsafe { poke(p, 1) }                                 // poke(p, 1) alone does not compile
  ```

  It works on functions, methods, static functions, `extern` imports, structs and unions, together with `pub`, `const`, `__ABI`
  and so on, in any order. Using a function means calling it or taking its address. Using a struct means naming the type (also
  `ptr[RawFile]`, `Vector[RawFile]`, `sizeof(RawFile)`), or having a value of it: `unsafe` cannot hand one out to safe code.
  A struct that has one as a *field* is not unsafe itself, so a safe type can be built around it; only touching that field
  needs `unsafe`. The methods of an `__UNSAFE` struct may use the struct without `unsafe`, because only unsafe code can call them.
  An `__UNSAFE` method does not fulfil a trait (a trait is for everyone), so `println` does not call an `__UNSAFE as_str()`.
  `drop()` cannot be `__UNSAFE`, since it runs by itself.
`extern "kernel32" stdcall func Name(...) -> T` imports **(addition)**; calling conventions `stdcall cdecl fastcall aapcs comcall`;
on macOS `extern "System" func getpid() -> i32` is a function of libSystem, `extern "AppKit" func ...` one of a framework, `extern "z"` one of
`/usr/lib/libz.dylib`, and a name with a `/` is the path of a library. C functions with `...` (printf, open) cannot be declared like
others on Apple Silicon, where the arguments that C does not name go on the stack: see `libsystem::open_file` in `std/grt/macos/LibSystem.gw`;
`__ABI` keeps a C-visible name; `__ABI __LLVM` functions have raw LLVM bodies (`$0` = first argument, `const if` allowed);
top-level `mut name: T` globals; `struct["C"]` / nested C unions (`variant["C"] Name { ... }`) for C layouts.
* C layout **(addition)**: structs are laid out as the target's C compiler lays them out (field order, alignment and
  padding, checked against clang on every target). `union U { a: i32, b: f64 }` (and nested `variant["C"]` members) put
  every member at offset 0; a union literal sets one member. `__PACK[n] struct S { ... }` is C's `#pragma pack(n)`.
* C calling convention for structs by value **(addition)**: `extern` functions, `__ABI` functions and functions with a
  calling convention pass and return structs, unions and arrays exactly as the target's C compiler does (registers,
  `byval`, hidden result pointer; x86-64 SysV and Windows, x86 cdecl/stdcall, AArch64 including HFAs, ARM AAPCS-VFP).
  Ordinary Gawin functions keep their own (faster) convention; taking the address of one for a C callback goes through
  a small wrapper automatically. Checked against clang-compiled C++ on all 8 targets (`tools/test_abi.py`).
* `comcall` is the convention of COM methods: `stdcall` on Windows x86, the C convention elsewhere, with the hidden
  result pointer after `this` (as MSVC does for member functions). The generated Win32 bindings use it for every
  interface method, so `d2d.GetSize(target)` returns its `D2D1_SIZE_F` correctly.
* `gawinc build --link file.o` adds object files or libraries to the link (e.g. C code built with clang).
* `f[T]` without a call is the address of that instance of a generic function: `sort_by(v, #less[i32])` **(0.5.0)**.

## Debugging **(addition, 0.5.0)**
`gawinc build -g` (or `--debug`; it means `-O0` unless an `-O` level is given) writes debug information: DWARF 4 on
Linux and the bare-metal targets (gdb, lldb), CodeView with a `.pdb` next to the `.exe` on Windows (Visual Studio,
WinDbg). Every statement has its line and column, functions their real parameter and result types, locals and
parameters are visible with their Gawin types (`str[u8]`, `Vector<i32>` for generic structs, `dyn Shape`).
`std/debug/gawin_gdb.py` (`source` it in gdb) shows strings, slices and Vectors as text and lists; on Windows
`std/debug/gawin.natvis` is linked into the `.pdb`, so Visual Studio shows them the same way. `tools/test_debug.py`
checks all of it (a scripted gdb session, `llvm-dwarfdump --verify`, the PDB contents).

## Threads **(addition)**
`import thread` (`std/thread/Thread.gw`; not part of `core`):

    import thread

    struct Task { from: i64  to: i64 }
    func add(t: Task) -> i64 { mut s: i64 = 0; for i in t.from..t.to { s += i }; return s }

    func main() {
        a := thread::start(add, Task { from: 0, to: 500000 }) else { println(err); return }
        b := thread::start(add, Task { from: 500000, to: 1000000 }) else { println(err); return }
        println(a.join() + b.join())
    }

* **`thread::start(work, data)`** runs `work(data)` in a new thread. `join()` waits for its end and gives the result. A handle that
  goes out of its block waits as well: a thread never outlives what holds its handle.
* **The argument is moved into the thread.** Using a `Vector` (or anything with a `drop()`) afterwards is the usual "use of moved
  value". What looks into the memory of the starting thread is refused: `&T`, `[]T`, `ptr[T]`, `dyn T`, and structs with them.
  A `str` gets its own text if it only looks at text of somebody else.
* **`thread::Mutex[T]`**: a value that one thread at a time uses. `{ mut g := m.lock(); *mut g.value() += 1 }` unlocks at the end of
  the block; `get()` and `set(x)` copy; `try_lock()` does not wait. `share()` gives another handle to the same value, for another
  thread. A global `mut m: thread::Mutex[i32]` works without `new` and starts at zero.
* **`thread::Channel[T]`**: `send(x)`, `receive() -> ?T`, `for x in channel { }`, `close()`, `share()`. `new(limit)` makes `send` wait when
  `limit` values are not received yet. Receivers get `none` when it is closed and empty, or when nobody else has a handle to it.
* `thread::cores()`, `thread::id()` (0: the main thread), `os::sleep_ms`.
* **Globals.** A function that a thread can reach (its work, and everything that calls) may not use a global `mut` variable:
  the compiler names the variable and the thread. Allowed are constants, `atomic` globals, a `Mutex` or `Channel`, and unsafe code.
  (It follows calls by name, not calls through function pointers and `dyn`.)
* The line that one `print` / `println` writes stays together. `rng::int(...)` has its own numbers in every thread. A panic in
  any thread ends the program.
* Programs that never start a thread pay nothing for this.
* **In the browser** threads take turns on the one processor of the page: `sleep_ms`, `lock`, `receive`, `join` and `readln` let the page and
  the other threads go on; there is no `async` to write. Browsers that cannot stop WebAssembly like that (before Chrome and
  Edge 137, Firefox 153, Safari 27) run a thread to its end when it is started. Bare metal has no threads: `start` gives an error.

### `atomic`
    atomic mut hits: u64                       // a global
    struct Page { atomic views: u32  name: str }    // a field

* Every read, write and `+= -= *= /= %= &= |= ^= <<= >>=` is one step for all other threads (sequentially consistent). Overflow
  still panics. `x = hits + 1` are two steps: a read, then a write to `x`.
* `n.fetch_add(1)` gives the value from before, `n.swap(x)` the old one, `n.compare_swap(old, new)` says whether it was `old`.
* For integers up to 64 bits, floats, `bool`, enums and pointers. There is no reference to an atomic variable.

## Browser (WebAssembly) **(addition)**
`gawinc --target browser-wasm32 -o life.html life.gw` makes one page with everything in it: open it with a double click.
Without `-o x.html` it makes `life.wasm` and `life.js` (the loader) for a page of your own, which has to come from a server:

    <pre></pre>
    <script type="module">
        import gawin from "./life.js"
        await gawin("life.wasm", { output: document.querySelector("pre") })
    </script>

`__MYOS` is `"Browser"`, `__ARCH` is `"wasm32"`, `str` is UTF-16 like JavaScript's strings, `usize` has 32 bits.

* `println` writes to the page (or the console), `readln` puts a field for the line there (older browsers: `prompt()`). A panic or a crash is shown there as well.
* The page stands still while the program computes, and goes on whenever it waits (see Threads). For something that moves, `import browser`: `browser::on_frame(f)` calls
  `f(ms)` before every picture, also after `main` has ended (keep what it needs in globals); `browser::draw(pixels, width,
  height)`, `browser::rgb`, `mouse_x mouse_y mouse_down`, `key_down("ArrowLeft")`, `title`. See `examples/browser/life.gw`.
* `os`: time, `sleep_ms`, `random_bytes` (so `rng` works) and an environment of its own. Files live in the memory of the page and are gone with it
  (0.6.0; what is written to `/downloads/` becomes a download). There are no processes: those functions return an error.
* **JavaScript from Gawin**: `extern "game" func add(a: i32, b: f64) -> f64` is `imports: { game: { add(a, b) {} } }` in the
  options of `gawin()`. Numbers and pointers go across; text as pointer and length (`program.text(p, n)` reads it).
* **Gawin from JavaScript**: every `__ABI func` of the program is in `program.exports`. `i64` is a `BigInt` there.
* C code compiled with `clang --target=wasm32-unknown-unknown` can be linked with `--link`.

## Bare metal (kernels) **(addition)**
`--target none-x64` and `--target none-arm64` build for a machine with no operating system: an ELF kernel image.
`__MYOS` is `"None"`. The runtime layer `std/grt/none/Sys.gw` replaces the OS:

* `println` / `preadln` use the serial port (COM1 on x86-64, the PL011 UART of QEMU `virt` on arm64).
* `main` returning, `exit()` and panics stop the machine (x86-64: QEMU's `isa-debug-exit` port reports `2 * code + 1`).
* The heap starts as 4 MiB in `.bss`; `grt_set_heap(base, size)` hands the allocator memory of your choice.
* x86-64 images carry a Multiboot header and start in 32-bit mode: the start-up code maps the first 4 GiB, enters
  long mode, enables SSE and calls `main`, so `qemu-system-x86_64 -kernel k.elf` and GRUB boot them directly.
* `import metal` (`std/oses/none/Metal.gw`): port I/O, `cli sti hlt pause rdtsc rdmsr wrmsr`, control registers,
  `lgdt lidt invlpg`, Multiboot magic / info, MMIO helpers; on arm64 `wfi wfe isb dsb`, interrupt masking, the generic
  timer, `VBAR_EL1`, the current exception level.
* `--linker-script`, `--entry` and `--code-model kernel` (higher-half kernels) override the defaults.

## Standard library
* `core::io` **(addition)** - available everywhere without an import (a module's own function of the same name wins):
  `print(values...)`, `println(values...)`, `eprint`, `eprintln` (standard error), `panic(message)` (exit code 101,
  with the caller's line), `assert(condition, message)`, `exit(code)`, `readln(prompt = "")`, `preadln(prompt)`, and
  `write(fd, value)`, `write_utf8`, `write_utf16`, `write_hex`. Values print as: strings as they are, `char` as UTF-8,
  `bool` as true / false, integers in decimal, floats with up to six decimals, pointers in hex, references as what they
  refer to, types with an `as_str()` method (`String`) as that string, anything else with the built-in formatting.
  Written in Gawin on top of `grt`; standard output is buffered and flushed before standard error, input, `os::sleep_ms`, `accept` of a server and exit.
* `grt` - runtime: allocator, memory functions, buffered output (`write_fd`), stdin, UTF-8/UTF-16, number formatting,
  64-bit and f128 helpers.
* `core::map` **(addition)** - `HashMap[K, V]`, `HashSet[T]` (open addressing; keys need `hash()` and `==`, which every
  integer type, bool, char, `str` and `String` have; combine fields with `core::map::hash_combine`). `get` returns `?&V`.
* `core::unicode` - all of Unicode 17.0.0, generated from the Unicode Character Database (`tools/gen_unicode.py`):
  `category is_alpha is_digit is_numeric is_letter is_mark is_punct is_symbol is_whitespace is_control is_upper
  is_lower is_pictographic to_upper to_lower to_title case_fold`, and grapheme clusters per UAX #29.
* `win32::*` **(addition)** - the whole Win32 API and COM, generated from Microsoft's win32metadata (`tools/gen_win32.py`):
  one module per namespace (`win32::ui::windows_and_messaging`, `win32::system::com`, ...; the list is in
  `std/oses/windows/win32/MODULES.txt`), original names, COM methods on `ptr[IFoo]`, `IFoo::iid()`, `win32::GUID`,
  `win32::SUCCEEDED`. Windows targets only.
* `core` - `Vector[T]`, `String[CodeUnit]`, `str` methods (`len units chars graphemes substr find contains starts_with
  ends_with trim split (-> `Vector[str]`) to_lower to_upper to_int to_string`), `core::chars` / `core::unicode` (classification, case mapping,
  UTF decoding, grapheme clusters), optionals, references, errors.
* `os` **(addition)** - portable files, time, environment: `read_file read_text write_file write_text append_text
  file_exists remove_file make_dir open(File) monotonic_ns unix_time_ns sleep_ms getenv cwd os_name arch_name
  input_ready(ms)` (is there something to read on standard input within `ms` milliseconds?).
  Since 0.5.0 also folders, paths and processes (what gwpm needs): `sep path_join dir_name base_name is_dir is_file
  file_info(FileInfo) list_dir(Vector[DirEntry]) make_dirs remove_dir remove_all rename copy_file exe_path exit set_env
  is_terminal`, `run(argv, Output::inherit | capture | capture_all | discard, dir = "") -> Ran { code, out }` (the
  program is looked up in PATH; on Windows arguments are quoted as the C runtime expects) and `lock_file` /
  `try_lock_file` (a lock shared by every process, released by `unlock()`).
  `random_bytes(buf)` fills a `[]u8` from the operating system's secure random source (getrandom on Linux,
  BCryptGenRandom on Windows).
* `os::start(argv, dir = "", columns = 0, rows = 0, errors = true)` **(addition, 0.6.2)** - a program beside this one (`os::run` waits for its
  end): a `Process` with `read(buf)` (0: it is over), `write`, `write_text`, `close_input`, `wait()` (its exit code), `is_running`, `stop`, and
  `output()` to read in another thread. With `columns` and `rows` it gets a terminal. It is stopped when its variable ends, unless `detach()` let it go.
* `rng` **(addition, 0.5.0)** - random numbers (`import rng`). Pseudo-random, for games and simulations (xoshiro256**,
  seeded from the OS unless `rng::seed(n)` is called): `int(lo, hi)` (both included), `below(n)`, `float()` in [0, 1),
  `coin()`, `chance(p)`, `next()`, `shuffle(items)`, all unbiased. `rng::Rng::new(seed)` / `Rng::from_os()` make a
  generator of your own with the same methods. Secure, straight from the OS, for keys and tokens: `secure_bytes(buf)`,
  `secure_next()`, `secure_below(n)`, `secure_int(lo, hi)` (all `!!str`).
* `core::sort` **(addition, 0.5.0)** - `sort(items)` (a stable merge sort on `<`), `sort_by(items, less)` with a
  `func(T, T) -> bool`, `is_sorted(items)`. `sort_by` passes elements by value, so it is
  only for types without a `drop`; `sort_with(items, less)` with a `func(&T, &T) -> bool` sorts everything, also move-only types.
* `str` additions (0.5.0): `find_from(needle, start)`, `rfind(needle)`, `replace(from, to)`.
* `gui`, `window`, `canvas` **(addition)** - applications with windows (`import gui`): buttons, text boxes, a code-capable text area, lists,
  menus, tabs, dialogs, light and dark; `window`: a window with keyboard, mouse, clipboard and file dialogs to draw into; `canvas`: drawing
  into a picture in memory, TrueType text, PNG and BMP. See [GUI.md](./GUI.md). `gawinc build --windowed` leaves out the console on Windows.
* `json` **(addition, 0.6.0)** - `json::encode(&x, indent = 4)` and `json::decode[T](text)` for every struct, with structs, Vector, HashMap,
  optionals and enums in it; errors say where: `line 2, column 8: age: expected a whole number, found a text`. Without a struct: `json::parse(text)`
  gives a `Value` with `get at path("users.0.name") items keys text int number truth`, and `json::object()`, `array()`, `set`, `add` build one.
* `http` **(addition, 0.6.0)** - `http::get(url)`, `http::post(url, ...)`, `http::request("PUT", url)` with `header text json send`; the `Response`
  has `status headers body`, `ok() text() header(name)`. Everywhere: WinHTTP on Windows, `fetch` in the browser, `net` and `tls` elsewhere.
  `http::serve(port, f)` is a small server.
* `net` **(addition, 0.6.0)** - TCP: `connect listen accept read write write_text read_all resolve` (not in the browser).
* `tls` **(addition, 0.6.0)** - encrypted connections, TLS 1.3 in Gawin, for Linux, Android and macOS; the certificate is always checked against
  those the system trusts. No specialist has audited it, and servers that only know TLS 1.2 are refused.
* `oses`, `oses::linux`, `oses::windows` - raw operating-system access (`import oses::windows`).
* `metal` **(addition)** - CPU access for the bare-metal targets (`import metal`).
* `math` (sqrt, root[n], pow2, min, max, abs, smax on `f128`), `duo`, `triple`, `tuple` (`import ...`).
