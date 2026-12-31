SUMMARY = "Card that writes a bootloader with the boot key into the EEPROM of the Raspberry Pi 4"
DESCRIPTION = "The bootloader then only starts a boot.img that is signed with KLEX_BOOT_KEY. \
Nothing is burned into the chip, the official recovery card undoes it."
LICENSE = "BSD-3-Clause & Broadcom-RPi"
LIC_FILES_CHKSUM = "file://LICENSE;md5=a6c5149578a16272119f3f9c13d6549b"

SRC_URI = "git://github.com/raspberrypi/rpi-eeprom.git;protocol=https;branch=master file://bootconf.txt"
SRCREV = "47a606a66c49b27ab0b2e0eeb94b83af7c2dfb0b"
PV = "2026.11.17"

COMPATIBLE_MACHINE = "raspberrypi4"
PACKAGE_ARCH = "${MACHINE_ARCH}"

inherit nopackages deploy python3native

DEPENDS = "python3-pycryptodomex-native openssl-native dosfstools-native mtools-native"

do_configure[noexec] = "1"
do_install[noexec] = "1"

EEPROM = "${S}/firmware-2711/latest"

do_compile() {
    cd ${B}
    rm -rf card card.fat klex-bootloader.img
    install -d card

    # Signed configuration and public key, see update-pieeprom.sh of raspberrypi/usbboot
    grep -v '^#' ${UNPACKDIR}/bootconf.txt > bootconf.txt
    echo "BOOT_UART=${@'1' if d.getVar('KLEX_BUILD_TYPE') == 'dev' else '0'}" >> bootconf.txt
    openssl rsa -in "${KLEX_BOOT_KEY}" -pubout -out public.pem
    openssl dgst -sha256 -sign "${KLEX_BOOT_KEY}" -out bootconf.rsa bootconf.txt
    {
        sha256sum bootconf.txt | cut -d' ' -f1
        echo "ts: ${SOURCE_DATE_EPOCH}"
        echo "rsa2048: $(python3 -c 'print(open("bootconf.rsa", "rb").read().hex())')"
    } > bootconf.sig
    python3 ${S}/rpi-eeprom-config --config bootconf.txt --digest bootconf.sig --pubkey public.pem \
        --out card/pieeprom.bin ${EEPROM}/pieeprom-2026-11-17.bin
    { sha256sum card/pieeprom.bin | cut -d' ' -f1; echo "ts: ${SOURCE_DATE_EPOCH}"; } > card/pieeprom.sig
    install -m 0644 ${EEPROM}/recovery.bin card/
    # Nothing else belongs in here: some options change the chip and cannot be undone
    echo "uart_2ndstage=1" > card/config.txt

    # The ROM only reads the first FAT partition: MBR, then FAT32 at 1 MiB
    mkdosfs -F 32 -s 1 -n BOOTLOADER -C card.fat 65536
    mcopy -i card.fat card/* ::/
    python3 - << 'PY'
import struct
size = 64 * 1024 * 1024
mbr = bytearray(1024 * 1024)
mbr[446:462] = struct.pack("<B3sB3sII", 0, b"\xfe\xff\xff", 0x0c, b"\xfe\xff\xff", 2048, size // 512)
mbr[510:512] = b"\x55\xaa"
with open("klex-bootloader.img", "wb") as out, open("card.fat", "rb") as fat:
    out.write(mbr + fat.read())
PY
}
do_compile[file-checksums] += "${KLEX_BOOT_KEY}:True"
do_compile[vardeps] += "KLEX_BUILD_TYPE"

do_deploy() {
    install -m 0644 ${B}/klex-bootloader.img ${DEPLOYDIR}/
    # For the first partition of the image. With the name .upd, recovery.bin renames itself
    # after the update and restarts, so that it happens only once.
    install -d ${DEPLOYDIR}/klex-bootloader
    install -m 0644 ${B}/card/recovery.bin ${B}/card/pieeprom.sig ${DEPLOYDIR}/klex-bootloader/
    install -m 0644 ${B}/card/pieeprom.bin ${DEPLOYDIR}/klex-bootloader/pieeprom.upd
}
addtask deploy after do_compile before do_build
