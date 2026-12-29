#!/bin/sh
# The system is verified, so faults have to be built in and are started with a file
case "$(rugix-ctrl system info)" in
    *'"activeGroup":"a","defaultGroup":"a"'* | *'"activeGroup":"b","defaultGroup":"b"'*) exit 0 ;;
esac
case "$(cat /data/test/fault)" in
    crash) exit 1 ;;
    freeze) sleep 5; kill -SEGV 1 ;;
esac
