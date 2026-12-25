#!/usr/bin/env bash
set -euo pipefail

UPSTREAM_URL="https://github.com/Elmue/CANable-2.5-firmware-Slcan-and-Candlelight.git"
UPSTREAM_COMMIT="c61f1bd8384840e339d9176ef1c124ddc2dadccc"
FW_VERSION_HEX="0x261213"

OVERLAY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_DIR=""
OUT_DIR="$(cd "${OVERLAY_DIR}/.." && pwd)/dist"
TMP_CLONE_DIR=""

usage() {
    cat <<EOF
Usage: bash $0 [--src <upstream-src-dir>] [--out <output-dist-dir>]

Reproducibly build CANable v3.0.0 / Rev C (STM32G431, crystal-less HSI + HSI48/CRS)
Candlelight and Slcan firmware binaries (.bin / .hex) and SHA256SUMS.txt.

Options:
  --src <dir>   Use an existing checkout of Elmue/CANable-2.5-firmware-Slcan-and-Candlelight
                instead of sparse-cloning commit ${UPSTREAM_COMMIT} into a temporary directory.
  --out <dir>   Output directory for compiled binaries and SHA256SUMS.txt
                (default: ${OUT_DIR}).
  -h, --help    Show this help message.

Environment:
  ARM_TOOLCHAIN_ROOT   Optional root of a custom unpacked arm-none-eabi toolchain
                       (supports both standard tarballs and Debian/Ubuntu unpacked root/usr).
EOF
}

cleanup() {
    if [[ -n "${TMP_CLONE_DIR}" && -d "${TMP_CLONE_DIR}" ]]; then
        rm -rf "${TMP_CLONE_DIR}"
    fi
}
trap cleanup EXIT

