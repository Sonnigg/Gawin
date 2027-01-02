# Applications with windows: `gui`, `window`, `canvas`

Three modules of std, each built on the next. All of it is Gawin: no toolkit, no web view, no C library.

| `import` | for |
|---|---|
| `gui` | applications: buttons, text, lists, menus, dialogs |
| `window` | games, plots: a window with a picture to draw into, keyboard, mouse, clipboard, the system's file dialogs |
| `canvas` | pictures in memory: shapes, text, PNG and BMP; needs no window |

The same program runs on all of these:

| | what is behind it | |
|---|---|---|
| Windows | user32, gdi32 | |
| Linux | the X11 protocol (Wayland through XWayland) | |
| macOS | AppKit | the Command key is `ctrl`; not tried on a real Mac yet, only with a stand-in for AppKit |
| Android | a surface of the app's activity | `--target android -o app.apk`; not tried on a real phone yet, only with a stand-in for the activity |
| the browser | a canvas that fills the page | `--target browser-wasm32 -o app.html`; needs Chrome or Edge 137, or another browser with JavaScript Promise Integration |

On Android and in the browser there is one window, which fills the screen or the page; the size in `open()` does not count there.

    gawinc run app.gw
    gawinc build --windowed app.gw          # Windows: without a console beside the window (println goes nowhere then)

    gawinc build --windowed --icon app.ico app.gw          # Windows: the icon of the .exe, and of its windows

With gwpm: `gwpm build --gawinc-arg --windowed`.

## gui

![gui on a dark desktop](./gui.png)

    import gui

    func main() {
        mut ui := gui::open("Hello", 320, 200) else { println(err); return }
        mut name: str = ""
        for ui.frame() {
            ui.text_box(&name, hint = "Your name")
            if ui.button("Greet") { gui::message("Hello", "Hello $(name)!") }
        }
    }

The loop runs once for every picture. A call draws its widget and tells what the user did with it; `&name` is your variable, and the widget changes it.
There are no callbacks and no second copy of your data that has to be kept in step. `frame()` waits until something happens, so an idle program
costs no processor time. It is `false` when the window was closed.

### Widgets

| | |
|---|---|
| `label(s)` `hint(s)` `heading(s)` `colored(s, color)` | text; long lines are broken |
| `button(s)` `main_button(s)` `danger_button(s)` | `true` when clicked |
| `checkbox(s, &on)` `radio(s, &which, 2)` `combo(items, &which)` `tabs(names, &which)` | `true` when changed |
| `slider(&x, 0.0, 1.0)` `int_slider(&n, 0, 10)` `progress(0.4)` | |
| `text_box(&s, hint = "...", secret = true)` | one line; `submitted()`: Enter was pressed |
| `text_area(&s, height, code = true, numbers = true, colors = f)` | many lines; `f(line)` gives `gui::Span`s with colours |
| `list(items, &which, height)` | also for 100000 lines; `double_clicked()` |
| `selectable(s, chosen)` | one line for lists of your own |
| `menu("File", ["New", "Open...\tCtrl+O", "-", "Quit"])` | the number of the chosen item, else -1 |
| `context_menu([...])` | the same for the right mouse button, on the widget before it |
| `image(&picture)` `area(height)` | a picture; room for a drawing of your own in `ui.window.canvas` |
| `tooltip(s)` | for the widget before it |
| `separator()` `space(8)` `disabled(true)` | |

After a widget: `hovered()` `clicked()` `right_clicked()` `dragging()` `last_rect()`. Everywhere: `shortcut("ctrl+s")` `mouse_x()` `time()` `dropped()`
(files) `redraw_in(ms)` (for clocks and animations) `close()`.

Text can be marked with the mouse and with Shift, double click takes a word, and Ctrl+A C X V Z Y work. Tab goes to the next widget, Space and Enter press it.

### Where things go

Below each other, as wide as the window, until you say something else:

* `row([120, 0, 80])`: the next three beside each other, 120 and 80 wide, `0` gets the rest (several `0` share it).
* `flow()` ... `new_line()`: beside each other, each as wide as it needs.
* `begin()` ... `end()`: a column of its own, also as one cell of a row. `begin_panel()` puts it on a card, `begin_scroll(height)` can be scrolled,
  `begin_dialog(title)` stands in the middle and keeps the rest of the window waiting; call it last.
