#!/usr/bin/env bash
# Runs every GPU test on this machine's graphics card, one test at a time.
#
# Continuous integration runs the GPU tests on llvmpipe (the CPU, through
# Vulkan), which offers what an older card may lack: #479 needed a clamped
# depth bias that the reference machine's GT 730 does not have, and only a
# run on the card itself found it (docs/testing/reference-machine/
# 2026-12-22/gpu-tests.txt). This is that run, after any change to
# arq-render's GPU code or shaders.
#
# Under the GPU care rules of the reference machine (its nouveau driver can
# trap and leave Xorg refusing new windows): one test at a time, the
# monitor kept on, and the kernel's nouveau traps counted after each test.
# It does not start on a boot that already has traps, and stops at the first
# new one. Elsewhere the traps are not counted and the tests just run.
#
# Linux on X11 with the card's driver. Usage, from the repository root,
# after `uv sync`:
#   bash tools/gpu_tests_on_the_card.sh            # OpenGL, the GT 730's
#   bash tools/gpu_tests_on_the_card.sh vulkan     # or dx12, metal
set -uo pipefail

BACKEND=${1:-opengl}
if [[ -z "${DISPLAY:-}" ]]; then
    echo "no X11 display: the GPU tests need the card's own windows" >&2
    exit 2
fi
LOGS=$(mktemp -d)

traps() {
    # The count only: the kernel's log names the machine.
    timeout 60 journalctl -b 0 -k --no-pager -g 'nouveau.*gr: TRAP' 2>/dev/null | grep -c TRAP
}
COUNTING=no
if lsmod 2>/dev/null | grep -q '^nouveau' && journalctl -b 0 -k --no-pager -n 1 >/dev/null 2>&1; then
    COUNTING=yes
fi
BASE=0
if [[ $COUNTING == yes ]]; then
    BASE=$(traps)
    echo "nouveau traps this boot: $BASE"
    if [[ $BASE != 0 ]]; then
        echo "this boot already has traps: reboot before running on the card" >&2
        exit 2
    fi
else
    echo "nouveau traps not counted here"
fi

awake() {
    if command -v xset >/dev/null; then
        xset dpms force on 2>/dev/null
        xset s reset 2>/dev/null
    fi
}

# After each test: stop at a new trap.
checked() {
    if [[ $COUNTING == yes ]]; then
        local now
        now=$(traps)
        if [[ $now != "$BASE" ]]; then
            echo "STOPPED: a new nouveau trap after $1 ($now this boot); logs in $LOGS" >&2
            exit 3
        fi
    fi
}

export ARQ_GPU_BACKEND=$BACKEND ARQ_GPU_TESTS=require
failed=()

echo "== arq-render's GPU tests on $BACKEND"
cargo test -q -p arq-render --lib --no-run || exit 1
mapfile -t rust < <(cargo test -q -p arq-render --lib -- --list 2>/dev/null |
    sed -n 's/^\(gpu[a-z_]*::[^:]*::[^:]*\): test$/\1/p')
if [[ ${#rust[@]} -eq 0 ]]; then
    echo "FAIL: no GPU test found in arq-render: nothing would be checked" >&2
    exit 1
fi
for t in "${rust[@]}"; do
    awake
    log="$LOGS/rust-${t//::/-}.log"
    if cargo test -q -p arq-render --lib -- --exact "$t" --test-threads=1 >"$log" 2>&1; then
        echo "ok    $t"
    else
        echo "FAIL  $t"
        failed+=("$t")
    fi
    checked "$t"
done

echo "== the GPU viewport's Python tests on $BACKEND"
mapfile -t python < <(uv run pytest -q -p no:cacheprovider --collect-only tests/python/test_viewport_gpu.py 2>/dev/null |
    grep '::')
if [[ ${#python[@]} -eq 0 ]]; then
    echo "FAIL: no GPU viewport test collected: nothing would be checked" >&2
    exit 1
fi
for t in "${python[@]}"; do
    awake
    log="$LOGS/py-${t##*::}.log"
    if env XDG_CONFIG_HOME="$(mktemp -d)" uv run pytest -q -p no:cacheprovider "$t" >"$log" 2>&1; then
        echo "ok    $t"
    else
        echo "FAIL  $t"
        failed+=("$t")
    fi
    checked "$t"
done

echo "== ${#rust[@]} Rust and ${#python[@]} Python tests, ${#failed[@]} failed; logs in $LOGS"
if [[ $COUNTING == yes ]]; then
    echo "nouveau traps this boot: $(traps)"
fi
[[ ${#failed[@]} -eq 0 ]]
