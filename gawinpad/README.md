# Gawin Pad

The editor of Gawin, written in Gawin with nothing but its standard library.

![Gawin Pad](../docs/gawinpad.png)

    gawinpad                     as it was left the last time
    gawinpad main.gw src         a file, and a folder at the left

Setup and `recompile` build it into `bin`; `recompile gawinpad` builds only the editor. Files and folders can also be dropped on the window.

## Projects

*File > New project* (Ctrl+Shift+N) asks for a name, a folder and what it should be (a program for the terminal, an application with a window, a library),
makes it with `gwpm new`, with a git repository if you like, and opens it.

The green arrow (Shift+F10 or F5) saves everything and runs the project in the *Run* tab, the hammer (Ctrl+F9) builds it, the red square (Ctrl+F2) stops it. The list
beside them chooses Debug or Release. A file with its own `func main()` that is not the `src/main.gw` of a project runs alone; so does the arrow beside `func main()`.
A click on `main.gw:7:12` in the output goes there. `gwpm` and `gawinc` beside `gawinpad` are used, else the ones in `PATH`.

*Terminal* (Alt+F12) is a real one, with PowerShell or your `$SHELL` in the folder of the project. Colours, programs that fill the screen, 5000 lines back.
While the keyboard is in it, its keys go to the program (Ctrl+Shift+C copies there).

## Keys

| | |
|---|---|
| Ctrl+N, O, S, Shift+S, W | new, open, save, save as, close |
| Ctrl+Shift+O, Ctrl+B | open a folder; show or hide it |
| Ctrl+P, Ctrl+G | go to a file (some letters of its name are enough), to a line |
| Ctrl+F, Ctrl+H, F3, Shift+F3 | find, replace, the next one, the one before |
| Ctrl+Z, Ctrl+Y | undo, redo |
| Tab, Shift+Tab | move the marked lines to the right, to the left |
| Ctrl+Shift+C | make comments of the marked lines, or lines of the comments |
| Alt+Up, Alt+Down, Ctrl+D | move the lines, double them |
| Ctrl+X, Ctrl+C with nothing marked | the whole line |
| Ctrl+Tab, Ctrl+Shift+Tab | the next tab, the one before |
| Ctrl+Space | complete (it also comes while typing); Enter or Tab takes it |
| F12 or Ctrl+click, Alt+Left, Alt+Right | go to the definition (on a definition: its usages), back, forward |
| right click | on a name: definition, usages, rename; on a line with a problem: quick fix |
| Shift+F12 | all usages |
| Shift+F6 | rename everywhere, in all files |
| Alt+Enter | quick fix for the problem in this line |
| F2, Shift+F2, Alt+6 | the next problem, the one before, all of them |
| Ctrl+F12 | go to a symbol of this file |
| Ctrl+Shift+F | find in all files |
| Ctrl+Alt+L | put the lines in order (as `gawinls` does it) |
| Shift+F10 or F5, Ctrl+F9, Ctrl+F2 | run, build, stop |
| Ctrl+Shift+N, Alt+F12 | a new project, the terminal |
| Ctrl++, Ctrl+-, Ctrl+0 | the size of the text |

On a Mac, Ctrl is the Command key. The right mouse button on the folder makes, renames and deletes files. **Deleting is for good**: it does not go to
the recycle bin. Only empty folders can be deleted.

## Your files are safe

* Line ends (CRLF or LF), a byte order mark, and tabs or spaces stay as the file has them. When a file mixes both line ends, it is saved with the one that it has more of.
* What is not UTF-8 text is not opened, because saving it would damage it.
* When another program changes an open file, it is read again. When you have changed it too, Gawin Pad asks whose text should stay.
* Nothing that was not saved is closed without a question. (After a crash it is lost: there are no backups yet.)

What is remembered (folder, tabs, sizes) is in `%APPDATA%\Gawin Pad\session.json`, `~/.config/gawinpad` (Linux) or `~/Library/Application Support/Gawin Pad`;
the variable `GAWINPAD_CONFIG` names another folder.

## Inside

`doc.gw` is a text with its undo and knows nothing of the screen, `editor.gw` draws it and gives it the keys, `colors.gw` finds the colours, `files.gw` is the
folder and what is remembered, `app.gw` the window, `ide.gw` what the language server knows, `project.gw` running and projects, `terminal.gw` the terminal.
`gawinls` is a part of the program: it starts itself again as `gawinpad --language-server`, so nothing you wrote is lost if the compiler in there gives up (it is
started again then). `tools/test_gawinpad.py` uses it like a person would and looks at the files that it writes.

## Next

A debugger, git in the editor, backups of what is not saved yet.