while [[ $# -gt 0 ]]; do
    case "$1" in
        --src)
            [[ $# -ge 2 ]] || { echo "[ERROR] --src requires a directory argument" >&2; exit 1; }
            SRC_DIR="$2"
            shift 2
            ;;
        --out)
            [[ $# -ge 2 ]] || { echo "[ERROR] --out requires a directory argument" >&2; exit 1; }
            OUT_DIR="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "[ERROR] Unknown option: $1" >&2
            usage >&2
            exit 1
            ;;
    esac
done

# 1. Obtain or validate upstream source tree
if [[ -z "${SRC_DIR}" ]]; then
    command -v git >/dev/null 2>&1 || { echo "[ERROR] git is required to clone upstream source." >&2; exit 1; }
    TMP_CLONE_DIR="$(mktemp -d)"
    SRC_DIR="${TMP_CLONE_DIR}/canable-src"
    echo "[1/5] Sparse-cloning upstream (${UPSTREAM_URL} @ ${UPSTREAM_COMMIT})..."
    mkdir -p "${SRC_DIR}"
    git -C "${SRC_DIR}" init -q
    git -C "${SRC_DIR}" remote add origin "${UPSTREAM_URL}"
    git -C "${SRC_DIR}" config core.sparseCheckout true
    cat > "${SRC_DIR}/.git/info/sparse-checkout" <<'SPARSE'
Build/
Firmware/
STM32/
SPARSE
    # Prefer shallow single-commit fetch; fall back to --depth 1 default branch if server forbids SHA fetch.
    if git -C "${SRC_DIR}" fetch --depth 1 origin "${UPSTREAM_COMMIT}" 2>/dev/null; then
        git -C "${SRC_DIR}" checkout -q FETCH_HEAD
    else
        echo "[INFO] Single-commit shallow fetch unavailable; falling back to --depth 1 HEAD clone..."
        rm -rf "${SRC_DIR}"
        git clone --depth 1 --filter=blob:none --sparse "${UPSTREAM_URL}" "${SRC_DIR}"
        git -C "${SRC_DIR}" sparse-checkout set Build Firmware STM32
        if git -C "${SRC_DIR}" cat-file -e "${UPSTREAM_COMMIT}^{commit}" 2>/dev/null; then
            git -C "${SRC_DIR}" checkout -q "${UPSTREAM_COMMIT}"
        else
            echo "[WARN] Shallow clone HEAD does not match ${UPSTREAM_COMMIT}; building current upstream HEAD." >&2
        fi
    fi
else
    SRC_DIR="$(cd "${SRC_DIR}" && pwd)"
    [[ -d "${SRC_DIR}/Build" && -d "${SRC_DIR}/Firmware" ]] || {
        echo "[ERROR] Invalid upstream source directory: ${SRC_DIR}" >&2
        exit 1
    }
    echo "[1/5] Using existing source directory: ${SRC_DIR}"
fi

# 2. Configure ARM toolchain (system default or ARM_TOOLCHAIN_ROOT)
MAKE_ARGS=()
if [[ -n "${ARM_TOOLCHAIN_ROOT:-}" ]]; then
    TC_BASE=""
    for cand in "${ARM_TOOLCHAIN_ROOT}" "${ARM_TOOLCHAIN_ROOT}/usr"; do
        if [[ -x "${cand}/bin/arm-none-eabi-gcc" ]]; then
            TC_BASE="${cand}"
            break
        fi
    done
    [[ -n "${TC_BASE}" ]] || {
        echo "[ERROR] arm-none-eabi-gcc not found under ARM_TOOLCHAIN_ROOT=${ARM_TOOLCHAIN_ROOT}" >&2
        exit 1
    }
    export PATH="${TC_BASE}/bin:${PATH}"
    CC_BIN="${TC_BASE}/bin/arm-none-eabi-gcc"
    MAKE_ARGS+=(
        "CC=${CC_BIN}"
        "AR=${TC_BASE}/bin/arm-none-eabi-ar"
        "RANLIB=${TC_BASE}/bin/arm-none-eabi-ranlib"
        "SIZE=${TC_BASE}/bin/arm-none-eabi-size"
        "OBJCOPY=${TC_BASE}/bin/arm-none-eabi-objcopy"
    )

    EXTRA_CFLAGS="-Wall -g -ffunction-sections -fdata-sections -O3"
    EXTRA_LDFLAGS="-fno-exceptions -ffunction-sections -fdata-sections -Wl,--gc-sections"

    # Handle unpacked Debian/Ubuntu toolchain layout where newlib sits under include/newlib and lib/arm-none-eabi/newlib
    NEWLIB_INC="${TC_BASE}/include/newlib"
    if [[ -d "${NEWLIB_INC}" ]]; then
        [[ -d "${NEWLIB_INC}/nano" ]] && EXTRA_CFLAGS+=" -isystem ${NEWLIB_INC}/nano"
        EXTRA_CFLAGS+=" -isystem ${NEWLIB_INC}"
    fi

    MULTI_DIR="$("${CC_BIN}" -mcpu=cortex-m4 -mthumb -print-multi-directory 2>/dev/null || true)"
    NEWLIB_BASE="${TC_BASE}/lib/arm-none-eabi/newlib"
    if [[ -d "${NEWLIB_BASE}" ]]; then
        NEWLIB_MULTI="${NEWLIB_BASE}"
        if [[ -n "${MULTI_DIR}" && "${MULTI_DIR}" != "." && -d "${NEWLIB_BASE}/${MULTI_DIR}" ]]; then
            NEWLIB_MULTI="${NEWLIB_BASE}/${MULTI_DIR}"
        fi
        EXTRA_LDFLAGS+=" -B${NEWLIB_MULTI} -L${NEWLIB_MULTI}"
        if [[ -f "${NEWLIB_MULTI}/nano.specs" ]]; then
            EXTRA_LDFLAGS+=" --specs=${NEWLIB_MULTI}/nano.specs"
        elif [[ -f "${NEWLIB_BASE}/nano.specs" ]]; then
            EXTRA_LDFLAGS+=" --specs=${NEWLIB_BASE}/nano.specs"
        fi
        if [[ -f "${NEWLIB_MULTI}/nosys.specs" ]]; then
            EXTRA_LDFLAGS+=" --specs=${NEWLIB_MULTI}/nosys.specs"
        elif [[ -f "${NEWLIB_BASE}/nosys.specs" ]]; then
            EXTRA_LDFLAGS+=" --specs=${NEWLIB_BASE}/nosys.specs"
        fi
        MAKE_ARGS+=("USER_CFLAGS=${EXTRA_CFLAGS}" "USER_LDFLAGS=${EXTRA_LDFLAGS}")
    elif [[ -d "${NEWLIB_INC}" ]]; then
        MAKE_ARGS+=("USER_CFLAGS=${EXTRA_CFLAGS}")
    fi
    echo "[2/5] Using custom ARM_TOOLCHAIN_ROOT: ${TC_BASE}"
else
    command -v arm-none-eabi-gcc >/dev/null 2>&1 || {
        echo "[ERROR] arm-none-eabi-gcc not found in PATH (or set ARM_TOOLCHAIN_ROOT)." >&2
        exit 1
    }
    echo "[2/5] Using system toolchain: $(command -v arm-none-eabi-gcc)"
fi

# 3. Copy board makefiles and idempotently apply CANableRevC.patch
echo "[3/5] Applying CANableRevC overlay..."
cp "${OVERLAY_DIR}/Make_G431_Candle_CANableRevC" "${SRC_DIR}/Build/Make_G431_Candle_CANableRevC"
cp "${OVERLAY_DIR}/Make_G431_Slcan_CANableRevC" "${SRC_DIR}/Build/Make_G431_Slcan_CANableRevC"

PATCH_FILE="${OVERLAY_DIR}/CANableRevC.patch"
if git -C "${SRC_DIR}" apply --reverse --check "${PATCH_FILE}" 2>/dev/null; then
    echo "      CANableRevC.patch already applied in Firmware/settings.h and Firmware/system.c; skipping."
else
    if git -C "${SRC_DIR}" apply --check "${PATCH_FILE}" 2>/dev/null; then
        git -C "${SRC_DIR}" apply "${PATCH_FILE}"
        echo "      Applied CANableRevC.patch cleanly."
    else
        echo "[ERROR] Failed to apply ${PATCH_FILE} to ${SRC_DIR}" >&2
        exit 1
    fi
fi

# 4. Compile Candlelight and Slcan variants
JOBS="$(nproc 2>/dev/null || echo 4)"
echo "[4/5] Building Candlelight and Slcan variants (-j${JOBS})..."
(
    cd "${SRC_DIR}"
    make -j"${JOBS}" -s -f Build/Make_G431_Candle_CANableRevC "${MAKE_ARGS[@]}"
    make -j"${JOBS}" -s -f Build/Make_G431_Slcan_CANableRevC "${MAKE_ARGS[@]}"
)

# 5. Collect artifacts into OUT_DIR and generate SHA256SUMS.txt
echo "[5/5] Exporting binaries to ${OUT_DIR}..."
mkdir -p "${OUT_DIR}"

CANDLE_TRUNK="${SRC_DIR}/Build/STM32G431_Candlelight_CANableRevC/Candlelight2.5_CANableRevC_STM32G431_${FW_VERSION_HEX}"
SLCAN_TRUNK="${SRC_DIR}/Build/STM32G431_Slcan_CANableRevC/Slcan2.5_CANableRevC_STM32G431_${FW_VERSION_HEX}"

cp "${CANDLE_TRUNK}.bin" "${OUT_DIR}/canable_v3_revc_candlelight_hsi.bin"
cp "${CANDLE_TRUNK}.hex" "${OUT_DIR}/canable_v3_revc_candlelight_hsi.hex"
cp "${SLCAN_TRUNK}.bin"  "${OUT_DIR}/canable_v3_revc_slcan_hsi.bin"
cp "${SLCAN_TRUNK}.hex"  "${OUT_DIR}/canable_v3_revc_slcan_hsi.hex"

(
    cd "${OUT_DIR}"
    sha256sum canable_v3_revc_candlelight_hsi.bin canable_v3_revc_slcan_hsi.bin > SHA256SUMS.txt
)

echo "=== Build complete ==="
cat "${OUT_DIR}/SHA256SUMS.txt"
