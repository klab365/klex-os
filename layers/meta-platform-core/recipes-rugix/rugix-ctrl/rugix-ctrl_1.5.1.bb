SUMMARY = "Rugix Ctrl (release binary)"
RUGIX_BINARY = "rugix-ctrl"
require recipes-rugix/rugix-binaries/rugix-binaries.inc

# The Rust libraries in the program, the list is part of the release
CYCLONEDX_EXTRA_BOM_FILES = "${S}/rugix-ctrl.cdx.json"
# The package can come from the cache, then nothing else unpacks the file
do_populate_cyclonedx[depends] += "${PN}:do_unpack"

RDEPENDS:${PN} += "ca-certificates"
INSANE_SKIP:${PN} += "already-stripped"
