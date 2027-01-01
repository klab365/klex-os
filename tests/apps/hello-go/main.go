// Test app for "mise run test:qemu", built as static program.
package main

import (
	"fmt"
	"net"
	"os"
	"os/signal"
	"path/filepath"
	"syscall"
)

// Set with -ldflags. "broken" stops before the app is ready.
var version = "dev"

func main() {
	fmt.Println("hello from version", version)
	if version == "broken" {
		os.Exit(1)
	}
	if err := os.WriteFile(filepath.Join(os.Getenv("DATA_DIR"), "version"), []byte(version), 0o644); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	// Tells systemd that the app is ready. Only then the update is successful.
	conn, err := net.Dial("unixgram", os.Getenv("NOTIFY_SOCKET"))
	if err == nil {
		_, err = conn.Write([]byte("READY=1"))
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	stop := make(chan os.Signal, 1)
	signal.Notify(stop, syscall.SIGTERM)
	<-stop
}
