#!/usr/bin/env bash
# Crash-safety tests for the on-disk index. Usage: tests/crash.sh /path/to/bci
# The index must rebuild or refuse; it must never answer from damaged data.
set -u
BCI=${1:?usage: crash.sh BCI_BINARY}
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
fails=0
fsize()    { wc -c < "$1" | tr -d ' '; }                       # portable (no GNU stat)
trunc_to() {  # portable `truncate -s`: keep the first $2 bytes of file $1
  local tmp="$1.tt"; cp "$1" "$tmp"
  if [ "$2" -eq 0 ]; then : > "$1"; else head -c "$2" "$tmp" > "$1"; fi
  rm -f "$tmp"
}
ok()   { echo "ok   $1"; }
bad()  { echo "FAIL $1"; fails=$((fails + 1)); }

fresh() {
  rm -rf "$T/r"; mkdir -p "$T/r/src"
  printf 'fn alpha() {}\nfn beta() { alpha() }\n' > "$T/r/src/a.rs"
  printf 'def gamma():\n    pass\n' > "$T/r/src/b.py"
  # filler so a one-line delta stays small relative to the base (otherwise every update compacts)
  for i in $(seq 1 3000); do echo "fn filler_$i() { filler_$((i + 1))() }"; done > "$T/r/src/big.rs"
  "$BCI" index "$T/r" > /dev/null
}

expect_find() { # name expected_line_count label
  local n rc o; o=$("$BCI" find "$1" "$T/r" 2>/dev/null); rc=$?
  if [ -z "$o" ]; then n=0; else n=$(printf '%s\n' "$o" | wc -l | tr -d " "); fi
  [ "$n" = "$2" ] && [ "$rc" = "0" ] && ok "$3" || bad "$3 (got $n lines rc=$rc, want $2 lines rc=0)"
}

expect_refuse() { # label: query must fail with non-zero and print nothing on stdout
  # a refusal is exit status exactly 1 (a trap or signal would be >= 100) with an explanation on stderr
  local out rc err; out=$("$BCI" find alpha "$T/r" 2>"$T/err"); rc=$?; err=$(cat "$T/err")
  if [ $rc -eq 1 ] && [ -z "$out" ] && [ -n "$err" ]; then ok "$1 refused"; else bad "$1 not cleanly refused (rc=$rc out=$out err=$err)"; fi
}

# 1. truncated base: refuse, then rebuild
fresh
sz=$(fsize "$T/r/.bci/base.bin")
head -c $((sz / 2)) "$T/r/.bci/base.bin" > "$T/r/.bci/x" && mv "$T/r/.bci/x" "$T/r/.bci/base.bin"
expect_refuse "truncated base"
"$BCI" index "$T/r" | grep -q "mode=full" && ok "truncated base rebuilt" || bad "truncated base not rebuilt"
expect_find alpha 1 "after rebuild find works"

# 2. every truncation length of a small base is refused (never answered)
fresh
cp "$T/r/.bci/base.bin" "$T/full.bin"
sz=$(fsize "$T/full.bin")
step=1; [ "$sz" -gt 400 ] && step=$((sz / 200))
cnt=0; badc=0
for ((n = 0; n < sz; n += step)); do
  cp "$T/full.bin" "$T/r/.bci/base.bin"; trunc_to "$T/r/.bci/base.bin" "$n"
  out=$("$BCI" find alpha "$T/r" 2>/dev/null); rc=$?
  cnt=$((cnt + 1))
  if [ $rc -eq 0 ] || [ -n "$out" ]; then badc=$((badc + 1)); fi
done
[ $badc -eq 0 ] && ok "all $cnt truncations refused" || bad "$badc of $cnt truncations answered"

# 3. old-format file (BCI1 magic) refuse + rebuild
fresh
printf 'BCI1\000\000\000\000garbage-old-format-file-contents-0123456789' > "$T/r/.bci/base.bin"
expect_refuse "old format"
"$BCI" index "$T/r" | grep -q "mode=full" && ok "old format rebuilt" || bad "old format not rebuilt"

# 4. garbage / empty base
fresh
: > "$T/r/.bci/base.bin"
expect_refuse "empty base"
"$BCI" index "$T/r" > /dev/null
head -c 4096 /dev/urandom > "$T/r/.bci/base.bin"
expect_refuse "random base"
"$BCI" index "$T/r" > /dev/null
expect_find alpha 1 "rebuilt after random base"

