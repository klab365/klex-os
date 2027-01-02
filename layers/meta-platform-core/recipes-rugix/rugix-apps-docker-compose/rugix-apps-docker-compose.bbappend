# Persistent directories in /var/lib do not work with a read-only system, see klex.image.persist_errors.
# The data of Docker is in /run/rugix/state instead, see daemon.json.
do_install:append() {
    rm ${D}${sysconfdir}/rugix/state/docker.toml
    rmdir ${D}${sysconfdir}/rugix/state ${D}${sysconfdir}/rugix
}
CONFFILES:${PN} = ""
