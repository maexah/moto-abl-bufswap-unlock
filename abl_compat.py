"""Shared device/build compatibility data for the fogona unlock tools.

Only fogona phones are supported. The exact MBM string reported by
`fastboot getvar version-bootloader` decides whether a firmware build is in
the checked list. See docs/BUILD-COMPATIBILITY.md for the static audit.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple

ACCEPTED_PRODUCTS = ("fogona", "fogona_g")
TESTED_BUILD = "U1TFS34.100-35-4-1"

# Every fogona bootloader image available on mirrors.lolinet.com was checked
# statically on 2026-12-22 (21 distinct MBM builds across Android 13 and
# Android 14 carrier variants). Value: (build id, android version, tested).
ALLOWED_MBM: Dict[str, Tuple[str, str, bool]] = {
    # Android 13 builds
    "MBM-3.0-fogona-b6b9a351004-240725-T3TFS33.66-37-2-2-3-330494": ("T3TFS33.66-37-2-2-3", "13", False),
    "MBM-3.0-fogona-b6b9a351004-240725-T3TFS33.66-43-1-2-ea6c35": ("T3TFS33.66-43-1-2", "13", False),
    "MBM-3.0-fogona-b6b9a351004-240725-T3TFS33.66-56-3-2d71a0": ("T3TFS33.66-56-3", "13", False),
    # Android 14 builds
    "MBM-3.0-fogona-8a6797a117f-240807-U1TF34.100-35-a47e75": ("U1TF34.100-35", "14", False),
    "MBM-3.0-fogona-8a6797a117f-240823-U1TF34.100-35-02ab0": ("U1TF34.100-35-CC", "14", False),
    "MBM-3.0-fogona-8a6797a117f-240930-U1TFS34.100-35-1-5203b0": ("U1TFS34.100-35-1", "14", False),
    "MBM-3.0-fogona-8a6797a117f-240930-U1TFS34.100-35-4-1-21139": ("U1TFS34.100-35-4-1", "14", True),
    "MBM-3.0-fogona-8a6797a117f-241126-U1TFS34.100-35-2-6bc15": ("U1TFS34.100-35-2", "14", False),
    "MBM-3.0-fogona-8a6797a117f-241126-U1TFS34.100-35-4-4-7b2a4": ("U1TFS34.100-35-4-4", "14", False),
    "MBM-3.0-fogona-8a6797a117f-250127-U1TFS34.100-35-3-e4d1f6": ("U1TFS34.100-35-3", "14", False),
    "MBM-3.0-fogona-8a6797a117f-250127-U1TFS34.100-35-4-6-171a44": ("U1TFS34.100-35-4-6", "14", False),
    "MBM-3.0-fogona-8a6797a117f-250324-U1TFS34.100-35-4-4f3b6f": ("U1TFS34.100-35-4", "14", False),
    "MBM-3.0-fogona-8a6797a117f-250324-U1TFS34.100-35-4-8-dd1b4": ("U1TFS34.100-35-4-8", "14", False),
    "MBM-3.0-fogona-8a6797a117f-250708-U1TFS34.100-35-14-1-2-2cb84": ("U1TFS34.100-35-14-1-2", "14", False),
    "MBM-3.0-fogona-8a6797a117f-250708-U1TFS34.100-35-5-5-1-ffa7d2": ("U1TFS34.100-35-5-5-1", "14", False),
    "MBM-3.0-fogona-8a6797a117f-250831-U1TFS34.100-35-14-1-4-1ab43": ("U1TFS34.100-35-14-1-4", "14", False),
    "MBM-3.0-fogona-8a6797a117f-250831-U1TFS34.100-35-5-5-2-431a6": ("U1TFS34.100-35-5-5-2", "14", False),
    "MBM-3.0-fogona-a467e03d073d-260622-U1TFS34.100-35-5-5-8-5f991a": ("U1TFS34.100-35-5-5-8", "14", False),
    "MBM-3.0-fogona-a467e03d073d-260924-U1TFS34.100-35-5-5-11-a8ffb5": ("U1TFS34.100-35-5-5-11", "14", False),
    "MBM-3.0-fogona-c4cd6cf87739-260723-U1TFS34.100-35-14-1-21-e7791": ("U1TFS34.100-35-14-1-21", "14", False),
    "MBM-3.0-fogona-c4cd6cf87739-260924-U1TFS34.100-35-14-1-23-b60dc8": ("U1TFS34.100-35-14-1-23", "14", False),
}


def device_verdict(securestate: Optional[str], mbm: Optional[str],
                   product: Optional[str]) -> str:
    """Classify a scanned device.

    Returns one of: wrong_device, unlocked, bad_state, tested,
    checked_untested, unknown_bootloader.
    """
    if not product or product not in ACCEPTED_PRODUCTS:
        return "wrong_device"
    if securestate == "flashing_unlocked":
        return "unlocked"
    if securestate != "oem_locked":
        return "bad_state"
    allowed = ALLOWED_MBM.get(mbm or "")
    if allowed and allowed[2]:
        return "tested"
    if allowed:
        return "checked_untested"
    return "unknown_bootloader"
