#!/usr/bin/env node
// Runs the bundled Python package (python -m epsimo) with the first Python 3.8+ found.
// EPSIMO_PYTHON overrides the search (a path or command name).
const { spawn, spawnSync } = require("child_process");
const path = require("path");
const epsimoDir = path.join(__dirname, "..");
const args = process.argv.slice(2);

// On Windows, `python3` is often the Microsoft Store stub, so try the py launcher and python first.
const candidates = process.env.EPSIMO_PYTHON
  ? [[process.env.EPSIMO_PYTHON]]
  : process.platform === "win32"
    ? [["py", "-3"], ["python"], ["python3"]]
    : [["python3"], ["python"]];

const CHECK = "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)";

function findPython() {
  for (const [cmd, ...pre] of candidates) {
    const probe = spawnSync(cmd, [...pre, "-c", CHECK], { stdio: "ignore", windowsHide: true });
    if (!probe.error && probe.status === 0) return [cmd, pre];
  }
  return null;
}

const python = findPython();
if (!python) {
  console.error(
    "Error: Python 3.8 or later is required but was not found (tried: " +
      candidates.map((c) => c.join(" ")).join(", ") +
      ").\nInstall it from https://www.python.org/downloads/ or set EPSIMO_PYTHON to the interpreter path." +
      (process.platform === "win32"
        ? "\nOn Windows, `python3` is often the Microsoft Store stub; install Python from python.org with the py launcher."
        : "")
  );
  process.exit(1);
}

const [cmd, pre] = python;

// The npm package does not install the Python dependencies.
const deps = spawnSync(cmd, [...pre, "-c", "import requests, yaml"], { stdio: "ignore", windowsHide: true });
if (deps.status !== 0) {
  const shown = [cmd.includes(" ") ? `"${cmd}"` : cmd, ...pre].join(" ");
  console.error(
    `Error: epsimo needs the Python packages requests and pyyaml, which are not installed for ${shown}.\n` +
      `Install them with:\n  ${shown} -m pip install "requests>=2.28.0" "pyyaml>=6.0"`
  );
  process.exit(1);
}
const child = spawn(cmd, [...pre, "-m", "epsimo", ...args], {
  stdio: "inherit",
  env: { ...process.env, PYTHONPATH: epsimoDir },
});
child.on("close", (code) => process.exit(code === null ? 1 : code));
child.on("error", (err) => {
  console.error(`Error: could not run ${cmd}: ${err.message}`);
  process.exit(1);
});