# 5. delta gap and corrupt delta
fresh
echo 'fn delta_one() {}' >> "$T/r/src/a.rs"; "$BCI" index "$T/r" src/a.rs > /dev/null
echo 'fn delta_two() {}' >> "$T/r/src/a.rs"; "$BCI" index "$T/r" src/a.rs > /dev/null
expect_find delta_two 1 "two deltas visible"
[ -f "$T/r/.bci/delta-2.bin" ] && [ -f "$T/r/.bci/delta-3.bin" ] && ok "deltas on disk" || bad "expected delta-2 and delta-3"
mv "$T/r/.bci/delta-2.bin" "$T/delta2.saved"
echo 'fn delta_three() {}' >> "$T/r/src/a.rs"
# gap: delta-3 absent, delta-2 removed -> still consistent (only delta-1 left); fake a gap instead
cp "$T/delta2.saved" "$T/r/.bci/delta-3.bin"
expect_refuse "delta gap"
"$BCI" index "$T/r" > /dev/null
expect_find delta_three 1 "rebuilt after gap"
fresh
echo 'fn d1() {}' >> "$T/r/src/a.rs"; "$BCI" index "$T/r" src/a.rs > /dev/null
head -c 20 "$T/r/.bci/delta-2.bin" > "$T/r/.bci/delta-2.bin.t" && mv "$T/r/.bci/delta-2.bin.t" "$T/r/.bci/delta-2.bin"
expect_refuse "corrupt delta"

# 6. kill during update: no partial file may be readable as an index
fresh
for i in 1 2 3 4 5 6 7 8 9 10; do
  echo "fn k$i() {}" >> "$T/r/src/a.rs"
  "$BCI" index "$T/r" > /dev/null &
  pid=$!
  sleep 0.00$((RANDOM % 9))
  kill -9 $pid 2>/dev/null; wait $pid 2>/dev/null
  out=$("$BCI" find alpha "$T/r" 2>/dev/null); rc=$?
  # either refused, or a correct answer (alpha defined exactly once)
  if [ $rc -eq 0 ]; then
    [ "$out" = "src/a.rs:1: function alpha" ] || bad "kill $i: wrong answer: $out"
  elif [ $rc -ne 1 ]; then
    bad "kill $i: query crashed (rc=$rc)"
  fi
done
"$BCI" index "$T/r" > /dev/null
expect_find k10 1 "after kills, update converges"
ls -A "$T/r/.bci" | grep -q 'tmp' && bad "leftover temp files" || ok "no leftover temp files"

# 7. two processes updating at once
fresh
for i in 1 2 3 4 5 6; do echo "fn p$i() {}" >> "$T/r/src/a.rs"; done
for j in 1 2 3 4 5 6 7 8; do "$BCI" index "$T/r" > /dev/null 2>&1 & done
wait
"$BCI" index "$T/r" > /dev/null
expect_find p6 1 "concurrent updaters converge"
expect_find alpha 1 "concurrent updaters keep old defs"
# whatever state, a fresh clean build must equal the incrementally built one
"$BCI" defs "$T/r" | sort > "$T/inc.txt"
rm -rf "$T/r/.bci"; "$BCI" index "$T/r" > /dev/null
"$BCI" defs "$T/r" | sort > "$T/full.txt"
cmp -s "$T/inc.txt" "$T/full.txt" && ok "incremental == full rebuild" || bad "incremental differs from full rebuild"

# 8. stale file at query time: edit without reindex must not return moved lines
fresh
printf '\n\n\nfn alpha() {}\n' > "$T/r/src/a.rs"
out=$("$BCI" find alpha "$T/r" 2>/dev/null)
case "$out" in *"a.rs:4:"*) ok "stale file re-read at query" ;; *) bad "stale answer: $out" ;; esac
rm "$T/r/src/a.rs"
expect_find alpha 0 "deleted file not reported"