* Heights: `0` goes down to the end of the window, `-30` leaves 30 free below.

Sizes are 1/96 inch, so everything grows with the scale of the screen (150 %, 200 %) and stays sharp. In `area()`, `last_rect()` and the mouse
positions are pixels; `ui.u(8)` turns units into pixels.

### Widgets of your own

`ui.widget(height)` makes room for one, `ui.widget_at(rect)` puts it anywhere, and both tell what the user does with it: `hover pressed held clicked
clicks right wheel focused typed keys`. Draw it into `ui.window.canvas`. With `begin_at(rect)` ... `end()` ordinary widgets stand where you want them;
`scroll_bar`, `draw_caret`, `focus_next`, `set_cursor` and `redraw` do the rest. Gawin Pad is made this way (`gawinpad/gw/src`).

### Looks

`ui.theme` starts as the desktop is, light or dark; `gui::light()`, `gui::dark()`, or change its colours. `ui.text_size` is 14.0. `ui.font`, `ui.bold` and
`ui.mono` can be other fonts: `ui.font = canvas::Font::load("My.ttf") else { ... }`.

### Before closing

With `ui.ask_before_close = true` the x of the window only makes `ui.closing()` true; `ui.close()` ends it. `examples/gui/notes.gw` asks this way whether to save.

## window

    mut w := window::open("Dots", 640, 480) else { println(err); return }
    for w.is_open() {
        e := w.wait() else { continue }                        // w.poll() does not wait, w.wait(16) at most 16 ms
        if e.kind == window::Kind::mouse_down { w.canvas.fill_circle(e.x, e.y, 8.0, canvas::BLUE); w.show() }
    }

`w.canvas` is drawn into, `w.show()` puts it on the screen. When the window changes its size there is an event `resized`, and the canvas is empty and
has the new size. Also: `set_title` `set_size` `set_cursor` `set_icon` `clipboard()` `set_clipboard(s)`, `window::open_file` `save_file` `pick_folder` `message`
`ask` (Linux: through zenity or kdialog, if one is installed), `window::dark()`.

All windows belong to the thread that opened them. Long work goes into a `thread`, with a `thread::Channel` for the result. `waker := ui.window.waker()` before, and
`waker.wake()` in the thread after sending, lets the window look for it at once (give the thread the `Waker`: it may be used anywhere).

### Fingers and the keyboard on the screen

Touch arrives as a mouse, so nothing has to be written twice: a tap is a click, wiping up or down turns the wheel, a finger that rests first (or goes
sideways) drags, and a long tap is the right button. `gui` shows the keyboard of the phone while a text has the focus; with `window` alone,
`w.set_typing(true, x, y, height)` does (and tells input methods where their choices belong). The back button of Android is the x of a window.

### Files on a phone and in a page

`open_file()` and `save_file()` work there too. What the user picks is a copy: on Android in the app's own folder, in the browser as
`/picked/name` in the memory of the page; read it with `os`. What is written to the path of `save_file()` goes to the place that the user chose, or
becomes a download. `pick_folder()` gives `none` there. Files dropped on the window are events on Windows, macOS and in the browser.

## canvas

`clear fill_rect stroke_rect fill_round stroke_round fill_circle stroke_circle line fill_path shadow image image_scaled text set_clip set_pixel pixel`;
colours are `0xAARRGGBB`, with `rgb rgba mix fade`. `canvas::load("a.png")`, `c.save_png("b.png")`.

## What is not there yet

* Text from right to left and joined scripts (Arabic, Devanagari); fonts with PostScript outlines (`.otf`); colour emoji (they are drawn in one colour).
* Chinese, Japanese and Korean input on Linux. On macOS and Android it works, but what is not finished yet is not shown in the text.
* On macOS the contents are drawn again when the edge of the window is let go, not while it is pulled.
* Screen readers do not see the widgets.
* The graphics card is not used. A window of any usual size is drawn in a few milliseconds, which is fine for applications, not for a 3D game.
