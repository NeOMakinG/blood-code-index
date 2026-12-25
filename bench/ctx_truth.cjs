// Enclosing-definition ground truth for TS/JS from the TypeScript compiler API (used by ctx_check.py).
// With HERMES_LIB (the hermes-parser package), files TypeScript cannot parse are read as Flow instead.
// Usage: node ctx_truth.cjs TYPESCRIPT_LIB [HERMES_LIB] <{"abs/file": [[line, name], ...]} > {"abs/file": {bad, labels}}
// `labels` has, per query, the distinct labels of the identifier's occurrences on that line. `bad` is
// true when TypeScript reports syntax errors (Flow-only syntax), so its tree is a guess.
const ts = require(process.argv[2]), fs = require("fs");
// Decorators and parameter defaults are evaluated outside the function or class they belong to.
const isAs = (i) => ts.isAsExpression(i) || (ts.isSatisfiesExpression && ts.isSatisfiesExpression(i)) || ts.isParenthesizedExpression(i) || ts.isNonNullExpression(i) || ts.isTypeAssertionExpression(i);
// The function an initializer is: itself, or behind `(...)`, `as T`, `!`, `<T>` or `.bind(...)`; not the
// result of a call.
function fnOf(i) {
  const bare = (e) => { while (e && isAs(e)) e = e.expression; return e; };
  const isFunction = (e) => ts.isArrowFunction(e) || ts.isFunctionExpression(e);
  i = bare(i);
  if (i && ts.isCallExpression(i) && ts.isPropertyAccessExpression(i.expression) && i.expression.name.text === "bind" && isFunction(bare(i.expression.expression))) i = bare(i.expression.expression);
  return i && isFunction(i) ? i : null;
}
const isFn = (i) => fnOf(i) !== null;
// The nameless class an initializer is: itself, or behind `(...)`, `as T`, `!` or `<T>`.
function classOf(i) {
  while (i && isAs(i)) i = i.expression;
  return i && ts.isClassExpression(i) && !i.name ? i : null;
}
// The variable that a nameless class is the value of, or null.
function classVar(c) {
  let p = c.parent;
  while (p && isAs(p)) p = p.parent;
  return p && ts.isVariableDeclaration(p) && classOf(p.initializer) === c ? p : null;
}
const ident = (n) => n && (ts.isIdentifier(n) || ts.isPrivateIdentifier(n)) ? n.text.replace(/^#/, "") : null;

// `declare global {...}` defines nothing: code directly in it is at the top level.
const isGlobal = (n) => (n.flags & ts.NodeFlags.GlobalAugmentation) !== 0;

// Name of a definition that can enclose code, or null.
function named(n) {
  if ((ts.isFunctionDeclaration(n) || ts.isFunctionExpression(n)) && n.body) return ident(n.name);
  if (ts.isClassLike(n) || ts.isInterfaceDeclaration(n) || ts.isEnumDeclaration(n)) return ident(n.name);
  if (ts.isModuleDeclaration(n) && n.body) return isGlobal(n) ? null : ident(n.name);
  if ((ts.isMethodDeclaration(n) || ts.isAccessor(n)) && n.body) return ident(n.name);
  if (ts.isConstructorDeclaration(n) && n.body) return "constructor";
  if (ts.isVariableDeclaration(n) && (isFn(n.initializer) || classOf(n.initializer))) return ident(n.name);
  if (ts.isPropertyDeclaration(n) && isFn(n.initializer)) return ident(n.name);
  return null;
}
const isMember = (n) => ts.isMethodDeclaration(n) || ts.isAccessor(n) || ts.isConstructorDeclaration(n) || ts.isPropertyDeclaration(n);

function label(n) {
  const name = named(n);
  if (isMember(n) && ts.isClassLike(n.parent)) {
    const c = n.parent, cn = ident(c.name) || (classVar(c) ? ident(classVar(c).name) : null);
    if (cn) return cn + "." + name;
  }
  return name;
}

// `id` is the name of a definition (with or without a body).
function isDefName(id) {
  const p = id.parent;
  if (!p || p.name !== id) return false;
  if (named(p) !== null || ts.isTypeAliasDeclaration(p) || ts.isMethodSignature(p) || ts.isMethodDeclaration(p) || ts.isAccessor(p) || ts.isFunctionDeclaration(p) || (ts.isModuleDeclaration(p) && !isGlobal(p))) return true;
  if (!ts.isVariableDeclaration(p)) return false;
  const q = p.parent.parent;       // VariableStatement of a top-level (or unindented) variable
  const sf = p.getSourceFile();
  if (sf.getLineAndCharacterOfPosition(p.parent.getStart(sf)).character === 0) return true;
  return ts.isVariableStatement(q) && (ts.isSourceFile(q.parent) || ts.isModuleBlock(q.parent));
}

// The same labels from hermes-parser, which understands Flow; null when it cannot parse the file.
const FN = /^(FunctionExpression|ArrowFunctionExpression)$/;
function flowFn(i) {
  while (i && /^(As|Satisfies|AsConst)Expression$/.test(i.type)) i = i.expression;
  if (i && i.type === "CallExpression" && i.callee.type === "MemberExpression" && i.callee.property.name === "bind" && FN.test(i.callee.object.type)) i = i.callee.object;
  return i && FN.test(i.type) ? i : null;
}
function flowClass(i) {
  while (i && /^(As|Satisfies|AsConst)Expression$/.test(i.type)) i = i.expression;
  return i && i.type === "ClassExpression" && !i.id ? i : null;
}
function flowLabels(text, queries) {
  let root;
  try { root = require(process.argv[3]).parse(text, { flow: "all", sourceType: "module" }); } catch { return null; }
  const starts = [0];
  for (let i = 0; i < text.length; i++) if (text[i] === "\n") starts.push(i + 1);
  const lineOf = (o) => { let a = 0, b = starts.length; while (b - a > 1) { const m = (a + b) >> 1; if (starts[m] <= o) a = m; else b = m; } return a + 1; };
  const at = new Map(), defs = new Set();
  const keyName = (n) => !n.computed && n.key && (n.key.type === "Identifier" || n.key.type === "PrivateIdentifier") ? n.key : null;
  // [label, name node] when `n` encloses code under a name; also records names without a body
  function scope(n, parent, cls, top) {
    switch (n.type) {
      case "FunctionDeclaration": case "FunctionExpression": case "ComponentDeclaration": case "HookDeclaration":
      case "ClassDeclaration": case "ClassExpression": case "InterfaceDeclaration": case "DeclareInterface": case "EnumDeclaration": case "DeclareClass":
        return n.id ? [n.id.name, n.id] : null;
      case "MethodDefinition": { const k = keyName(n); return k && [(cls ? cls + "." : "") + k.name, k]; }
      case "PropertyDefinition": { const k = keyName(n); return k && flowFn(n.value) ? [(cls ? cls + "." : "") + k.name, k] : null; }
      case "Property": { const k = keyName(n); return k && (n.method || n.kind !== "init") && n.value.type === "FunctionExpression" ? [k.name, k] : null; }
      case "VariableDeclarator":
        if (n.id.type !== "Identifier") return null;
        if (flowClass(n.init)) classNames.set(flowClass(n.init), n.id.name);
        if (flowFn(n.init) || flowClass(n.init)) return [n.id.name, n.id];
        if (top || parent.range[0] === 0 || text[parent.range[0] - 1] === "\n") defs.add(n.id.range[0]);
        return null;
      case "TypeAlias": case "OpaqueType": case "DeclareTypeAlias": case "DeclareOpaqueType": case "DeclareFunction": case "DeclareVariable": case "DeclareComponent": case "DeclareHook":
        if (n.id) defs.add(n.id.range[0]);
        return null;
      case "ObjectTypeProperty":
        if ((n.method || n.kind === "get" || n.kind === "set") && n.key.type === "Identifier") defs.add(n.key.range[0]);
        return null;
    }
    return null;
  }
  const classNames = new Map();    // nameless class node -> the variable it is assigned to
  const outside = new Map();       // function node -> label around the definition it is the body of
  const inside = new Map();        // function node -> name of the variable or field that is this function
  // `hole`: label for default values while inside a parameter list, else null
  (function v(n, label, cls, depth, parent, hole) {
    const around = outside.get(n) || label, before = label;
    label = inside.get(n) || label;
    if (/^(Identifier|JSXIdentifier|PrivateIdentifier)$/.test(n.type)) {
      const k = lineOf(n.range[0]) + ":" + n.name;
      if (!at.has(k)) at.set(k, []);
      at.get(k).push([n.range[0], label]);
    }
    const sc = scope(n, parent, cls, depth <= 2 || (depth === 3 && parent.type === "VariableDeclaration"));
    if (sc) {
      const f = flowFn(n.type === "VariableDeclarator" ? n.init : n.value);
      if (f) { outside.set(f, label); inside.set(f, sc[0]); }
      label = sc[0];
      defs.add(sc[1].range[0]);
    }
    if (/^Class|^DeclareClass|^InterfaceD/.test(n.type) && n.type !== "ClassBody") cls = n.id ? n.id.name : classNames.get(n) || null;
    for (const key of Object.keys(n)) {
      if (key === "parent" || key === "loc" || key === "range") continue;
      for (const c of Array.isArray(n[key]) ? n[key] : [n[key]]) if (c && typeof c.type === "string" && c.range) {
        if (key === "decorators") v(c, around, cls, depth + 1, n, null);
        else if (key === "params") v(c, label, cls, depth + 1, n, around);
        else if (sc && (key === "init" || key === "value") && inside.has(flowFn(c))) v(c, before, cls, depth + 1, n, null);
        else if (hole !== null && n.type === "AssignmentPattern" && key === "right") v(c, hole, cls, depth + 1, n, null);
        else v(c, label, cls, depth + 1, n, key === "body" ? null : hole);
      }
    }
  })(root, "(top level)", null, 0, null, null);
  return queries.map(([line, name]) => {
    const f = at.get(line + ":" + name) || [];
    return f.some(([o]) => defs.has(o)) ? ["(definition)"] : [...new Set(f.map((q) => q[1]))];
  });
}

const out = {}, queries = JSON.parse(fs.readFileSync(0, "utf8"));
for (const file of Object.keys(queries)) {
  const text = fs.readFileSync(file, "utf8");
  const kind = /\.[mc]?ts$/.test(file) ? ts.ScriptKind.TS : ts.ScriptKind.TSX;
  let sf;
  try {
    sf = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true, /x$|js$/.test(file) ? ts.ScriptKind.TSX : kind);
  } catch {      // the compiler's own assertions fail on some malformed files
    out[file] = { bad: true, labels: queries[file].map(() => []) };
    continue;
  }
  if (sf.parseDiagnostics.length > 0 && process.argv[3] && !/\.[mc]?tsx?$/.test(file)) {
    const labels = flowLabels(text, queries[file]);
    if (labels) { out[file] = { bad: false, labels }; continue; }
  }
  const at = new Map();
  (function v(n) {
    if (ts.isIdentifier(n) || ts.isPrivateIdentifier(n)) {
      const k = sf.getLineAndCharacterOfPosition(n.getStart(sf)).line + 1 + ":" + n.text.replace(/^#/, "");
      if (!at.has(k)) at.set(k, []);
      at.get(k).push(n);
    }
    ts.forEachChild(n, v);
  })(sf);
  const labels = queries[file].map(([line, name]) => {
    const found = at.get(line + ":" + name) || [];
    if (found.some(isDefName)) return ["(definition)"];
    return [...new Set(found.map((id) => {
      let hole = false, skip = null;      // `skip`: the definition whose name the function left behind has
      for (let c = id, n = id.parent; n; c = n, n = n.parent) {
        if (ts.isDecorator(c)) {
          // a parameter's decorator is outside the method, any other outside what it decorates
          if (ts.isParameter(n)) hole = true; else skip = n;
        }
        if ((ts.isParameter(n) || ts.isBindingElement(n)) && n.initializer === c) {
          let p = n;
          while (ts.isBindingElement(p)) p = p.parent.parent;
          if (ts.isParameter(p)) hole = true;
        }
        // in `const f = function () {}.bind(x)`, `x` is outside the function that `f` names
        // (and the `T` of `const C = class {} as T` is outside the class)
        const value = (ts.isVariableDeclaration(n) || ts.isPropertyDeclaration(n)) && n.initializer === c ? fnOf(c) || classOf(c) : null;
        if (value && !(value.pos <= id.pos && id.end <= value.end)) skip = n;
        if (hole && ts.isFunctionLike(n)) {
          hole = false;
          skip = n;
          for (let p = n.parent; p && (isAs(p) || ts.isCallExpression(p) || ts.isPropertyAccessExpression(p) || ts.isVariableDeclaration(p) || ts.isPropertyDeclaration(p)); p = p.parent)
            if (p.initializer && fnOf(p.initializer) === n) skip = p;
          n = skip;
          continue;
        }
        if (n !== skip && named(n) !== null) return label(n);
      }
      return "(top level)";
    }))];
  });
  out[file] = { bad: sf.parseDiagnostics.length > 0, labels };
}
process.stdout.write(JSON.stringify(out));
