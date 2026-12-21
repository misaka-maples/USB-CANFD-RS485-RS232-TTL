#!/usr/bin/env bash
set -euo pipefail

VARIANT="${1:-candlelight}"
TOOLS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${TOOLS_DIR}/.." && pwd)"
DIST_DIR="${REPO_DIR}/dist"
RULES_SRC="${TOOLS_DIR}/99-canable-revc.rules"
RULES_DST="/etc/udev/rules.d/99-canable-revc.rules"

usage() {
    echo "Usage: sudo bash $0 [candlelight|slcan]"
}

case "${VARIANT}" in
    candlelight)
        BIN_NAME="canable_v3_revc_candlelight_hsi.bin"
        ;;
    slcan)
        BIN_NAME="canable_v3_revc_slcan_hsi.bin"
        ;;
    -h|--help)
        usage
        exit 0
        ;;
    *)
        echo "[ERROR] Invalid firmware variant: ${VARIANT}" >&2
        usage >&2
        exit 1
        ;;
esac

if [[ "${EUID}" -ne 0 ]]; then
    SCRIPT_ABS="$(readlink -f "$0")"
    echo "[ERROR] This script must be run as root." >&2
    echo "Please run:" >&2
    echo "  sudo bash \"${SCRIPT_ABS}\" ${VARIANT}" >&2
    exit 1
fi

echo "=== CANable v3.0.0 / Rev C Flasher (${VARIANT}) ==="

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

# 2. Remove brltty if installed (it claims CH340C /dev/ttyUSB0)
if dpkg-query -W -f='${Status}' brltty 2>/dev/null | grep -q "install ok installed"; then
    echo "[2/6] brltty detected; removing to release CH340C (/dev/ttyUSB0)..."
    apt-get remove -y brltty
else
    echo "[2/6] brltty is not installed."
fi

# 3. Install udev rules
if [[ ! -f "${RULES_SRC}" ]]; then
    echo "[ERROR] udev rules file not found: ${RULES_SRC}" >&2
    exit 1
fi
echo "[3/6] Installing udev rules to ${RULES_DST}..."
install -m 0644 "${RULES_SRC}" "${RULES_DST}"
udevadm control --reload-rules
udevadm trigger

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
    if grep -q "0483:df11" <<< "${DFU_LIST}" && grep -q "@Internal Flash" <<< "${DFU_LIST}"; then
        echo "Detected STM32 DFU target:"
        grep -E "0483:df11|@Internal Flash" <<< "${DFU_LIST}" || true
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
    echo "[NOTE] Flashed slcan firmware. slcan does not expose the Candlelight Option Bytes USB command."
    echo "  - To re-enter DFU later from slcan, send '*DFU' over serial (115200 8N1)."
    echo "  - To permanently disable hardware BOOT0 (nSWBOOT0=0, nBOOT0=1), flash candlelight first"
    echo "    (sudo bash $0 candlelight) so disable_boot0.py runs, then re-flash slcan."
fi

echo ""
echo "========================================================================"
echo "Flashing complete!"
echo "IMPORTANT: Please UNPLUG the Type-C cable, wait 2 seconds, and PLUG IT BACK IN."
if [[ "${VARIANT}" == "candlelight" ]]; then
    echo "Next step — run board self-test:"
    echo "  sudo python3 -B ${TOOLS_DIR}/self_test.py --all"
else
    echo "Next step — check slcan virtual serial port (/dev/ttyACM*) and CH340C (/dev/ttyUSB*):"
    echo "  ls -l /dev/ttyACM* /dev/ttyUSB*"
    echo "  python3 -B ${TOOLS_DIR}/self_test.py --uart /dev/ttyUSB0"
fi
echo "========================================================================"
