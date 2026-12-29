// First program after the kernel, part of the signed boot image. Opens the system
// partition with dm-verity and starts rugix-ctrl from it. The root hash comes from
// /verity in the same signed image, so a changed system cannot be started.
#include <errno.h>
#include <fcntl.h>
#include <linux/dm-ioctl.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <unistd.h>

#define NAME "klex-system"
#define INIT "/usr/bin/rugix-ctrl"
#define WAIT_SECONDS 30

static void die(const char *fmt, ...)
{
	char msg[256];
	int err = errno;
	va_list ap;
	va_start(ap, fmt);
	vsnprintf(msg, sizeof(msg), fmt, ap);
	// One write, so that kernel messages do not split it
	dprintf(2, "klex-init: %s: %s, resetting\n", msg, strerror(err));
	va_end(ap);
	sync();
	sleep(1);
	reboot(RB_AUTOBOOT); // back to the confirmed slot
	for (;;)
		pause();
}

static void read_file(const char *path, char *buf, size_t size)
{
	FILE *f = fopen(path, "r");
	size_t n = f ? fread(buf, 1, size - 1, f) : 0;
	if (!n)
		die("cannot read %s", path);
	buf[n] = 0;
	fclose(f);
}

static void root_device(char *dev, size_t size)
{
	char cmdline[4096];
	read_file("/proc/cmdline", cmdline, sizeof(cmdline));
	for (char *arg = strtok(cmdline, " \n"); arg; arg = strtok(NULL, " \n"))
		if (!strncmp(arg, "root=/dev/", 10)) {
			snprintf(dev, size, "%s", arg + 5);
			return;
		}
	errno = EINVAL;
	die("no root=/dev/... in the kernel command line");
}

static void dm(int fd, unsigned long cmd, struct dm_ioctl *io, unsigned int flags, const char *what)
{
	io->version[0] = 4;
	io->data_size = 4096;
	io->data_start = sizeof(*io);
	io->flags = flags;
	snprintf(io->name, sizeof(io->name), NAME);
	if (ioctl(fd, cmd, io) < 0)
		die("dm-verity: %s", what);
}

static void open_verity(const char *dev, char *node, size_t size)
{
	_Alignas(8) char buf[4096];
	struct dm_ioctl *io = (void *)buf;
	struct dm_target_spec *spec = (void *)(buf + sizeof(*io));
	char *params = (char *)(spec + 1);
	char verity[512], root[65], salt[65];
	unsigned long long blocks;

	read_file("/verity", verity, sizeof(verity));
	errno = EINVAL;
	if (sscanf(verity, "%llu %64s %64s", &blocks, root, salt) != 3)
		die("invalid /verity");

	int fd = open("/dev/mapper/control", O_RDWR | O_CLOEXEC);
	if (fd < 0)
		die("cannot open /dev/mapper/control");

	memset(buf, 0, sizeof(buf));
	dm(fd, DM_DEV_CREATE, io, 0, "create");
	snprintf(node, size, "/dev/dm-%u", minor(io->dev));

	memset(buf, 0, sizeof(buf));
	io->target_count = 1;
	spec->length = blocks * 8;
	strcpy(spec->target_type, "verity");
	// Data and hash tree are on the same partition, the tree follows the data
	snprintf(params, 1024, "1 %s %s 4096 4096 %llu %llu sha256 %s %s", dev, dev, blocks, blocks, root, salt);
	dm(fd, DM_TABLE_LOAD, io, DM_READONLY_FLAG, "load table");

	memset(buf, 0, sizeof(buf));
	dm(fd, DM_DEV_SUSPEND, io, 0, "resume");
	close(fd);
}

static void do_mount(const char *src, const char *dst, const char *type, unsigned long flags)
{
	if (mount(src, dst, type, flags, NULL))
		die("cannot mount %s", dst);
}

int main(void)
{
	char dev[128], node[64];

	mkdir("/dev", 0755);
	mkdir("/proc", 0755);
	mkdir("/root", 0755);
	do_mount("devtmpfs", "/dev", "devtmpfs", 0);
	int console = open("/dev/console", O_RDWR);
	if (console >= 0) {
		dup2(console, 0);
		dup2(console, 1);
		dup2(console, 2);
	}
	do_mount("proc", "/proc", "proc", 0);
	root_device(dev, sizeof(dev));
	umount("/proc");

	for (int i = 0; access(dev, F_OK); i++) {
		if (i == WAIT_SECONDS * 10)
			die("%s does not appear", dev);
		usleep(100000);
	}

	open_verity(dev, node, sizeof(node));
	do_mount(node, "/root", "ext4", MS_RDONLY);
	do_mount("/dev", "/root/dev", NULL, MS_MOVE);
	if (chdir("/root") || mount(".", "/", NULL, MS_MOVE, NULL) || chroot(".") || chdir("/"))
		die("cannot switch to the system");

	dprintf(1, "klex-init: %s verified by dm-verity\n", dev);
	// Ignores init= of the command line on purpose
	execl(INIT, INIT, NULL);
	die("cannot start " INIT);
}