# 9. same-length corruption: flip one byte at many offsets of base and of a delta. The answer must be
#    either a clean refusal (rc 1, nothing on stdout) or exactly the pristine answer; never different.
for layer in base.bin delta-2.bin; do
  fresh
  if [ "$layer" = delta-2.bin ]; then echo 'fn zed() {}' >> "$T/r/src/b.py"; "$BCI" index "$T/r" src/b.py > /dev/null; fi
  cp "$T/r/.bci/$layer" "$T/pristine"
  sz=$(fsize "$T/pristine")
  want_a=$("$BCI" find alpha "$T/r" 2>/dev/null); want_r=$("$BCI" refs filler_77 "$T/r" 2>/dev/null)
  step=$((sz / 150)); [ $step -lt 1 ] && step=1
  nbad=0; nref=0; ntot=0
  for ((off = 0; off < sz; off += step)); do
    cp "$T/pristine" "$T/r/.bci/$layer"
    printf '\xA5' | dd of="$T/r/.bci/$layer" bs=1 seek=$off conv=notrunc 2>/dev/null
    for q in "find alpha" "refs filler_77"; do
      out=$("$BCI" $q "$T/r" 2>/dev/null); rc=$?
      ntot=$((ntot + 1))
      want="$want_a"; [ "$q" = "refs filler_77" ] && want="$want_r"
      if [ $rc -eq 0 ]; then [ "$out" = "$want" ] || nbad=$((nbad + 1))
      elif [ $rc -eq 1 ] && [ -z "$out" ]; then nref=$((nref + 1))
      else nbad=$((nbad + 1)); fi
    done
  done
  cp "$T/pristine" "$T/r/.bci/$layer"
  [ $nbad -eq 0 ] && ok "byte flips in $layer: $ntot queries, $nref refused, 0 wrong" || bad "byte flips in $layer: $nbad wrong of $ntot"
done

# 10. leftover deltas from an older build must not attach to a rebuilt base (same generation numbers)
fresh
echo 'fn old_delta_symbol() {}' >> "$T/r/src/a.rs"; "$BCI" index "$T/r" src/a.rs > /dev/null
cp "$T/r/.bci/delta-2.bin" "$T/old-delta"
rm -rf "$T/r/.bci/base.bin"; "$BCI" index "$T/r" > /dev/null     # rebuild: new base, same gen numbers
printf 'fn alpha() {}\n' > "$T/r/src/a.rs"                          # file now lacks old_delta_symbol
"$BCI" index "$T/r" > /dev/null
cp "$T/old-delta" "$T/r/.bci/delta-2.bin"
expect_find old_delta_symbol 0 "stale delta from earlier build ignored"

# 11. path arguments: normalised, duplicates folded, escapes refused
fresh
"$BCI" index "$T/r" ./src/a.rs src//a.rs src/a.rs > /dev/null
expect_find alpha 1 "./ and duplicate path arguments do not duplicate entries"
printf 'fn outside_sym() {}\n' > "$T/outside.rs"
"$BCI" index "$T/r" ../outside.rs "$T/outside.rs" > /dev/null
expect_find outside_sym 0 "paths outside the root are not indexed"
ln -s "$T/outside.rs" "$T/r/src/link.rs"
"$BCI" index "$T/r" src/link.rs > /dev/null
expect_find outside_sym 0 "symlinks are not indexed"
rm "$T/r/src/a.rs"
"$BCI" index "$T/r" src/a.rs src/a.rs src/a.rs > /dev/null; [ $? -eq 0 ] && ok "repeated deleted path arguments" || bad "repeated deleted path arguments crashed"
expect_find alpha 0 "deleted via path argument"

# 12. mistyped root
"$BCI" index "$T/does-not-exist" > /dev/null 2>&1; rc=$?
[ $rc -eq 1 ] && [ ! -e "$T/does-not-exist" ] && ok "mistyped root refused, nothing created" || bad "mistyped root rc=$rc"

# 13. unreadable subdirectory must not tombstone its files
fresh
chmod 000 "$T/r/src"
"$BCI" index "$T/r" > /dev/null 2>&1
chmod 755 "$T/r/src"
expect_find alpha 1 "unreadable directory keeps its indexed files"

# 14. query racing compaction: results must always be complete or a clean refusal
fresh
for i in $(seq 1 12); do echo "fn race$i() {}" >> "$T/r/src/b.py"; done
"$BCI" index "$T/r" > /dev/null
racebad=0
( for i in $(seq 1 25); do echo "def rr$i(): pass" >> "$T/r/src/b.py"; "$BCI" index "$T/r" > /dev/null 2>&1; done ) &
w=$!
while kill -0 $w 2>/dev/null; do
  out=$("$BCI" find alpha "$T/r" 2>/dev/null); rc=$?
  if [ $rc -eq 0 ]; then [ "$out" = "src/a.rs:1: function alpha" ] || racebad=$((racebad + 1))
  elif [ $rc -ne 1 ]; then racebad=$((racebad + 1)); fi
