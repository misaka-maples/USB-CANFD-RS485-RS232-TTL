#!/usr/bin/env bash
set -euo pipefail

TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${TOOLS_DIR}/.." && pwd)"
DIST_DIR="${REPO_DIR}/dist"
RULES_SRC="${TOOLS_DIR}/99-canable-revc.rules"
RULES_DST="/etc/udev/rules.d/99-canable-revc.rules"

VARIANT="candlelight"
SETUP_SYSTEM=0
for arg in "$@"; do
    case "${arg}" in
        candlelight|slcan) VARIANT="${arg}" ;;
        --setup-system)    SETUP_SYSTEM=1 ;;
        -h|--help)
            echo "Usage: sudo bash $0 [candlelight|slcan] [--setup-system]"
            echo "  --setup-system  Optional: remove brltty (if installed) and install udev rules."
            exit 0
            ;;
        *)
            echo "[ERROR] Invalid argument: ${arg}" >&2
            echo "Usage: sudo bash $0 [candlelight|slcan] [--setup-system]" >&2
            exit 1
            ;;
    esac
done

case "${VARIANT}" in
    candlelight)
        BIN_NAME="canable_v3_revc_candlelight_hsi.bin"
        ;;
    slcan)
        BIN_NAME="canable_v3_revc_slcan_hsi.bin"
        ;;
esac

if [[ "${EUID}" -ne 0 ]]; then
    SCRIPT_ABS="$(readlink -f "$0")"
    echo "[ERROR] This script must be run as root." >&2
    echo "Please run:" >&2
    echo "  sudo bash \"${SCRIPT_ABS}\" ${VARIANT}" >&2
    exit 1
fi

echo "=== CANable v3.0.0/v4.0.0 Rev C/D Flasher (${VARIANT}) ==="

# 1. Ensure dfu-util is installed
if ! command -v dfu-util >/dev/null 2>&1; then
    echo "[1/6] dfu-util not found; installing..."
    if ! apt-get install -y dfu-util; then
        echo "[INFO] apt-get install failed; running apt-get update first..."
        apt-get update
        apt-get install -y dfu-util
    fi
else
    echo "[1/6] dfu-util is already installed: $(command -v dfu-util)"
fi

# 2. Optional host setup: brltty removal
if dpkg-query -W -f='${Status}' brltty 2>/dev/null | grep -q "install ok installed"; then
    if [[ "${SETUP_SYSTEM}" -eq 1 ]]; then
        echo "[2/6] brltty detected; removing (--setup-system) to release CH340 (/dev/ttyUSB0)..."
        apt-get remove -y brltty
    else
        echo "[2/6] [NOTE] brltty is installed and may hijack CH340 (/dev/ttyUSB0)."
        echo "      Pass '--setup-system' to remove it automatically, or run: sudo apt-get remove -y brltty"
    fi
else
    echo "[2/6] brltty is not installed."
fi

# 3. Optional host setup: udev rules
if [[ "${SETUP_SYSTEM}" -eq 1 ]]; then
    if [[ ! -f "${RULES_SRC}" ]]; then
        echo "[ERROR] udev rules file not found: ${RULES_SRC}" >&2
        exit 1
    fi
    echo "[3/6] Installing udev rules to ${RULES_DST} (--setup-system)..."
    install -m 0644 "${RULES_SRC}" "${RULES_DST}"
    udevadm control --reload-rules
    udevadm trigger
else
    echo "[3/6] Skipping udev rule install (pass '--setup-system' to install ${RULES_DST})."
fi

# 4. Verify firmware binary SHA-256 against dist/SHA256SUMS.txt
BIN_FILE="${DIST_DIR}/${BIN_NAME}"
SUMS_FILE="${DIST_DIR}/SHA256SUMS.txt"

if [[ ! -f "${BIN_FILE}" ]]; then
    echo "[ERROR] Firmware binary not found: ${BIN_FILE}" >&2
    exit 1
fi
if [[ ! -f "${SUMS_FILE}" ]]; then
    echo "[ERROR] SHA256SUMS.txt not found: ${SUMS_FILE}" >&2
    exit 1
fi

EXPECTED_LINE="$(grep -E "[[:space:]]\*?((\./|dist/)?)${BIN_NAME}[[:space:]]*$" "${SUMS_FILE}" || true)"
if [[ -z "${EXPECTED_LINE}" ]]; then
    echo "[ERROR] Entry for ${BIN_NAME} not found in ${SUMS_FILE}" >&2
    exit 1
fi
EXPECTED_SHA="$(awk '{print $1}' <<< "${EXPECTED_LINE}")"
ACTUAL_SHA="$(sha256sum "${BIN_FILE}" | awk '{print $1}')"
if [[ "${ACTUAL_SHA}" != "${EXPECTED_SHA}" ]]; then
    echo "[ERROR] SHA-256 mismatch for ${BIN_NAME}!" >&2
    echo "  Expected: ${EXPECTED_SHA}" >&2
    echo "  Actual:   ${ACTUAL_SHA}" >&2
    exit 1
