// Ground truth for TS/JS definitions from the TypeScript compiler API.
// Usage: node ts_truth.cjs TYPESCRIPT_LIB REPO_DIR SUBDIR  -> TSV file,line,name,bucket
const ts = require(process.argv[2]), fs = require("fs"), path = require("path");
const [repo, sub] = [process.argv[3], process.argv[4] || "."];
const out = [];
function walk(d) {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    if (e.name.startsWith(".") || ["node_modules", "dist", "vendor", "target", "__pycache__"].includes(e.name)) continue;
    const p = path.join(d, e.name);
    if (e.isDirectory()) walk(p);
    else if (/\.(ts|tsx|js|jsx|mjs|cjs|mts)$/.test(e.name)) one(p);
  }
}
function one(p) {
  const text = fs.readFileSync(p, "utf8");
  const sf = ts.createSourceFile(p, text, ts.ScriptTarget.Latest, true, p.endsWith("x") ? ts.ScriptKind.TSX : undefined);
  const rel = path.relative(repo, p);
  const add = (n, name, b) => { if (!name || name.length < 2) return; const { line } = sf.getLineAndCharacterOfPosition(name.getStart(sf)); out.push(`${rel}\t${line + 1}\t${name.text}\t${b}`); };
  const isFn = (i) => i && (ts.isArrowFunction(i) || ts.isFunctionExpression(i));
  (function v(n, top) {
    if (ts.isFunctionDeclaration(n) && n.name) add(n, n.name, "func");
    else if (ts.isMethodDeclaration(n) || ts.isMethodSignature(n) || ts.isGetAccessor(n) || ts.isSetAccessor(n)) { if (ts.isIdentifier(n.name)) add(n, n.name, "func"); }
    else if (ts.isConstructorDeclaration(n)) { out.push(`${rel}\t${sf.getLineAndCharacterOfPosition(n.getStart(sf)).line + 1}\tconstructor\tfunc`); }
    else if (ts.isTypeAliasDeclaration(n)) { if (n.name && top) add(n, n.name, "type"); } // function-local type aliases are intentionally not indexed
    else if (ts.isClassDeclaration(n) || ts.isInterfaceDeclaration(n) || ts.isEnumDeclaration(n)) { if (n.name) add(n, n.name, "type"); }
    else if (ts.isModuleDeclaration(n) && ts.isIdentifier(n.name)) add(n, n.name, "type");
    else if (ts.isVariableDeclaration(n) && ts.isIdentifier(n.name)) { if (isFn(n.initializer)) add(n, n.name, "func"); else if (top) add(n, n.name, "const"); }
    else if (ts.isPropertyDeclaration(n) && ts.isIdentifier(n.name) && isFn(n.initializer)) add(n, n.name, "func");
    // object-literal property functions (mocks, option bags) are intentionally excluded
    else if (ts.isShorthandPropertyAssignment(n)) {}
    const nt = top && (ts.isSourceFile(n) || ts.isModuleBlock(n) || ts.isVariableStatement(n) || ts.isVariableDeclarationList(n) || ts.isModuleDeclaration(n));
    ts.forEachChild(n, (c) => v(c, nt));
  })(sf, true);
}
walk(path.join(repo, sub));
process.stdout.write(out.join("\n") + "\n");
