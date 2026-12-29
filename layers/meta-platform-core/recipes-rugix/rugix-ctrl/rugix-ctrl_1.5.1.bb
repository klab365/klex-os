SUMMARY = "Rugix Ctrl (release binary)"
RUGIX_BINARY = "rugix-ctrl"
require recipes-rugix/rugix-binaries/rugix-binaries.inc

RDEPENDS:${PN} += "ca-certificates"
INSANE_SKIP:${PN} += "already-stripped"
