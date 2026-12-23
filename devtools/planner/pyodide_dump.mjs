/* Run a Python program from stdin in the site's own Pyodide, under Node.

   plan_fingerprints --pyodide uses it to build the plans in the runtime the
   athlete's browser runs: the version and packages pinned in
   web/worker/py_worker.js, from the copy `make site` staged into .pyodide/.
   The program's stdout is this process's stdout. */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const worker = fs.readFileSync(path.join(repo, 'web/worker/py_worker.js'), 'utf8');
const version = worker.match(/pyodide\/v(\d+\.\d+\.\d+)\//)[1];
const packages = worker.match(/const PACKAGES = \[([^\]]*)\]/)[1].match(/[\w-]+/g);
const runtime = path.join(repo, '.pyodide', version);
if (!fs.existsSync(path.join(runtime, 'pyodide.mjs'))) {
  console.error(`Pyodide ${version} is not staged in .pyodide/; run \`make site\` once.`);
  process.exit(2);
}

const { loadPyodide } = await import(pathToFileURL(path.join(runtime, 'pyodide.mjs')).href);
const pyodide = await loadPyodide({
  indexURL: runtime + path.sep,
  env: { PLAN_FP_ONLY: process.env.PLAN_FP_ONLY ?? '' },
});
await pyodide.loadPackage(packages, { messageCallback: () => {} });
pyodide.FS.mkdirTree('/repo');
pyodide.FS.mount(pyodide.FS.filesystems.NODEFS, { root: repo }, '/repo');
pyodide.globals.set('program', fs.readFileSync(0, 'utf8'));
const out = pyodide.runPython(`
import contextlib, io, os, sys
sys.dont_write_bytecode = True
os.chdir("/repo")
sys.path.insert(0, "/repo")
with contextlib.redirect_stdout(io.StringIO()) as out:
    exec(compile(program, "<plan dump>", "exec"), {"__name__": "__main__"})
out.getvalue()
`);
process.stdout.write(out);
