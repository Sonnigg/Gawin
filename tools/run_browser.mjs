// Runs a program for browser-wasm32 in Node, with the gawin.js that pages use: node tools/run_browser.mjs prog.wasm [args]
import fs from "node:fs"
import { pathToFileURL } from "node:url"
const file = process.argv[2]
const { gawin } = await import(pathToFileURL(fs.realpathSync(file.replace(/\.wasm$/, ".js"))))
let input = null
const program = await gawin(fs.readFileSync(file), {
    args: process.argv.slice(3),
    output: (text, isError) => fs.writeSync(isError ? 2 : 1, text),
    read: () => { input ??= fs.readFileSync(0, "utf8").split("\n"); return input.length > 1 ? input.shift() : null },
})
process.exitCode = program.exitCode
