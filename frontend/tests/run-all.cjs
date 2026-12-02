const fs = require("node:fs");
const path = require("node:path");
const { spawnSync } = require("node:child_process");
const ts = require("typescript");

const root = path.resolve(__dirname, "..");
const source = path.join(root, "src");
const output = fs.mkdtempSync(path.join(root, ".test-build-"));

try {
  fs.writeFileSync(
    path.join(output, "package.json"),
    JSON.stringify({ type: "commonjs" }),
  );

  for (const file of fs.readdirSync(source)) {
    const input = path.join(source, file);

    if (file.endsWith(".ts") && !file.endsWith(".d.ts")) {
      const result = ts.transpileModule(fs.readFileSync(input, "utf8"), {
        fileName: input,
        compilerOptions: {
          module: ts.ModuleKind.CommonJS,
          target: ts.ScriptTarget.ES2022,
          esModuleInterop: true,
        },
      });

      fs.writeFileSync(
        path.join(output, file.replace(/\.ts$/, ".js")),
        result.outputText,
      );
    } else if (file.endsWith(".json")) {
      fs.copyFileSync(input, path.join(output, file));
    }
  }

  const tests = fs
    .readdirSync(__dirname)
    .filter((file) => file.endsWith(".cjs") && file !== "run-all.cjs")
    .sort();

  let passed = 0;

  for (const test of tests) {
    console.log(`\nRunning ${test}`);

    const result = spawnSync(
      process.execPath,
      [path.join(__dirname, test), output],
      { cwd: root, stdio: "inherit" },
    );

    if (result.status === 0) {
      passed++;
    } else {
      process.exitCode = 1;
      console.error(`FAILED: ${test}`);
    }
  }

  console.log(`\nFrontend test suites: ${passed}/${tests.length} passed`);

  if (passed === tests.length) {
    console.log("ALL FRONTEND TESTS PASSED");
  }
} finally {
  fs.rmSync(output, { recursive: true, force: true });
}