done
wait
[ $racebad -eq 0 ] && ok "queries during updates and compactions" || bad "$racebad wrong answers during updates"

# 15. delta-only symbol: flips anywhere in the delta (incl. epoch bytes 32-35) refuse or answer exactly
fresh
echo 'fn only_in_delta() {}' >> "$T/r/src/a.rs"; "$BCI" index "$T/r" src/a.rs > /dev/null
cp "$T/r/.bci/delta-2.bin" "$T/pristine"
sz=$(fsize "$T/pristine"); nbad=0; nref=0
want=$("$BCI" find only_in_delta "$T/r" 2>/dev/null)
[ -n "$want" ] || bad "delta-only symbol not found before corruption"
for ((off = 0; off < sz; off++)); do
  cp "$T/pristine" "$T/r/.bci/delta-2.bin"
  printf '\xA5' | dd of="$T/r/.bci/delta-2.bin" bs=1 seek=$off conv=notrunc 2>/dev/null
  out=$("$BCI" find only_in_delta "$T/r" 2>/dev/null); rc=$?
  if [ $rc -eq 0 ]; then [ "$out" = "$want" ] || nbad=$((nbad + 1))
  elif [ $rc -eq 1 ] && [ -z "$out" ]; then nref=$((nref + 1)); else nbad=$((nbad + 1)); fi
  d=$("$BCI" defs "$T/r" 2>/dev/null | grep -c only_in_delta); drc=$?
done
cp "$T/pristine" "$T/r/.bci/delta-2.bin"
[ $nbad -eq 0 ] && ok "every byte flip of a delta: $sz offsets, $nref refused, 0 wrong" || bad "delta flips: $nbad wrong of $sz"

# 16. damage in a base segment / name table is refused by queries and repaired by `index --rebuild`
fresh
sz=$(fsize "$T/r/.bci/base.bin")
for off in 600 $((sz / 2)) $((sz - 40)); do
  cp "$T/r/.bci/base.bin" "$T/pristine"
  printf '\xA5\xA5\xA5\xA5' | dd of="$T/r/.bci/base.bin" bs=1 seek=$off conv=notrunc 2>/dev/null
  "$BCI" defs "$T/r" > /dev/null 2>&1; drc=$?       # defs verifies everything: must notice
  [ $drc -eq 1 ] || bad "defs did not notice damage at $off (rc=$drc)"
  "$BCI" index "$T/r" > /dev/null 2>&1                # plain index keeps an unchanged base
  "$BCI" index --rebuild "$T/r" > /dev/null 2>&1      # flag before DIR works too
  "$BCI" defs "$T/r" > /dev/null 2>&1 && ok "index --rebuild repairs damage at offset $off" || bad "not repaired at $off"
  out=$("$BCI" find alpha "$T/r" 2>/dev/null)
  [ "$out" = "src/a.rs:1: function alpha" ] || bad "find wrong after repair at $off"
done

# 16b. forced rebuild removes damaged deltas (and is not fooled by them)
fresh
echo 'fn dd1() {}' >> "$T/r/src/a.rs"; "$BCI" index "$T/r" src/a.rs > /dev/null
printf 'junk' > "$T/r/.bci/delta-2.bin"
"$BCI" find alpha "$T/r" > /dev/null 2>&1; [ $? -eq 1 ] || bad "damaged delta not refused"
"$BCI" index --rebuild "$T/r" > /dev/null 2>&1; rc=$?
out=$("$BCI" find dd1 "$T/r" 2>/dev/null)
[ $rc -eq 0 ] && [ -n "$out" ] && [ ! -e "$T/r/.bci/delta-2.bin" ] && ok "rebuild clears a damaged delta" || bad "rebuild left damaged delta (rc=$rc)"
mkdir "$T/r/.bci/delta-2.bin"; touch "$T/r/.bci/delta-2.bin/x"
"$BCI" index --rebuild "$T/r" > /dev/null 2>&1; rc=$?
[ $rc -ne 0 ] && ok "rebuild reports failure when a delta cannot be removed" || bad "rebuild claimed success with an undeletable delta"
rm -rf "$T/r/.bci/delta-2.bin"; "$BCI" index --rebuild "$T/r" > /dev/null 2>&1

