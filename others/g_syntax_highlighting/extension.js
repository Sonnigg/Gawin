// Gawin for VS Code: starts gawinls (the Gawin language server) and connects it to .gw files.
"use strict";
const vscode = require("vscode");
const path = require("path");
const fs = require("fs");
const { LanguageClient, State } = require("vscode-languageclient/node");

let client = null;
let output = null;
let status = null;

const exe = process.platform === "win32" ? "gawinls.exe" : "gawinls";

function isFile(p) {
    try { return fs.statSync(p).isFile(); } catch { return false; }
}

function expand(p) {
    if (!p) return p;
    if (p.startsWith("~")) p = path.join(require("os").homedir(), p.slice(1));
    const ws = vscode.workspace.workspaceFolders;
    if (ws && ws.length) p = p.replace("${workspaceFolder}", ws[0].uri.fsPath);
    return p;
}

// gawin.server.path, then bin/ or gawinls/ in a workspace folder (the Gawin repository itself), then PATH
function findServer() {
    const configured = expand(vscode.workspace.getConfiguration("gawin").get("server.path"));
    if (configured) return isFile(configured) ? configured : null;
    for (const f of vscode.workspace.workspaceFolders || []) {
        let dir = f.uri.fsPath;
        for (let up = 0; up < 6; up++) {
            for (const c of [path.join(dir, "bin", exe), path.join(dir, "gawinls", exe)]) if (isFile(c)) return c;
            const parent = path.dirname(dir);
            if (parent === dir) break;
            dir = parent;
        }
    }
    for (const d of (process.env.PATH || "").split(path.delimiter)) {
        const c = path.join(d, exe);
        if (d && isFile(c)) return c;
    }
    return null;
}

function settings() {
    const c = vscode.workspace.getConfiguration("gawin");
    return {
        gawin: {
            stdPath: expand(c.get("stdPath")) || "",
            target: c.get("target") || "",
            includeDirs: (c.get("includeDirs") || []).map(expand),
            inlayHints: { enabled: c.get("inlayHints.enabled") },
            formatting: { enabled: c.get("formatting.enabled") },
            semanticTokens: c.get("semanticTokens.enabled"),
            debounceMs: c.get("diagnostics.delay"),
        },
    };
}

async function start(context) {
    const server = findServer();
    if (!server) {
        const pick = await vscode.window.showWarningMessage(
            "Gawin: the language server (gawinls) was not found. Highlighting and snippets still work. " +
            "Build it with gawinls/build.bat (or setup.ps1) and set \"gawin.server.path\" if it is not in bin/ or on PATH.",
            "Open Settings");
        if (pick === "Open Settings") vscode.commands.executeCommand("workbench.action.openSettings", "gawin.server.path");
        status.text = "$(warning) Gawin";
        status.tooltip = "gawinls not found";
        status.show();
        return;
    }
    const args = [];
    const log = vscode.workspace.getConfiguration("gawin").get("server.logFile");
    if (log) args.push("--log", expand(log));
    const serverOptions = { command: server, args, options: { env: process.env } };
    const clientOptions = {
        documentSelector: [{ scheme: "file", language: "gawin" }, { scheme: "untitled", language: "gawin" }],
        initializationOptions: settings(),
        outputChannel: output,
        synchronize: {
            configurationSection: "gawin",
            fileEvents: [
                vscode.workspace.createFileSystemWatcher("**/*.gw"),
                vscode.workspace.createFileSystemWatcher("**/gawin.pl"),
                vscode.workspace.createFileSystemWatcher("**/gawin.lock"),
            ],
        },
    };
    client = new LanguageClient("gawin", "Gawin Language Server", serverOptions, clientOptions);
    client.onDidChangeState((e) => {
        if (e.newState === State.Running) { status.text = "$(check) Gawin"; status.tooltip = "gawinls: " + server; }
        else if (e.newState === State.Starting) { status.text = "$(sync~spin) Gawin"; }
        else { status.text = "$(error) Gawin"; status.tooltip = "gawinls stopped (see the Gawin output)"; }
    });
    status.show();
    await client.start();
}

async function stop() {
    if (!client) return;
    const c = client; client = null;
    try { await c.stop(); } catch { /* already gone */ }
}

async function activate(context) {
    output = vscode.window.createOutputChannel("Gawin");
    status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 0);
    status.text = "$(sync~spin) Gawin";
    status.command = "gawin.showOutput";
    context.subscriptions.push(output, status);
    context.subscriptions.push(vscode.commands.registerCommand("gawin.restartServer", async () => { await stop(); await start(context); }));
    context.subscriptions.push(vscode.commands.registerCommand("gawin.showOutput", () => output.show(true)));
    context.subscriptions.push(vscode.workspace.onDidChangeConfiguration(async (e) => {
        if (e.affectsConfiguration("gawin.server")) { await stop(); await start(context); }
    }));
    await start(context);
}

function deactivate() { return stop(); }

module.exports = { activate, deactivate };
