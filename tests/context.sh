#!/usr/bin/env bash
# End-to-end tests of `bci refs --context` and `--limit`. Usage: tests/context.sh /path/to/bci
set -u
BCI=${1:?usage: context.sh BCI_BINARY}
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
fails=0
ok()   { echo "ok   $1"; }
bad()  { echo "FAIL $1"; fails=$((fails + 1)); }
same() { # got want label
  if [ "$1" = "$2" ]; then ok "$3"; else bad "$3"; printf -- '--- got\n%s\n--- want\n%s\n' "$1" "$2"; fi
}

mkdir -p "$T/r/src"
printf 'def target():\n    pass\n\nclass Box:\n    def use(self):\n        return target()\n\ntarget()\n' > "$T/r/src/a.py"
printf 'export const go = () => {\r\n  run(() => target());\r\n};\r\ntarget()' > "$T/r/src/b.ts"
"$BCI" index "$T/r" > /dev/null

# 1. plain output is unchanged; --context adds the enclosing name and the trimmed source line
same "$("$BCI" refs target "$T/r")" "src/a.py:1
src/a.py:6
src/a.py:8
src/b.ts:2
src/b.ts:4" "plain refs output"
want='src/a.py:1: in (definition) | def target():
src/a.py:6: in Box.use | return target()
src/a.py:8: in (top level) | target()
src/b.ts:2: in go | run(() => target());
src/b.ts:4: in (top level) | target()'
same "$("$BCI" refs target "$T/r" --context)" "$want" "refs --context (LF, CRLF, no final newline)"
same "$("$BCI" refs --context target "$T/r" --fresh)" "$want" "flags in any position, with --fresh"

# 2. a file edited after indexing is described as it is now
printf 'def other():\n    x = 1\n    target()\n' > "$T/r/src/a.py"
same "$("$BCI" refs target "$T/r" --context | head -1)" "src/a.py:3: in other | target()" "stale file re-read"

# 3. a file whose brackets do not balance yields ?, never a guess
printf 'function f() {\n  target()\n' > "$T/r/src/c.js"
same "$("$BCI" refs target "$T/r" --context --fresh | grep c.js)" "src/c.js:2: in ? | target()" "unbalanced file gives ?"
rm "$T/r/src/c.js"

# 4. source lines are cut at 160 characters (not bytes)
{ printf 'long = "'; for i in $(seq 1 200); do printf '\303\251'; done; printf '"\n'; } > "$T/r/src/l.py"
line=$("$BCI" refs long "$T/r" --context --fresh | sed 's/^.*| //')
want='long = "'; for i in $(seq 1 151); do want="$want$(printf '\303\251')"; done
same "$line" "${want}…" "source line cut at 160 characters, the cut marked"
# ... around the hit when that is further to the right
{ printf 'x = ['; for i in $(seq 1 200); do printf 'aa, '; done; printf 'faraway, '; for i in $(seq 1 200); do printf 'bb, '; done; printf ']\n'; } > "$T/r/src/l.py"
line=$("$BCI" refs faraway "$T/r" --context --fresh)
case "$line" in "src/l.py:1: in (top level) | …"*" aa, faraway, bb, "*"…") ok "the excerpt shows the hit";; *) bad "the excerpt shows the hit: $line";; esac
# 158 characters and two three-byte marks
same "$(printf '%s' "${line#*| }" | wc -c | tr -d ' ')" 164 "excerpt around the hit is 160 characters"

# 5. cap: 200 by default, --limit N, --limit 0; the note is the last stdout line
{ echo 'def f():'; for i in $(seq 1 150); do echo '    many()'; done; } > "$T/r/src/m1.py"
cp "$T/r/src/m1.py" "$T/r/src/m2.py"; cp "$T/r/src/m1.py" "$T/r/src/m3.py"
"$BCI" index "$T/r" > /dev/null
note() { echo "... bci: $1 more hits not shown ($2 files); pass --limit N to see more (--limit 0 = all), or search a more specific name"; }
out=$("$BCI" refs many "$T/r" --context 2> "$T/err")
same "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" 201 "default cap prints 200 hits and a note"
same "$(printf '%s\n' "$out" | tail -1)" "$(note 250 2)" "note text"
[ -s "$T/err" ] && bad "note must not go to stderr" || ok "nothing on stderr"
out=$("$BCI" refs many "$T/r" --context --limit 3)
same "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" 4 "--limit 3 line count"
same "$(printf '%s\n' "$out" | tail -1)" "$(note 447 3)" "--limit 3 note"
out=$("$BCI" refs many "$T/r" --context --limit 0)
same "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" 450 "--limit 0 prints everything"
printf '%s\n' "$out" | grep -q '^\.\.\. ' && bad "--limit 0 must not print a note" || ok "--limit 0 has no note"
out=$("$BCI" refs many "$T/r" --context --limit 450); rc=$?
same "$rc" 0 "a limit equal to the hit count exits 0"
same "$(printf '%s\n' "$out" | grep -c '^src/m[123]\.py:[0-9]*: in f | many()$')" 450 "a limit equal to the hit count prints every hit"
same "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" 450 "a limit equal to the hit count has no note"
same "$("$BCI" refs many "$T/r" | wc -l | tr -d ' ')" 450 "plain refs is not capped"

# 6. absurd nesting gives ?, not a crash
{ printf 'function g() { deep() }\nconst f = '; awk 'BEGIN { for (i = 0; i < 100000; i++) printf "a=>" }'; printf 'deep\n'; } > "$T/r/src/d.js"
"$BCI" index "$T/r" > /dev/null
out=$("$BCI" refs deep "$T/r" --context); rc=$?
same "$rc" 0 "100,000 nested arrow functions: exit status"
case "$out" in "src/d.js:1: in g | function g() { deep() }
src/d.js:2: in ? | …"*"a=>a=>deep") ok "100,000 nested arrow functions: output";; *) bad "100,000 nested arrow functions: $(printf '%s' "$out" | cut -c1-300)";; esac
same "$("$BCI" refs deep "$T/r")" "src/d.js:1
src/d.js:2" "100,000 nested arrow functions: plain output"

# 7. bad usage exits 2 with nothing on stdout
for args in "refs many $T/r --context --limit" "refs many $T/r --context --limit x" "refs many $T/r --limit 5" "find many $T/r --context"; do
  out=$("$BCI" $args 2> /dev/null); rc=$?
  [ $rc -eq 2 ] && [ -z "$out" ] && ok "refused: ${args%% *} ${args#*"$T/r" }" || bad "accepted: $args (rc=$rc)"
done

echo "failures: $fails"
[ $fails -eq 0 ]
