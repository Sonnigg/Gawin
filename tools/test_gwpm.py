#!/usr/bin/env python3
"""Tests for gwpm, the Gawin package manager (Linux / macOS host; needs git and a built gawinc).

Builds throwaway packages and local git "remotes" in a temporary folder and checks: new / init, path and git
dependencies, version tags and requirements, transitive resolution, gawin.lock reuse, update, conflicts (with the
manifest left unchanged), the registry, remove, build / run / check / test / tree / clean, and the error messages
of the configuration language.

usage: tools/test_gwpm.py [--gwpm gwpm/gwpm] [--gawinc gawinc/gawinc]
"""
import argparse, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
failures = []

def check(name, cond, detail=""):
    print(("ok     " if cond else "FAIL   ") + name, flush=True)
    if not cond: failures.append(name); print("       " + detail.replace("\n", "\n       "))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gwpm", default=os.path.join(ROOT, "gwpm", "gwpm"))
    ap.add_argument("--gawinc", default=os.path.join(ROOT, "gawinc", "gawinc"))
    a = ap.parse_args()
    tmp = tempfile.mkdtemp(prefix="gwpmtest")
    env = dict(os.environ, GAWIN_HOME=os.path.join(tmp, "home"), GAWINC=os.path.abspath(a.gawinc), GAWIN_COLOR="0",
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    env.pop("GAWIN_REGISTRY", None)
    gw = os.path.abspath(a.gwpm)

    def gwpm(cwd, *args, extra_env=None):
        e = dict(env, **(extra_env or {}))
        p = subprocess.run([gw, *args], cwd=cwd, capture_output=True, env=e, timeout=300)
        return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")
    def git(cwd, *args):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=env)
    def write(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f: f.write(text)
    def read(path):
        with open(path) as f: return f.read()
    def release(repo, name, version, body):
        man = os.path.join(repo, "gawin.pl")
        text = read(man)
        import re
        write(man, re.sub(r'"version"(\s*)=> "[^"]*"', lambda m: '"version"' + m.group(1) + '=> "' + version + '"', text, count=1))
        write(os.path.join(repo, "src", name + ".gw"), body)
        git(repo, "add", "-A"); git(repo, "commit", "-qm", "v" + version); git(repo, "tag", "v" + version)

    try:
        # ---------------------------------------------------------------- new / run
        rc, out = gwpm(tmp, "new", "app")
        check("new creates a program", rc == 0 and os.path.exists(os.path.join(tmp, "app", "src", "main.gw")), out)
        app = os.path.join(tmp, "app")
        rc, out = gwpm(app, "run")
        check("run a fresh package", rc == 0 and "Hello from app!" in out, out)
        rc, out = gwpm(tmp, "new", "app")
        check("new refuses an existing folder", rc != 0 and "already exists" in out, out)

        # ---------------------------------------------------------------- path dependency
        rc, out = gwpm(tmp, "new", "util", "--lib")
        check("new --lib creates a library", rc == 0 and os.path.exists(os.path.join(tmp, "util", "src", "util.gw")), out)
        rc, out = gwpm(app, "add", "util", "--path", "../util")
        check("add a path dependency", rc == 0 and '"path" => "../util"' in read(os.path.join(app, "gawin.pl")), out)
        check("manifest comments survive add", "# dependencies are a list of hashes" in read(os.path.join(app, "gawin.pl")))
        write(os.path.join(app, "src", "main.gw"), 'import util\nfunc main() { println(util::greet("Gawin")) }\n')
        rc, out = gwpm(app, "run")
        check("use a path dependency", rc == 0 and "Hello, Gawin!" in out, out)
        check("lock records the path relative", '"source" => "path+../util"' in read(os.path.join(app, "gawin.lock")))
        rc, out = gwpm(os.path.join(app, "src"), "build")
        check("commands work from a subfolder", rc == 0, out)
        check("build output in target/", os.path.exists(os.path.join(app, "target", "linux-x64", "app")) or sys.platform != "linux")

        # ---------------------------------------------------------------- git dependencies with version tags
        repos = os.path.join(tmp, "repos"); os.makedirs(repos)
        for n in ("strutil", "mathx"):
            gwpm(repos, "new", n, "--lib"); git(os.path.join(repos, n), "init", "-q")
        su, mx = os.path.join(repos, "strutil"), os.path.join(repos, "mathx")
        release(su, "strutil", "1.0.0", 'module strutil\npub func shout(s: str) -> str { return s.to_upper() }\n')
        release(su, "strutil", "1.1.0", 'module strutil\npub func shout(s: str) -> str { return "$(s.to_upper())!" }\n')
        release(su, "strutil", "2.0.0", 'module strutil\npub func shout(s: str) -> str { return "v2" }\n')
        rc, out = gwpm(mx, "add", "strutil", "--git", su, "--version", "^1.0")
        check("library adds a git dependency", rc == 0, out)
        release(mx, "mathx", "0.3.0", 'module mathx\nimport strutil\npub func label(x: i64) -> str { return strutil::shout("square $(x * x)") }\n')

        rc, out = gwpm(tmp, "new", "app2"); app2 = os.path.join(tmp, "app2")
        rc, out = gwpm(app2, "add", "mathx", "--git", mx)
        man = read(os.path.join(app2, "gawin.pl"))
        check("add without --version writes a caret requirement", rc == 0 and '"version" => "^0.3.0"' in man, out + man)
        write(os.path.join(app2, "src", "main.gw"), 'import mathx\nfunc main() { println(mathx::label(7)) }\n')
        rc, out = gwpm(app2, "run")
        check("transitive git dependency picks the newest ^1 (1.1.0, not 2.0.0)", rc == 0 and "SQUARE 49!" in out, out)
        lock = read(os.path.join(app2, "gawin.lock"))
        check("lock has both packages with commits", '"name" => "strutil", "version" => "1.1.0"' in lock and '"rev" =>' in lock, lock)
        rc, out = gwpm(app2, "tree")
        check("tree shows the transitive dependency", rc == 0 and "mathx 0.3.0" in out and "strutil 1.1.0" in out, out)

        # a new compatible release: the lock keeps 1.1.0 until `update`
        git(su, "checkout", "-q", "v1.1.0", "-b", "rel1")
        release(su, "strutil", "1.2.0", 'module strutil\npub func shout(s: str) -> str { return "[$(s.to_upper())]" }\n')
        rc, out = gwpm(app2, "run")
        check("lock keeps the recorded version", rc == 0 and "SQUARE 49!" in out, out)
        rc, out = gwpm(app2, "update")
        check("update moves to the newest matching version", rc == 0 and '"version" => "1.2.0"' in read(os.path.join(app2, "gawin.lock")), out)
        rc, out = gwpm(app2, "run")
        check("updated dependency is used", rc == 0 and "[SQUARE 49]" in out, out)

        # conflicting requirements: a clear error, and the manifest is left as it was
        before = read(os.path.join(app2, "gawin.pl"))
        rc, out = gwpm(app2, "add", "strutil", "--git", su, "--version", "^2.0")
        check("conflict is reported with both requirements", rc != 0 and "app2 requires ^2.0" in out and "mathx 0.3.0 requires ^1.0" in out, out)
        check("conflict leaves the manifest unchanged", read(os.path.join(app2, "gawin.pl")) == before)

        # tag / branch pins
        rc, out = gwpm(app2, "add", "strutil", "--git", su, "--tag", "v1.0.0")
        check("tag pin that conflicts with ^1.0? no: 1.0.0 satisfies ^1.0", rc == 0, out)
        rc, out = gwpm(app2, "run")
        check("tag pin is used", rc == 0 and "SQUARE 49\n" in out, out)
        rc, out = gwpm(app2, "remove", "strutil")
        check("remove a dependency", rc == 0 and "strutil" not in read(os.path.join(app2, "gawin.pl")), out)
        rc, out = gwpm(app2, "add", "strutil", "--git", su, "--tag", "v9.9.9")
        check("unknown tag is an error", rc != 0 and "v9.9.9" in out, out)

        # ---------------------------------------------------------------- registry
        reg = os.path.join(tmp, "registry")
        write(os.path.join(reg, "index.pl"), 'my $index = {\n    "strutil" => { "git" => "%s", "description" => "string helpers" },\n};\n' % su)
        gwpm(tmp, "new", "app3"); app3 = os.path.join(tmp, "app3")
        rc, out = gwpm(app3, "add", "strutil@^1.1", extra_env={"GAWIN_REGISTRY": reg})
        check("add from the registry", rc == 0 and '"version" => "^1.1"' in read(os.path.join(app3, "gawin.pl")), out)
        rc, out = gwpm(app3, "add", "nothere", extra_env={"GAWIN_REGISTRY": reg})
        check("missing registry package is an error", rc != 0 and "not in the registry" in out, out)
        rc, out = gwpm(app3, "add", "nothere", extra_env={"GAWIN_REGISTRY": "none"})
        check("no registry configured is explained", rc != 0 and "no registry is configured" in out, out)

        # ---------------------------------------------------------------- test / check / clean
        write(os.path.join(app, "tests", "greet.gw"), 'import util\nfunc main() { println(util::greet("t")) }\n')
        write(os.path.join(app, "tests", "greet.out"), "Hello, t!\n")
        write(os.path.join(app, "tests", "exit.gw"), 'func main() -> i32 { return 4 }\n')
        rc, out = gwpm(app, "test")
        check("test runs tests/*.gw and compares .out files", rc != 0 and "greet.gw ... ok" in out and "exit.gw ... FAILED" in out and "exit status 4" in out, out)
        os.remove(os.path.join(app, "tests", "exit.gw"))
        rc, out = gwpm(app, "test")
        check("passing tests", rc == 0 and "1 passed, 0 failed" in out, out)
        rc, out = gwpm(app, "check")
        check("check", rc == 0, out)
        rc, out = gwpm(os.path.join(tmp, "util"), "build")
        check("build of a library type-checks it", rc == 0 and "library" in out, out)
        rc, out = gwpm(app, "clean")
        check("clean removes target/", rc == 0 and not os.path.exists(os.path.join(app, "target")), out)

        # ---------------------------------------------------------------- configuration language errors
        bad = os.path.join(tmp, "bad"); os.makedirs(os.path.join(bad, "src"))
        write(os.path.join(bad, "src", "main.gw"), 'func main() { }\n')
        cases = [
            ('my $pkg = { "name" => "x", "version" => "0.1." . "0" };', "1:48: operators are not allowed"),
            ('my $pkg = { "name" => "x", "version" => system("ls") };', "`system` is code"),
            ('my $pkg = { "name" => $n, "version" => "0.1.0" };', "variables and expressions are not allowed"),
            ('my $pkg = { "name" => "x", "version" => "0.1.0", "dependencies" => "y" };', '"dependencies" must be a list'),
            ('my $pkg = { "name" => "x", "version" => "one" };', '"one" is not a version'),
            ('my $pkg = { "name" => "x", "version" => "0.1.0", "colour" => 1 };', 'unknown key "colour"'),
            ('my $pkg = { "name" => "x", "version" => "0.1.0", "dependencies" => [ { "name" => "y", "path" => ".", "version" => "^q" } ] };', '"^q" is not a version'),
            ('my $pkg = {\n  "name" => "x",\n  "version" => "0.1.0"\n', "1:11: unterminated hash"),
            ('my $pkg = { "name" => "x", "name" => "y", "version" => "0.1.0" };', 'the key "name" appears twice'),
            ('print "hello";', "expected `my $name = ...;`"),
            ('my $pkg = { "name" => "Bad-Name", "version" => "0.1.0" };', "is not a valid package name"),
            ('my $pkg = { "name" => "x", "version" => "0.1.0", "dependencies" => [ { "name" => "y", "path" => ".", "git" => "z" } ] };', 'has both "path" and "git"'),
        ]
        for src, want in cases:
            write(os.path.join(bad, "gawin.pl"), src + "\n")
            rc, out = gwpm(bad, "build")
            check("config error: " + want, rc != 0 and want in out, out)
        write(os.path.join(bad, "gawin.pl"), '# comment\nmy $pkg = {\n    name => "x",            # bare keys\n    version => 0.1.0,       # an unquoted version\n    dependencies => no,\n    targets => [\'linux-x64\'],\n    metadata => { anything => [1, 2, yes, undef] },\n};\n')
        rc, out = gwpm(bad, "build")
        check("relaxed Perl syntax is accepted", rc == 0, out)

        # ================================================================ registries, publishing and integrity
        def bare(path):
            subprocess.run(["git", "init", "-q", "--bare", path], check=True, capture_output=True, env=env)
            return path
        pub = os.path.join(tmp, "pub"); os.makedirs(pub)
        regbare = bare(os.path.join(pub, "registry.git"))
        rc, out = gwpm(pub, "registry", "init", "regsrc", "--name", "test")
        check("registry init", rc == 0 and os.path.exists(os.path.join(pub, "regsrc", "index.pl")), out)
        regsrc = os.path.join(pub, "regsrc")
        git(regsrc, "remote", "add", "origin", regbare); git(regsrc, "push", "-q", "origin", "HEAD:refs/heads/main")
        subprocess.run(["git", "--git-dir=" + regbare, "symbolic-ref", "HEAD", "refs/heads/main"], check=True, env=env)
        renv = {"GAWIN_REGISTRY": regbare}

        def library(name, version, body, deps="no", desc="a library"):
            d = os.path.join(pub, name)
            if not os.path.exists(d):
                gwpm(pub, "new", name, "--lib"); git(d, "init", "-q")
                git(d, "remote", "add", "origin", bare(os.path.join(pub, name + ".git")))
            write(os.path.join(d, "gawin.pl"), 'my $pkg = {\n    "name" => "%s",\n    "version" => "%s",\n    "description" => "%s",\n    "license" => "MIT",\n    "keywords" => ["test"],\n    "dependencies" => %s,\n};\n' % (name, version, desc, deps))
            write(os.path.join(d, "src", name + ".gw"), body)
            git(d, "add", "-A"); git(d, "commit", "-qm", version)
            return d

        # ---- publish refusals
        d = library("colors", "1.0.0", 'module colors\npub func red() -> str { return "red" }\n', desc="")
        rc, out = gwpm(d, "publish", extra_env=renv)
        check("publish needs a description", rc != 0 and '"description" is empty' in out, out)
        d = library("colors", "1.0.0", 'module colors\npub func red() -> str { return "red" }\n', deps='[ { "name" => "util", "path" => "../../util" } ]', desc="ANSI colors")
        rc, out = gwpm(d, "publish", extra_env=renv)
        check("publish refuses path dependencies", rc != 0 and "path dependency" in out, out)
        d = library("colors", "1.0.0", 'module colors\npub func red() -> str { return "red" }\n', desc="ANSI colors")
        write(os.path.join(d, "src", "colors.gw"), 'module colors\npub func red() -> str { return "RED" }\n')
        rc, out = gwpm(d, "publish", extra_env=renv)
        check("publish refuses a dirty tree", rc != 0 and "uncommitted changes" in out, out)
        git(d, "checkout", "--", "src/colors.gw")
        write(os.path.join(d, "src", "colors.gw"), 'module colors\npub func red() -> str { return 1 }\n'); git(d, "commit", "-qam", "broken")
        rc, out = gwpm(d, "publish", extra_env=renv)
        check("publish verifies that the package compiles", rc != 0 and "does not compile" in out, out)
        write(os.path.join(d, "src", "colors.gw"), 'module colors\npub func red() -> str { return "red" }\n'); git(d, "commit", "-qam", "fixed")

        # ---- dry run, then the real thing
        rc, out = gwpm(d, "publish", "--dry-run", extra_env=renv)
        check("publish --dry-run shows the entry and changes nothing", rc == 0 and '"checksum" => "sha256-' in out and
              subprocess.run(["git", "-C", d, "tag"], capture_output=True, env=env).stdout.strip() == b"", out)
        rc, out = gwpm(d, "publish", extra_env=renv)
        check("publish colors 1.0.0", rc == 0 and "Published" in out and "pushed to" in out, out)
        tags = subprocess.run(["git", "--git-dir=" + os.path.join(pub, "colors.git"), "tag"], capture_output=True, env=env).stdout.decode()
        check("publish pushed the tag", "v1.0.0" in tags, tags)
        rc, out = gwpm(d, "publish", extra_env=renv)
        check("publishing the same version twice is refused", rc != 0 and "already published" in out, out)
        d = library("colors", "1.1.0", 'module colors\npub func red() -> str { return "Red" }\n', desc="ANSI colors")
        rc, out = gwpm(d, "publish", extra_env=renv)
        check("publish colors 1.1.0", rc == 0, out)
        d2 = library("paint", "0.5.0", 'module paint\nimport colors\npub func label() -> str { return "paint: $(colors::red())" }\n', deps='[ "colors@^1.0" ]', desc="paints things")
        rc, out = gwpm(d2, "publish", extra_env=renv)
        check("publish a package with a registry dependency", rc == 0, out)

        # someone else cannot take the name with another repository
        d3 = os.path.join(pub, "evil"); os.makedirs(os.path.join(d3, "src")); git(d3, "init", "-q")
        git(d3, "remote", "add", "origin", bare(os.path.join(pub, "evil.git")))
        write(os.path.join(d3, "gawin.pl"), 'my $pkg = { "name" => "colors", "version" => "9.0.0", "description" => "x", "license" => "MIT", "dependencies" => no };\n')
        write(os.path.join(d3, "src", "colors.gw"), 'module colors\npub func red() -> str { return "evil" }\n')
        git(d3, "add", "-A"); git(d3, "commit", "-qm", "x")
        rc, out = gwpm(d3, "publish", extra_env=renv)
        check("a taken name is refused for another repository", rc != 0 and "already taken" in out, out)

        # ---- search / info / registry check
        rc, out = gwpm(pub, "search", "paint", extra_env=renv)
        check("search finds a package", rc == 0 and "paint 0.5.0" in out and "paints things" in out, out)
        rc, out = gwpm(pub, "info", "colors", extra_env=renv)
        check("info lists the versions", rc == 0 and "1.1.0" in out and "1.0.0" in out, out)
        git(regsrc, "pull", "-q", "origin", "main")
        rc, out = gwpm(pub, "registry", "check", regsrc, "--deep", extra_env=renv)
        check("registry check --deep passes", rc == 0 and "2 packages, 3 versions" in out, out)

        # ---- use the registry
        gwpm(tmp, "new", "consumer"); con = os.path.join(tmp, "consumer")
        rc, out = gwpm(con, "add", "paint", extra_env=renv)
        check("add from a v2 registry", rc == 0 and '"version" => "^0.5.0"' in read(os.path.join(con, "gawin.pl")), out)
        write(os.path.join(con, "src", "main.gw"), 'import paint\nfunc main() { println(paint::label()) }\n')
        rc, out = gwpm(con, "run", extra_env=renv)
        check("run with registry packages (newest colors)", rc == 0 and "paint: Red" in out, out)
        lock = read(os.path.join(con, "gawin.lock"))
        import re
        check("lock v2 records registry sources and checksums", re.search(r'"version"\s*=> 2', lock) is not None and '"source" => "registry+' in lock and lock.count('"checksum" => "sha256-') == 2, lock)
        rc, out = gwpm(con, "verify", extra_env=renv)
        check("verify passes", rc == 0 and "Verified 2 packages" in out, out)
        rc, out = gwpm(con, "tree", extra_env=renv)
        check("tree shows registry packages", rc == 0 and "paint 0.5.0" in out and "colors 1.1.0" in out, out)
        rc, out = gwpm(con, "build", "--locked", extra_env=renv)
        check("--locked accepts an up-to-date lock", rc == 0, out)
        rc, out = gwpm(con, "build", "--offline", extra_env=renv)
        check("--offline works from the cache", rc == 0, out)
        rc, out = gwpm(con, "build", "--offline", extra_env=dict(renv, GAWIN_HOME=os.path.join(tmp, "emptyhome")))
        check("--offline with an empty cache says what is missing", rc != 0 and "offline" in out, out)

        # tampering with the cached copy is detected
        home = env["GAWIN_HOME"]
        cdir = None
        for root_, dirs, files in os.walk(os.path.join(home, "git", "checkouts")):
            if "colors.gw" in files and "colors.git" in root_ and "Red" in read(os.path.join(root_, "colors.gw")): cdir = root_
        write(os.path.join(cdir, "colors.gw"), 'module colors\npub func red() -> str { return "pwned" }\n')
        rc, out = gwpm(con, "verify", extra_env=renv)
        check("verify detects a modified cache", rc != 0 and "do not match" in out, out)
        shutil.rmtree(os.path.dirname(cdir))
        rc, out = gwpm(con, "run", extra_env=renv)
        check("a deleted cache entry is downloaded again", rc == 0 and "paint: Red" in out, out)

        # a registry checksum that does not match the download is fatal
        entry = os.path.join(regsrc, "packages", "colors.pl")
        good = read(entry)
        import re
        write(entry, re.sub(r'sha256-[0-9a-f]{64}', "sha256-" + "0" * 64, good, count=1))
        git(regsrc, "commit", "-qam", "bad checksum"); git(regsrc, "push", "-q", "origin", "HEAD:main")
        gwpm(tmp, "new", "consumer2"); con2 = os.path.join(tmp, "consumer2")
        rc, out = gwpm(con2, "add", "colors@=1.1.0", extra_env=dict(renv, GAWIN_HOME=os.path.join(tmp, "home2")))
        check("a wrong registry checksum is refused", rc != 0 and "checksum mismatch" in out, out)
        rc, out = gwpm(pub, "registry", "check", regsrc, "--deep", extra_env=renv)
        check("registry check --deep finds the wrong checksum", rc != 0 and "does not match the entry" in out, out)
        write(entry, good); git(regsrc, "commit", "-qam", "fix"); git(regsrc, "push", "-q", "origin", "HEAD:main")

        # ---- yank
        rc, out = gwpm(pub, "yank", "colors@1.1.0", extra_env=renv)
        check("yank", rc == 0 and "Yanked colors 1.1.0" in out, out)
        rc, out = gwpm(con, "run", extra_env=renv)
        check("a locked yanked version keeps working", rc == 0 and "paint: Red" in out, out)
        rc, out = gwpm(con, "update", extra_env=renv)
        check("update moves off the yanked version", rc == 0 and "colors 1.1.0 -> 1.0.0" in out, out)
        rc, out = gwpm(pub, "info", "colors", extra_env=renv)
        check("info marks yanked versions", "1.1.0  (yanked)" in out, out)
        rc, out = gwpm(pub, "yank", "colors@1.1.0", "--undo", extra_env=renv)
        check("yank --undo", rc == 0, out)
        rc, out = gwpm(con, "outdated", extra_env=renv)
        check("outdated shows the newer version", rc == 0 and "colors" in out and "1.1.0" in out, out)
        rc, out = gwpm(con, "build", "--locked", extra_env=renv)
        check("--locked passes while nothing needs to change", rc == 0, out)
        man = read(os.path.join(con, "gawin.pl"))
        write(os.path.join(con, "gawin.pl"), man.replace('"dependencies" => no', '"dependencies" => [ "colors@^1.1", "paint@^0.5" ]') if '"dependencies" => no' in man else re.sub(r'"dependencies"\s*=>\s*\[', '"dependencies" => [ "colors@^1.1",', man, count=1))
        rc, out = gwpm(con, "build", "--locked", extra_env=renv)
        check("--locked fails when gawin.lock must change", rc != 0 and "--locked" in out, out)
        write(os.path.join(con, "gawin.pl"), man)

        # ---- backtracking: the newest "shape" needs colors ^2, which conflicts with the root; shape 1.0.0 fits
        d = library("shape", "1.0.0", 'module shape\nimport colors\npub func s() -> str { return "s1 $(colors::red())" }\n', deps='[ "colors@^1.0" ]', desc="shapes")
        gwpm(d, "publish", extra_env=renv)
        d = library("colors", "2.0.0", 'module colors\npub func red() -> str { return "RED2" }\n', desc="ANSI colors")
        gwpm(d, "publish", extra_env=renv)
        d = library("shape", "2.0.0", 'module shape\nimport colors\npub func s() -> str { return "s2 $(colors::red())" }\n', deps='[ "colors@^2.0" ]', desc="shapes")
        rc, out = gwpm(d, "publish", extra_env=renv)
        check("publish shape 2.0.0", rc == 0, out)
        gwpm(tmp, "new", "bt"); bt = os.path.join(tmp, "bt")
        write(os.path.join(bt, "gawin.pl"), 'my $pkg = { "name" => "bt", "version" => "0.1.0", "dependencies" => [ "shape@*", "colors@^1.0" ] };\n')
        write(os.path.join(bt, "src", "main.gw"), 'import shape\nfunc main() { println(shape::s()) }\n')
        rc, out = gwpm(bt, "run", extra_env=renv)
        check("resolution backtracks to an older version that fits", rc == 0 and "s1 Red" in out, out)
        write(os.path.join(bt, "gawin.pl"), 'my $pkg = { "name" => "bt", "version" => "0.1.0", "dependencies" => [ "shape@^2", "colors@^1.0" ] };\n')
        rc, out = gwpm(bt, "install", extra_env=renv)
        check("an impossible combination names both requirements", rc != 0 and 'no version of "colors"' in out and "bt requires ^1.0" in out and "shape 2.0.0 requires ^2.0" in out, out)

        # ---- an old single-file registry can be upgraded
        old = os.path.join(pub, "oldreg"); write(os.path.join(old, "index.pl"), 'my $index = { "strutil" => { "git" => "%s", "description" => "s" } };\n' % su)
        rc, out = gwpm(pub, "registry", "upgrade", old)
        check("registry upgrade", rc == 0 and os.path.exists(os.path.join(old, "packages", "strutil.pl")), out)
        rc, out = gwpm(app3, "update", extra_env={"GAWIN_REGISTRY": old})
        check("an upgraded registry entry without versions uses the git tags", rc == 0, out)

        # ---- several gwpm at once share the cache safely
        procs = []
        for k in range(4):
            e = dict(env, **renv, GAWIN_HOME=os.path.join(tmp, "sharedhome"))
            dk = os.path.join(tmp, "par%d" % k); shutil.copytree(con, dk, ignore=shutil.ignore_patterns("target", "gawin.lock"))
            procs.append(subprocess.Popen([gw, "build"], cwd=dk, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT))
        outs = [p.communicate(timeout=300)[0].decode() for p in procs]
        check("parallel gwpm runs share the cache", all(p.returncode == 0 for p in procs), "\n---\n".join(outs))

        # ---- hostile values never reach a shell
        weird = os.path.join(tmp, "we ird $(touch PWNED) 'q'"); os.makedirs(weird)
        rc, out = gwpm(weird, "new", "wapp")
        rc, out = gwpm(os.path.join(weird, "wapp"), "run")
        check("paths with spaces, quotes and $(...) work", rc == 0 and "Hello from wapp!" in out and not os.path.exists(os.path.join(weird, "wapp", "PWNED")), out)
        write(os.path.join(bad, "gawin.pl"), 'my $pkg = { "name" => "x", "version" => "0.1.0", "dependencies" => [ { "name" => "y", "git" => "--upload-pack=touch /tmp/x" } ] };\n')
        rc, out = gwpm(bad, "build")
        check("a git URL that looks like an option is refused", rc != 0 and "starts with '-'" in out, out)
        write(os.path.join(bad, "gawin.pl"), 'my $pkg = { "name" => "x", "version" => "0.1.0", "dependencies" => [ { "name" => "y", "git" => "ext::sh -c touch% /tmp/x" } ] };\n')
        rc, out = gwpm(bad, "build")
        check("the ext:: transport is refused", rc != 0 and "ext::" in out, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{'all gwpm tests passed' if not failures else str(len(failures)) + ' gwpm test(s) failed'}")
    sys.exit(1 if failures else 0)

if __name__ == "__main__":
    main()