# 17. FILE args through symlinked or removed directories
fresh
mkdir -p "$T/ext"; printf 'fn ext_sym() {}\n' > "$T/ext/e.rs"
ln -s "$T/ext" "$T/r/lnk"; ln -s src "$T/r/s2"
"$BCI" index "$T/r" lnk/e.rs s2/a.rs > /dev/null
expect_find ext_sym 0 "file via symlinked directory not indexed"
expect_find alpha 1 "alias path via symlinked directory not duplicated"
mkdir -p "$T/r/d"; printf 'fn in_d() {}\n' > "$T/r/d/x.rs"; "$BCI" index "$T/r" > /dev/null
rm -rf "$T/r/d"; "$BCI" index "$T/r" d > /dev/null 2>&1
expect_find in_d 0 "removed directory argument drops files below it (find)"
"$BCI" defs "$T/r" | grep -q in_d && bad "removed directory entries still in index" || ok "removed directory argument drops files below it (index contents)"
mkdir -p "$T/r/m.rs"; printf 'fn under_m() {}\n' > "$T/r/m.rs/u.rs"; "$BCI" index "$T/r" > /dev/null
rm -rf "$T/r/m.rs"; printf 'fn now_file() {}\n' > "$T/r/m.rs"; "$BCI" index "$T/r" m.rs > /dev/null
"$BCI" defs "$T/r" | grep -q under_m && bad "directory replaced by a file kept old entries" || ok "directory replaced by a file drops old entries"
"$BCI" index "$T/r" --bogus > /dev/null 2>&1; [ $? -eq 2 ] && ok "unknown option refused" || bad "unknown option accepted"
mkdir -p "$T/r/p/q"; printf 'fn deep_sym() {}\n' > "$T/r/p/q/s.rs"; "$BCI" index "$T/r" > /dev/null
chmod 000 "$T/r/p"; "$BCI" index "$T/r" p/q/s.rs > /dev/null 2>&1; chmod 755 "$T/r/p"
"$BCI" defs "$T/r" | grep -q deep_sym && ok "unreadable parent keeps entry" || bad "unreadable parent dropped entry"

# 18. queries during compaction see a symbol that only a delta introduces
fresh
printf 'fn survivor() {}\n' >> "$T/r/src/b.py"; echo 'def survivor(): pass' >> "$T/r/src/b.py"; "$BCI" index "$T/r" src/b.py > /dev/null
racebad=0
( for i in $(seq 1 25); do echo "def rr$i(): pass" >> "$T/r/src/b.py"; "$BCI" index "$T/r" > /dev/null 2>&1; done ) &
w=$!
while kill -0 $w 2>/dev/null; do
  out=$("$BCI" find survivor "$T/r" 2>/dev/null); rc=$?
  if [ $rc -eq 0 ]; then [ "$(echo "$out" | wc -l | tr -d " ")" = "1" ] && [ -n "$out" ] || racebad=$((racebad + 1))
  elif [ $rc -ne 1 ]; then racebad=$((racebad + 1)); fi
done
wait
nfinal=$("$BCI" find survivor "$T/r" 2>/dev/null | wc -l | tr -d " ")
[ $racebad -eq 0 ] && [ "$nfinal" = "1" ] && ok "delta-only symbol visible throughout compactions" || bad "$racebad wrong answers (final hits $nfinal)"

# 19. freshness: a symbol added to a NEW file and to an EDITED file is either found or the empty
#     answer carries an explicit staleness notice; --fresh finds it.
fresh
printf 'fn brand_new_sym() {}\n' > "$T/r/src/new.rs"
echo 'fn edited_sym() {}' >> "$T/r/src/a.rs"
for s in brand_new_sym edited_sym; do
  out=$("$BCI" find $s "$T/r" 2>"$T/err"); rc=$?
  if [ -n "$out" ]; then ok "$s found"
  elif grep -q "STALE" "$T/err"; then ok "$s empty with staleness notice ($(grep -o '[0-9]* new, [0-9]* edited' "$T/err"))"
  else bad "$s silently missing"; fi
  out=$("$BCI" find $s "$T/r" --fresh 2>/dev/null); [ -n "$out" ] && ok "$s found with --fresh" || bad "$s missing with --fresh"
done
out=$("$BCI" find nosuchsymbol "$T/r" 2>&1); case "$out" in *"index matches the tree"*) ok "empty answer on a current index says so" ;; *) bad "no currency notice: $out" ;; esac

