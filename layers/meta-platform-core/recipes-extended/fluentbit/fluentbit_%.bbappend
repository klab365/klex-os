FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

# Without it, Fluent Bit crashes on arm64 CPUs with BTI
SRC_URI:append:klex = " file://0001-libco-aarch64-use-ret.patch"

# Only used by klex-telemetry. Without the many plugins for clouds and databases it is
# much smaller. A product adds more with EXTRA_OECMAKE:append = " -DFLB_IN_...=ON".
# The other options stay, they do not compile in every combination. The HTTP server is
# turned off in telemetry.yaml.
PACKAGECONFIG:append:klex = " minimal"

KLEX_FLUENTBIT_PLUGINS = "\
    IN_SYSTEMD IN_NODE_EXPORTER_METRICS IN_FLUENTBIT_METRICS IN_PROMETHEUS_SCRAPE IN_PROMETHEUS_TEXTFILE \
    IN_OPENTELEMETRY IN_STATSD IN_MQTT IN_TAIL IN_EMITTER IN_LIB IN_STORAGE_BACKLOG \
    PROCESSOR_CONTENT_MODIFIER PROCESSOR_OPENTELEMETRY_ENVELOPE PROCESSOR_LABELS PROCESSOR_METRICS_SELECTOR \
    FILTER_GREP FILTER_MODIFY FILTER_PARSER FILTER_RECORD_MODIFIER \
    OUT_OPENTELEMETRY OUT_LIB OUT_NULL OUT_STDOUT \
"
EXTRA_OECMAKE:append:klex = " ${@' '.join('-DFLB_%s=ON' % p for p in d.getVar('KLEX_FLUENTBIT_PLUGINS').split())}"

# klex-telemetry has its own service
SYSTEMD_AUTO_ENABLE:${PN}:klex = "disable"
