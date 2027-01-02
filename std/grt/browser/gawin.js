// Runs a Gawin program that was built with `gawinc --target browser-wasm32`.
//
//   import gawin from "./hello.js"
//   const program = await gawin("hello.wasm", { output: document.querySelector("pre") })
//
// source    a URL, a Response, or the bytes of the .wasm
// options   output    an element that shows what the program prints, or a function (text, isError); without it: the console
//           args      what `main(args)` gets after the program name
//           canvas    the canvas for browser::draw and for `window` and `gui`; without it one is made (a window then fills the page)
//           files     { "/name": bytes }: files that the program finds (os::read_file); what it writes is in program.files
//           read      () => a line of input (or a promise of one), or null at the end; without it: a field in `output`, or prompt()
//           imports   functions for `extern "name" func`: { name: { func(...) {} } }, or program => ({ name: ... }) when
//                     they need the program, for its memory or program.text(pointer, length)
// result    when `main` has ended, the program: { exitCode, exports, memory, files, text(pointer, length), stop() }; exports has every `__ABI func`
async function gawin(source, options = {}) {
    class Exit extends Error { constructor(code) { super("exit " + code); this.code = code } }
    const at = p => p >>> 0
    let ended = () => {}
    let memory, frames = false, stopped = false, input = new Uint8Array(0)
    const args = ["program", ...(options.args || [])]
    const units = (p, n) => String.fromCharCode.apply(null, new Uint16Array(memory.buffer, at(p), at(n)))

    // ---- waiting: the program stops there and the page goes on (JavaScript Promise Integration)
    const canWait = typeof WebAssembly.Suspending === "function" && typeof WebAssembly.promising === "function"
    const waits = f => canWait ? new WebAssembly.Suspending(f) : f
    const entry = f => canWait ? WebAssembly.promising(f) : f
    const never = new Promise(() => {})                     // the program was stopped: whoever waits, waits for ever
    const waiters = new Map()                                // address -> those who wait there
    const goOn = promise => promise.then(x => stopped ? never : x)

    // ---- text
    const readers = { 1: new TextDecoder(), 2: new TextDecoder() }
    const waiting = { 1: "", 2: "" }                         // the console shows whole lines
    function show(text, isError) {
        const out = options.output
        if (typeof out === "function") return out(text, isError)
        if (out) {
            const part = document.createElement("span")
            part.textContent = text
            if (isError) part.className = "error"
            out.append(part)
            return
        }
        const lines = (waiting[isError ? 2 : 1] + text).split("\n")
        waiting[isError ? 2 : 1] = lines.pop()
        for (const l of lines) (isError ? console.error : console.log)(l)
    }
    function lastLines() { for (const fd of [1, 2]) if (waiting[fd]) show("\n", fd === 2) }

    // ---- picture, mouse, keys
    let canvas = null, picture = null, mouseX = -1, mouseY = -1, mouseDown = false
    const keys = new Set()
    const listening = []
    function listen(target, name, f) { target.addEventListener(name, f); listening.push(() => target.removeEventListener(name, f)) }
    function useCanvas() {
        if (canvas) return
        canvas = options.canvas || document.createElement("canvas")
        if (!canvas.isConnected) options.output instanceof Element ? options.output.before(canvas) : document.body.append(canvas)
        picture = canvas.getContext("2d")
        const move = e => {
            const box = canvas.getBoundingClientRect()
            mouseX = Math.floor((e.clientX - box.left) * canvas.width / box.width)
            mouseY = Math.floor((e.clientY - box.top) * canvas.height / box.height)
        }
        canvas.style.touchAction = "none"
        listen(canvas, "pointermove", move)
        listen(canvas, "pointerdown", e => { move(e); mouseDown = true })
        listen(window, "pointerup", () => { mouseDown = false })
    }
    function useKeys() {
        listen(window, "keydown", e => { keys.add(e.key); if (canvas && (e.key.startsWith("Arrow") || e.key === " ")) e.preventDefault() })
        listen(window, "keyup", e => keys.delete(e.key))
        listen(window, "blur", () => { keys.clear(); mouseDown = false })
    }

    // ---- input
    function take(p, n) {
        const part = input.subarray(0, at(n))
        new Uint8Array(memory.buffer, at(p), part.length).set(part)
        input = input.subarray(part.length)
        return part.length
    }
    function askInPage() {
        const out = options.output
        if (!canWait || !out || typeof out === "function") return null
        return new Promise(done => {
            const field = document.createElement("input")
            field.setAttribute("aria-label", "Input for the program")
            field.addEventListener("keydown", e => {
                if (e.key !== "Enter") return
                field.remove()
                show(field.value + "\n", false)
                done(field.value)
            })
            out.append(field)
            field.focus()
        })
    }

    const host = {
        gw_write(fd, p, n) { show(readers[fd === 2 ? 2 : 1].decode(new Uint8Array(memory.buffer, at(p), at(n)), { stream: true }), fd === 2) },
        gw_can_wait() { return canWait ? 1 : 0 },
        gw_spawn(st) { queueMicrotask(() => call(() => entry(program.exports.__gw_thread)(st))) },
        gw_wait: waits((p, v) => {
            p = at(p)
            if (new Uint32Array(memory.buffer, p, 1)[0] !== at(v)) return
            return goOn(new Promise(done => { if (!waiters.has(p)) waiters.set(p, []); waiters.get(p).push(done) }))
        }),
        gw_wake(p, all) {
            const list = waiters.get(at(p))
            if (!list) return
            for (const done of list.splice(0, all ? list.length : 1)) done()
            if (list.length === 0) waiters.delete(at(p))
        },
        gw_read: waits((p, n) => {
            if (input.length > 0) return take(p, n)
            const l = options.read ? options.read() : askInPage() || (typeof prompt === "function" ? prompt() : null)
            const got = l => {
                if (l === null || l === undefined) return 0
                input = new TextEncoder().encode(l + "\n")
                return take(p, n)
            }
            return l instanceof Promise ? goOn(l).then(got) : got(l)
        }),
        gw_exit(code) { throw new Exit(code) },
        gw_arg_count() { return args.length },
        gw_arg_len(i) { return args[i].length },
        gw_arg(i, p) { const u = new Uint16Array(memory.buffer, at(p), args[i].length); for (let k = 0; k < u.length; k++) u[k] = args[i].charCodeAt(k) },
        gw_now() { return performance.now() },
        gw_time() { return Date.now() },
        gw_sleep: waits(ms => {
            if (canWait) return goOn(new Promise(done => setTimeout(done, ms)))
            try { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms) }          // not allowed for a page itself, only in a worker
            catch { const end = performance.now() + ms; while (performance.now() < end) { } }
        }),
        gw_random(p, n) {
            if (typeof crypto === "undefined" || !crypto.getRandomValues) return 0
            for (let i = 0; i < at(n); i += 65536) crypto.getRandomValues(new Uint8Array(memory.buffer, at(p) + i, Math.min(65536, at(n) - i)))
            return 1
        },
        gw_frames() { if (!frames) { frames = true; useKeys() } },
        gw_draw(p, width, height) {
            useCanvas()
            if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; canvas.style.setProperty("--ratio", width / height) }
            picture.putImageData(new ImageData(new Uint8ClampedArray(memory.buffer, at(p), width * height * 4), width, height), 0, 0)
        },
        gw_mouse_x() { return mouseX },
        gw_mouse_y() { return mouseY },
        gw_mouse_down() { return mouseDown ? 1 : 0 },
        gw_key_down(p, n) { return keys.has(units(p, n)) ? 1 : 0 },
        gw_title(p, n) { document.title = units(p, n) },
    }

    // ---- files: in the memory of the page. What is written to /downloads/ is offered as a download
    const files = new Map(Object.entries(options.files || {}))
    Object.assign(host, {
        gw_file_size(p, n) { const f = files.get(units(p, n)); return f ? f.length : -1 },
        gw_file_read(p, n, from, buf, len) {
            const f = files.get(units(p, n))
            if (!f) return 0
            const part = f.subarray(at(from), at(from) + at(len))
            new Uint8Array(memory.buffer, at(buf), part.length).set(part)
            return part.length
        },
        gw_file_write(p, n, from, buf, len) {
            const name = units(p, n), old = files.get(name) || new Uint8Array(0), end = at(from) + at(len)
            const f = end > old.length ? new Uint8Array(end) : old
            if (f !== old) f.set(old)
            f.set(new Uint8Array(memory.buffer, at(buf), at(len)), at(from))
            files.set(name, f)
        },
        gw_file_clear(p, n) { files.set(units(p, n), new Uint8Array(0)) },
        gw_file_remove(p, n) { return files.delete(units(p, n)) ? 1 : 0 },
        gw_file_count() { return files.size },
        gw_file_name(i, p, room) {                             // its length; written when there is room
            const name = [...files.keys()][i] || ""
            if (name.length <= at(room)) { const u = new Uint16Array(memory.buffer, at(p), name.length); for (let k = 0; k < u.length; k++) u[k] = name.charCodeAt(k) }
            return name.length
        },
        gw_file_done(p, n) {
            const name = units(p, n)
            if (!name.startsWith("/downloads/") || typeof document === "undefined") return
            const a = document.createElement("a")
            a.href = URL.createObjectURL(new Blob([files.get(name)]))
            a.download = name.slice(11)
            a.click()
            setTimeout(() => URL.revokeObjectURL(a.href), 60000)
        },
    })

    // ---- text that Gawin wants to give back: gw_text_len() units, then gw_text_take()
    let textForGawin = ""
    Object.assign(host, {
        gw_text_len() { return textForGawin.length },
        gw_text_take(p) { const u = new Uint16Array(memory.buffer, at(p), textForGawin.length); for (let k = 0; k < u.length; k++) u[k] = textForGawin.charCodeAt(k) },
    })

    // ---- http: fetch
    let answer = null
    Object.assign(host, {
        gw_fetch: waits(async (head, headLen, body, bodyLen, ms) => {              // head: method \n url \n name: value \n ...;  the status, 0: no answer
            const [method, url, ...lines] = units(head, headLen).split("\n")
            const headers = new Headers()
            const stopper = new AbortController(), timer = ms > 0 ? setTimeout(() => stopper.abort(), ms) : 0
            try {
                for (const l of lines) if (l) headers.append(l.slice(0, l.indexOf(":")), l.slice(l.indexOf(":") + 1).trim())
                const r = await fetch(url, { method, headers, signal: stopper.signal, body: at(bodyLen) > 0 ? new Uint8Array(memory.buffer, at(body), at(bodyLen)).slice() : undefined })
                answer = new Uint8Array(await r.arrayBuffer())
                textForGawin = [r.url, ...[...r.headers].map(([k, v]) => k + ": " + v)].join("\n")
                return stopped ? never : r.status
            } catch (e) {
                textForGawin = stopper.signal.aborted ? "it took too long" : e instanceof TypeError ? "no answer (the site cannot be reached, or does not allow this page to ask it)" : e.message
                return stopped ? never : 0
            } finally { clearTimeout(timer) }
        }),
        gw_fetch_len() { return answer.length },
        gw_fetch_take(p) { new Uint8Array(memory.buffer, at(p), answer.length).set(answer); answer = null },
    })

    // ---- glyphs from the fonts of the browser, for `canvas`
    let pen = null, glyph = null
    const fonts = ["system-ui, 'Segoe UI', sans-serif", "system-ui, 'Segoe UI', sans-serif", "ui-monospace, Consolas, Menlo, 'DejaVu Sans Mono', monospace"]
    function usePen(font, size) {
        pen ??= (typeof OffscreenCanvas === "function" ? new OffscreenCanvas(64, 64) : document.createElement("canvas")).getContext("2d", { willReadFrequently: true })
        pen.font = (font === 1 ? "bold " : "") + size + "px " + fonts[font]
    }
    Object.assign(host, {
        gw_has_fonts() { return typeof OffscreenCanvas === "function" || typeof document !== "undefined" ? 1 : 0 },
        gw_font_measure(font, what) {                          // for a size of 1; what: 0 above the line, 1 below it, else the width of a character
            usePen(font, 100)
            const m = pen.measureText(what > 1 ? String.fromCodePoint(what) : "Hg")
            return (what === 0 ? m.fontBoundingBoxAscent : what === 1 ? m.fontBoundingBoxDescent : m.width) / 100
        },
        gw_glyph(font, code, size, dx, out) {                  // draws it; its place and size to `out`
            const s = String.fromCodePoint(code)
            usePen(font, size)
            const m = pen.measureText(s)
            const x = Math.floor(-m.actualBoundingBoxLeft + dx) - 1, y = -Math.ceil(m.actualBoundingBoxAscent) - 1
            const w = Math.ceil(m.actualBoundingBoxRight + dx) + 1 - x, h = Math.ceil(m.actualBoundingBoxDescent) + 1 - y
            const box = new Int32Array(memory.buffer, at(out), 4)
            if (!(w > 2 && h > 2 && w < 2000 && h < 2000)) { box.set([0, 0, 0, 0]); return }
            if (pen.canvas.width < w || pen.canvas.height < h) { pen.canvas.width = Math.max(w, pen.canvas.width); pen.canvas.height = Math.max(h, pen.canvas.height); usePen(font, size) }
            pen.clearRect(0, 0, w, h)
            pen.fillStyle = "#000"
            pen.fillText(s, dx - x, -y)
            glyph = pen.getImageData(0, 0, w, h).data
            box.set([x, y, w, h])
        },
        gw_glyph_take(p) { const d = new Uint8Array(memory.buffer, at(p), glyph.length / 4); for (let i = 0; i < d.length; i++) d[i] = glyph[i * 4 + 3] },
    })

    // ---- a window: a canvas over the whole page (or options.canvas), for `window` and `gui`
    let win = null
    const KIND = { keyDown: 0, keyUp: 1, text: 2, move: 3, down: 4, up: 5, leave: 6, wheel: 7, resized: 8, focus: 9, blur: 10, close: 11, dropped: 12, touch: 100 }
    const KEYS = { Enter: 49, Escape: 50, Backspace: 51, Tab: 52, " ": 53, ArrowLeft: 54, ArrowRight: 55, ArrowUp: 56, ArrowDown: 57, Home: 58, End: 59, PageUp: 60, PageDown: 61, Insert: 62, Delete: 63,
                   Shift: 64, Control: 65, Alt: 66, Meta: 67, "+": 68, "-": 69, ",": 70, ".": 71 }
    function keyNumber(e) {
        const k = e.key
        if (/^[a-zA-Z]$/.test(k)) return k.toLowerCase().charCodeAt(0) - 96
        if (/^[0-9]$/.test(k)) return 27 + Number(k)
        if (/^F([1-9]|1[0-2])$/.test(k)) return 36 + Number(k.slice(1))
        if (KEYS[k]) return KEYS[k]
        return /^Key[A-Z]$/.test(e.code) ? e.code.charCodeAt(3) - 64 : 0             // another script: the place on the keyboard
    }
    function push(kind, e = {}) {
        const last = win.queue[win.queue.length - 1]
        const altGr = e.getModifierState && e.getModifierState("AltGraph")
        const ev = { kind, key: e.number || 0, flags: (e.shiftKey ? 1 : 0) | ((e.ctrlKey || e.metaKey) && !altGr ? 2 : 0) | (e.altKey && !altGr ? 4 : 0) | (e.repeat ? 8 : 0),
                     button: e.buttonNumber || 0, x: e.px || 0, y: e.py || 0, wheel: e.notches || 0, text: e.text || "" }
        if (last && last.kind === kind && (kind === KIND.move || kind === KIND.resized)) win.queue[win.queue.length - 1] = ev
        else win.queue.push(ev)
        if (win.wake) win.wake()
    }
    function openWindow() {
        const own = !options.canvas
        const c = options.canvas || document.createElement("canvas")
        const field = document.createElement("textarea")                             // gets what is typed: dead keys, input methods, pasting, the keyboard of a phone
        field.setAttribute("aria-label", "Keyboard input"); field.autocapitalize = "off"; field.autocomplete = "off"; field.spellcheck = false
        field.style.cssText = "position:fixed;left:0;top:0;width:1px;height:1em;opacity:0;border:0;padding:0;resize:none;z-index:9998;font-size:16px;pointer-events:none"
        win = { c, field, queue: [], wake: null, copied: "", own, typing: false, off: [] }
        if (own) { c.style.cssText = "position:fixed;inset:0;width:100vw;height:100dvh;margin:0;z-index:9999;image-rendering:auto"; document.body.append(c) }
        c.style.touchAction = "none"; c.style.outline = "none"; c.style.imageRendering = "auto"
        document.body.append(field)
        const on = (t, n, f, o) => { t.addEventListener(n, f, o); win.off.push(() => t.removeEventListener(n, f, o)) }
        const touchOnly = matchMedia("(pointer: coarse)").matches && !matchMedia("(any-pointer: fine)").matches
        const wants = () => { if (!touchOnly || win.typing) field.focus({ preventScroll: true }) }
        const place = e => { const b = c.getBoundingClientRect(); e.px = (e.clientX - b.left) * c.width / b.width; e.py = (e.clientY - b.top) * c.height / b.height; return e }
        const button = e => { e.buttonNumber = e.button === 0 ? 0 : e.button === 2 ? 1 : 2; return e }
        on(c, "pointermove", e => push(e.pointerType === "touch" ? KIND.touch + 1 : KIND.move, place(e)))
        on(c, "pointerdown", e => { e.preventDefault(); wants(); c.setPointerCapture(e.pointerId); if (e.pointerType === "touch") { if (e.isPrimary) push(KIND.touch, place(e)) } else push(KIND.down, button(place(e))) })
        on(c, "pointerup", e => { if (e.pointerType === "touch") { if (e.isPrimary) push(KIND.touch + 2, place(e)) } else push(KIND.up, button(place(e))) })
        on(c, "pointercancel", e => push(KIND.touch + 3, place(e)))
        on(c, "pointerleave", e => { if (e.pointerType !== "touch") push(KIND.leave) })
        on(c, "contextmenu", e => e.preventDefault())
        on(c, "wheel", e => { e.preventDefault(); e.notches = -e.deltaY / (e.deltaMode === 1 ? 3 : e.deltaMode === 2 ? 1 : 100); if (e.notches) push(KIND.wheel, place(e)) }, { passive: false })
        on(window, "keydown", e => {
            if (e.target !== field && e.target !== document.body && e.target !== c) return   // somebody else on the page
            if (e.isComposing || e.keyCode === 229) return
            e.number = keyNumber(e)
            const ctrl = (e.ctrlKey || e.metaKey) && !e.getModifierState("AltGraph")
            if (ctrl && e.number === 22) {                                           // Ctrl+V comes with the text (paste); where that is not allowed: what was copied here
                clearTimeout(win.late); win.late = setTimeout(() => push(KIND.keyDown, { number: 22, ctrlKey: true }), 400)
                return
            }
            if (e.target !== field && !touchOnly) wants()
            if (ctrl ? e.key.length === 1 && !(e.shiftKey && e.number === 9) : (e.key.length > 1 && !["Dead", "F5", "F11", "F12", "Shift", "Control", "Alt", "Meta", "AltGraph", "Process", "Unidentified"].includes(e.key))) e.preventDefault()
            push(KIND.keyDown, e)
        })
        on(window, "keyup", e => { if (e.target === field || e.target === document.body || e.target === c) { e.number = keyNumber(e); push(KIND.keyUp, e) } })
        const typed = () => { for (const s of field.value.replace(/[\n\r\t]/g, "")) push(KIND.text, { text: s }); field.value = "" }
        on(field, "beforeinput", e => {                                              // the keyboard of a phone has no keydown worth the name
            const n = e.inputType === "deleteContentBackward" ? 51 : e.inputType === "insertLineBreak" || e.inputType === "insertParagraph" ? 49 : 0
            if (n && !e.isComposing) { e.preventDefault(); push(KIND.keyDown, { number: n }); push(KIND.keyUp, { number: n }) }
        })
        on(field, "input", e => { if (!e.isComposing) typed() })
        on(field, "compositionend", typed)
        on(document, "paste", e => { if (e.target !== field && e.target !== document.body) return; e.preventDefault(); clearTimeout(win.late); win.copied = e.clipboardData.getData("text") || win.copied; push(KIND.keyDown, { number: 22, ctrlKey: true }) })
        on(window, "focus", () => { push(KIND.focus); wants() })
        on(window, "blur", () => push(KIND.blur))
        on(c, "dragover", e => e.preventDefault())
        on(c, "drop", async e => { e.preventDefault(); for (const f of [...e.dataTransfer.files]) { const name = "/dropped/" + f.name; files.set(name, new Uint8Array(await f.arrayBuffer())); if (win) push(KIND.dropped, { text: name }) } })
        const fit = () => {
            const b = c.getBoundingClientRect(), r = devicePixelRatio || 1
            const w = Math.max(1, Math.round(b.width * r)), h = Math.max(1, Math.round(b.height * r))
            if (w === win.w && h === win.h && r === win.scale) return
            win.w = w; win.h = h; win.scale = r
            push(KIND.resized)
        }
        const watch = new ResizeObserver(fit)
        watch.observe(c)
        on(window, "resize", fit)
        win.off.push(() => watch.disconnect())
        fit()
        win.queue = []
        wants()
    }
    function closeWindow() {
        if (!win) return
        for (const f of win.off) f()
        win.field.remove()
        if (win.own) win.c.remove()
        win = null
    }
    listening.push(closeWindow)
    function ask(title, text, buttons) {                       // the number of the button; the last one for Escape
        return new Promise(done => {
            const d = document.createElement("dialog"), h = document.createElement("h3"), p = document.createElement("p"), row = document.createElement("div")
            d.style.cssText = "font:15px/1.45 system-ui,sans-serif;border:1px solid #8886;border-radius:10px;padding:20px;max-width:420px;box-shadow:0 12px 40px #0006;color-scheme:light dark"
            h.style.cssText = "margin:0 0 8px;font-size:17px"; p.style.cssText = "margin:0 0 18px;white-space:pre-wrap;overflow-wrap:anywhere"; row.style.cssText = "display:flex;gap:8px;justify-content:flex-end"
            h.textContent = title; p.textContent = text
            let which = buttons.length - 1
            buttons.forEach((b, i) => { const x = document.createElement("button"); x.textContent = b; x.style.cssText = "font:inherit;padding:6px 16px;border-radius:6px;border:1px solid #8888"; x.onclick = () => { which = i; d.close() }; row.append(x) })
            d.append(h, p, row)
            d.onclose = () => { d.remove(); if (win) win.field.focus(); done(which) }
            document.body.append(d)
            d.showModal()
        })
    }
    Object.assign(host, {
        gw_win_open(p, n) { if (typeof document === "undefined" || win) return 0; document.title = units(p, n); openWindow(); return canWait ? 1 : 2 },
        gw_win_close() { closeWindow() },
        gw_win_size(out) { new Int32Array(memory.buffer, at(out), 3).set([win.w, win.h, Math.round(win.scale * 1000)]) },
        gw_win_wake(set) { if (!win) return 0; const was = win.poked; win.poked = !!set; if (set && win.wake) win.wake(); return was ? 1 : 0 },
        gw_win_wait: waits(ms => {
            if (win.queue.length > 0 || win.poked) return
            return goOn(new Promise(done => {
                const w = win
                let timer = 0
                const go = () => { clearTimeout(timer); w.wake = null; done() }
                w.wake = go
                if (ms >= 0) timer = setTimeout(go, ms)
            }))
        }),
        gw_win_event(out) {                                    // the next event to `out`: 4 numbers, 3 fractions, the length of its text
            const e = win && win.queue.shift()
            if (!e) return 0
            new Int32Array(memory.buffer, at(out), 4).set([e.kind, e.key, e.flags, e.button])
            new Float32Array(memory.buffer, at(out) + 16, 3).set([e.x, e.y, e.wheel])
            textForGawin = e.text
            return 1
        },
        gw_win_show(p, w, h) {
            const c = win.c
            if (c.width !== w || c.height !== h) { c.width = w; c.height = h }
            const n = w * h, from = new Uint32Array(memory.buffer, at(p), n), to = new Uint32Array(n)
            for (let i = 0; i < n; i++) { const v = from[i]; to[i] = 0xFF000000 | (v & 0xFF00) | ((v & 255) << 16) | ((v >> 16) & 255) }
            c.getContext("2d").putImageData(new ImageData(new Uint8ClampedArray(to.buffer), w, h), 0, 0)
        },
        gw_win_cursor(i) { win.c.style.cursor = ["default", "pointer", "text", "crosshair", "ew-resize", "ns-resize", "wait"][i] },
        gw_win_typing(yes, x, y) {
            const b = win.c.getBoundingClientRect(), r = win.scale
            win.field.style.left = Math.max(0, Math.min(innerWidth - 2, b.left + x / r)) + "px"; win.field.style.top = Math.max(0, Math.min(innerHeight - 20, b.top + y / r)) + "px"
            if (win.typing === !!yes) return
            win.typing = !!yes
            if (matchMedia("(pointer: coarse)").matches) yes ? win.field.focus({ preventScroll: true }) : win.field.blur()
        },
        gw_win_icon(p, w, h) {
            const c = document.createElement("canvas"); c.width = w; c.height = h
            const d = new Uint8ClampedArray(memory.buffer.slice(at(p), at(p) + w * h * 4)); for (let i = 0; i < d.length; i += 4) { const b = d[i]; d[i] = d[i + 2]; d[i + 2] = b }
            c.getContext("2d").putImageData(new ImageData(d, w, h), 0, 0)
            let l = document.querySelector("link[rel=icon]"); if (!l) { l = document.createElement("link"); l.rel = "icon"; document.head.append(l) }
            l.href = c.toDataURL()
        },
        gw_win_copy(p, n) { const t = units(p, n); if (win) win.copied = t; if (navigator.clipboard) navigator.clipboard.writeText(t).catch(() => { }) },
        gw_win_copied() { textForGawin = win ? win.copied : "" },
        gw_dark() { return typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: dark)").matches ? 1 : 0 },
        gw_ask: waits((title, tn, text, n, kind) => {
            if (typeof document === "undefined") return 0
            if (!canWait) { const t = units(title, tn) + "\n\n" + units(text, n); if (kind === 0) { alert(t); return 0 } return confirm(t) ? 0 : 1 }
            return goOn(ask(units(title, tn), units(text, n), kind === 0 ? ["OK"] : ["Yes", "No", "Cancel"]))
        }),
        gw_pick_file: waits((p, n) => {                        // its name in gw_text_...; "": none
            textForGawin = ""
            if (typeof document === "undefined" || !canWait) return
            return goOn(new Promise(done => {
                const i = document.createElement("input"); i.type = "file"; i.accept = units(p, n)
                i.addEventListener("cancel", () => done())
                i.addEventListener("change", async () => {
                    const f = i.files[0]
                    if (f) { const name = "/picked/" + f.name; files.set(name, new Uint8Array(await f.arrayBuffer())); textForGawin = name }
                    done()
                })
                i.click()
            }))
        }),
    })

    // ---- run
    if (typeof source === "string" || source instanceof URL) source = await fetch(source)
    if (typeof Response !== "undefined" && source instanceof Response) {
        if (!source.ok) throw new Error("cannot load " + source.url + ": " + source.status)
        source = await source.arrayBuffer()
    }
    const program = { exitCode: null, exports: null, memory: null, files, text: units, stop() { stopped = true; for (const f of listening.splice(0)) f() } }
    const imports = typeof options.imports === "function" ? options.imports(program) : options.imports
    const { instance } = await WebAssembly.instantiate(source, { ...imports, gawin: host })
    program.exports = instance.exports
    program.memory = memory = instance.exports.memory
    async function call(f) {                                 // true: the program goes on
        if (stopped) return false
        try { await f(); return !stopped }
        catch (e) {
            if (stopped && program.exitCode !== null) return false
            if (e instanceof Exit) program.exitCode = e.code
            else { program.exitCode = 134; show("the program crashed: " + e.message + "\n", true); console.error(e) }
            program.stop()
            ended()
            return false
        }
        finally { if (program.exitCode !== null || !frames) lastLines() }
    }
    const stop = new Promise(done => { ended = done })       // exit() in any thread ends the program
    if (await Promise.race([call(entry(instance.exports.__gw_start)), stop.then(() => false)])) {
        if (!frames) { program.exitCode = 0; lastLines() }
        else {
            const frame = entry(instance.exports.__gw_frame)
            let begin = null
            const next = async now => {
                if (stopped) return
                if (begin === null) begin = now
                if (await call(() => frame(now - begin))) requestAnimationFrame(next)
            }
            requestAnimationFrame(next)
        }
    }
    return program
}