# 20. torn files: zero-filled tail, zero-filled middle, and truncation by 1..8 bytes are all refused
fresh
cp "$T/r/.bci/base.bin" "$T/pristine"; sz=$(fsize "$T/pristine")
torn=0; total=0
for mode in tail mid trunc1 trunc8; do
  cp "$T/pristine" "$T/r/.bci/base.bin"
  case $mode in
    tail)   dd if=/dev/zero of="$T/r/.bci/base.bin" bs=1 seek=$((sz - 4096)) count=4096 conv=notrunc 2>/dev/null ;;
    mid)    dd if=/dev/zero of="$T/r/.bci/base.bin" bs=1 seek=$((sz / 2)) count=4096 conv=notrunc 2>/dev/null ;;
    trunc1) trunc_to "$T/r/.bci/base.bin" $((sz - 1)) ;;
    trunc8) trunc_to "$T/r/.bci/base.bin" $((sz - 8)) ;;
  esac
  total=$((total + 1))
  out=$("$BCI" find alpha "$T/r" 2>/dev/null); rc=$?
  if [ $rc -eq 0 ] && [ "$out" = "src/a.rs:1: function alpha" ]; then :   # damage landed in an unread region: still correct
  elif [ $rc -eq 1 ] && [ -z "$out" ]; then :
  else torn=$((torn + 1)); bad "torn base ($mode) gave rc=$rc out=$out"; fi
  "$BCI" index "$T/r" --rebuild > /dev/null
done
[ $torn -eq 0 ] && ok "torn-file cases ($total) never answered wrongly"

# 21. unreadable paths must not produce silent wrong answers
fresh
mkdir -p "$T/r/d"; printf 'def foo(): pass\n' > "$T/r/d/a.py"; printf 'def foo(): pass\n' > "$T/r/c.py"; "$BCI" index "$T/r" > /dev/null
chmod 000 "$T/r/d"
out=$("$BCI" find foo "$T/r" 2>"$T/err"); n=$(echo "$out" | grep -c "foo")
{ [ "$n" = "2" ] && grep -q "could not be read" "$T/err"; } && ok "unreadable dir: indexed hits kept and flagged" || bad "unreadable dir dropped hits silently (n=$n err=$(cat "$T/err"))"
"$BCI" find nosuchname "$T/r" 2>"$T/err" > /dev/null
grep -q "index matches the tree" "$T/err" && bad "claimed current with an unreadable directory" || ok "no false 'index matches the tree' with an unreadable directory"
chmod 755 "$T/r/d"

# 22. an indexed file replaced by a symlink to an outside file is not answered from the target
fresh
printf 'fn linked_sym() {}\n' > "$T/outside2.rs"
printf 'fn linked_sym() {}\n' > "$T/r/src/ln.rs"; "$BCI" index "$T/r" > /dev/null
rm "$T/r/src/ln.rs"; ln -s "$T/outside2.rs" "$T/r/src/ln.rs"
expect_find linked_sym 0 "symlink replacing an indexed file is not followed"

# 23. a .bci symlink is never followed (it could point at someone else's index or data)
fresh
mkdir -p "$T/victim"; printf 'precious' > "$T/victim/base.bin"; printf 'precious' > "$T/victim/delta-2.bin"
rm -rf "$T/r/.bci"; ln -s "$T/victim" "$T/r/.bci"
"$BCI" index "$T/r" > /dev/null 2>&1; rc=$?
[ $rc -ne 0 ] && [ "$(cat "$T/victim/base.bin")" = "precious" ] && [ -e "$T/victim/delta-2.bin" ] && ok ".bci symlink refused, target untouched" || bad ".bci symlink followed (rc=$rc)"
rm "$T/r/.bci"
# point .bci at a VALID index of another tree: only the symlink guard can stop the answer
mkdir -p "$T/other/src"; printf 'fn theirs() {}\n' > "$T/other/src/b.rs"; "$BCI" index "$T/other" > /dev/null
ln -s "$T/other/.bci" "$T/r/.bci"
out=$("$BCI" find theirs "$T/r" 2>/dev/null); rc=$?
[ $rc -eq 1 ] && [ -z "$out" ] && ok "query refuses a .bci symlink to a valid index" || bad "query followed .bci symlink (rc=$rc out=$out)"
out=$("$BCI" defs "$T/r" 2>/dev/null); rc=$?
[ $rc -eq 1 ] && [ -z "$out" ] && ok "defs refuses a .bci symlink to a valid index" || bad "defs followed .bci symlink (rc=$rc out=$out)"
rm "$T/r/.bci"

echo "failures: $fails"
[ $fails -eq 0 ]
