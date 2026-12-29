require klex-kernel.inc

# Optional features of linux-yocto are applied after our files and would turn the
# firewall back into modules
KERNEL_EXTRA_FEATURES = ""
