// Runs a Gawin program that was built with `gawinc --target browser-wasm32`.
//
//   import gawin from "./hello.js"
//   const program = await gawin("hello.wasm", { output: document.querySelector("pre") })
//
// source    a URL, a Response, or the bytes of the .wasm
// options   output    an element that shows what the program prints, or a function (text, isError); without it: the console
//           args      what `main(args)` gets after the program name
//           canvas    the canvas for browser::draw; without it one is made
//           read      () => a line of input (or a promise of one), or null at the end; without it: a field in `output`, or prompt()
//           imports   functions for `extern "name" func`: { name: { func(...) {} } }, or program => ({ name: ... }) when
//                     they need the program, for its memory or program.text(pointer, length)
// result    when `main` has ended, the program: { exitCode, exports, memory, text(pointer, length), stop() }; exports has every `__ABI func`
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

    // ---- run
    if (typeof source === "string" || source instanceof URL) source = await fetch(source)
    if (typeof Response !== "undefined" && source instanceof Response) {
        if (!source.ok) throw new Error("cannot load " + source.url + ": " + source.status)
        source = await source.arrayBuffer()
    }
    const program = { exitCode: null, exports: null, memory: null, text: units, stop() { stopped = true; for (const f of listening.splice(0)) f() } }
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
