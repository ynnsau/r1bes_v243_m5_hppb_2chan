#!/usr/bin/env bash
# Prefer the licensed FPGA Edition supplied beside Quartus on SPR5. The module
# places Starter Edition first on PATH, which requires a different license.
set -euo pipefail
if [[ -n ${WPPP_QUESTA_BIN:-} ]]; then
    exec "$WPPP_QUESTA_BIN" "$@"
fi
if [[ -n ${QUARTUS_ROOTDIR:-} ]]; then
    wppp_questa_fe="${QUARTUS_ROOTDIR%/quartus}/questa_fe/bin/vsim"
    if [[ -x "$wppp_questa_fe" ]]; then
        exec "$wppp_questa_fe" "$@"
    fi
fi
exec vsim "$@"
