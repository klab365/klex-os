# Only the prefix, klex-hostname adds the device suffix at boot.
hostname = "${KLEX_HOSTNAME_PREFIX}"

# Login banner (/etc/issue) shows the product
DISTRO_NAME = "${KLEX_PRODUCT_NAME}"
DISTRO_VERSION = "${KLEX_PRODUCT_VERSION}"