fi
echo "[4/6] SHA-256 verified (${BIN_NAME}): ${ACTUAL_SHA}"

# 5. Wait for STM32 ROM DFU device (0483:df11, @Internal Flash)
echo "[5/6] Checking for STM32 ROM DFU device (0483:df11, @Internal Flash)..."
PROMPTED=0
while true; do
    DFU_LIST="$(dfu-util -l 2>/dev/null || true)"
    DFU_FLASH_LINES="$(grep "0483:df11" <<< "${DFU_LIST}" | grep "@Internal Flash" || true)"
    if [[ -n "${DFU_FLASH_LINES}" ]]; then
        DFU_COUNT="$(grep -c "0483:df11" <<< "${DFU_FLASH_LINES}")"
        if [[ "${DFU_COUNT}" -gt 1 ]]; then
            echo "[ERROR] Multiple (${DFU_COUNT}) STM32 DFU devices (0483:df11 @Internal Flash) detected:" >&2
            echo "${DFU_FLASH_LINES}" >&2
            echo "Disconnect extra DFU devices so only one target board is connected, then re-run." >&2
            exit 1
        fi
        echo "Detected single STM32 DFU target:"
        echo "${DFU_FLASH_LINES}"
        break
    fi
    if [[ "${PROMPTED}" -eq 0 ]]; then
        echo "Waiting for 0483:df11 (@Internal Flash)..."
        echo "Please plug in the Type-C cable to the CANable Rev C board."
        echo "(If already flashed with BOOT0 disabled, run 'sudo python3 -B ${TOOLS_DIR}/enter_dfu.py' or send '*DFU' on slcan.)"
        PROMPTED=1
    fi
    sleep 1
done

# 6. Flash firmware and leave DFU into Flash
echo "[6/6] Flashing ${BIN_NAME} via dfu-util..."
set +e
DFU_OUT="$(dfu-util -d 0483:df11 -c 1 -i 0 -a 0 -s 0x08000000:leave -D "${BIN_FILE}" 2>&1)"
DFU_RC=$?
set -e
echo "${DFU_OUT}"
if [[ "${DFU_RC}" -ne 0 ]]; then
    if [[ "${DFU_RC}" -eq 74 ]] && grep -q "File downloaded successfully" <<< "${DFU_OUT}" && grep -q "Error during download get_status" <<< "${DFU_OUT}"; then
        echo "[NOTE] dfu-util 0.9 returned exit ${DFU_RC} ('Error during download get_status') because STM32 reset immediately on :leave after download succeeded; continuing."
    else
        echo "ERROR: dfu-util failed with exit code ${DFU_RC}." >&2
        exit "${DFU_RC}"
    fi
fi

if [[ "${VARIANT}" == "candlelight" ]]; then
    echo "Waiting 2s for Candlelight firmware to enumerate, then disabling hardware BOOT0..."
    sleep 2
    python3 -B "${TOOLS_DIR}/disable_boot0.py"
else
    echo ""
    echo "[NOTE] Flashed slcan firmware. Entering DFU via '*DFU' or enter_dfu.py re-enables BOOT0,"
    echo "       so flashing candlelight first and then switching does NOT keep BOOT0 disabled!"
    echo "  - Disable BOOT0 directly in slcan: send '*Boot0:Off\\r' at 115200 8N1 on /dev/ttyACM*,"
    echo "    then send '*Boot0:?\\r' and verify it returns '+0\\r'."
    echo "  - On first article, power-cycle completely and confirm nSWBOOT0=0, nBOOT0=1 via SWD."
    echo "  - To re-enter DFU later from slcan, send '*DFU\\r' over serial (115200 8N1)."
fi

echo ""
echo "========================================================================"
if [[ "${VARIANT}" == "candlelight" ]]; then
    echo "Flashing complete & BOOT0 disabled (verified via disable_boot0.py)!"
    echo "IMPORTANT: Please UNPLUG the Type-C cable, wait 2 seconds, and PLUG IT BACK IN."
    echo "Next step — read-only USB check (or off-bus dual-node CAN-FD test):"
    echo "  python3 -B ${TOOLS_DIR}/self_test.py --usb"
else
    echo "Flashing complete (BOOT0 NOT YET DISABLED/VERIFIED for slcan)!"
    echo "IMPORTANT:"
    echo "  1. UNPLUG the Type-C cable, wait 2 seconds, and PLUG IT BACK IN."
    echo "  2. Send '*Boot0:Off\\r' at 115200 8N1 on /dev/ttyACM*, then '*Boot0:?\\r' (expect '+0\\r')."
    echo "     Note: '+0' only confirms nSWBOOT0=0; on first article, power-cycle and confirm"
    echo "     nSWBOOT0=0, nBOOT0=1 (and other option bytes) via SWD."
    echo "  3. After disabling BOOT0, sending '*DFU\\r' may require unplug/replug to enumerate DFU."
fi
echo "========================================================================"
