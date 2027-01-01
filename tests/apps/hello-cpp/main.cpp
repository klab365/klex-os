// Test app in C++: a small HTTP server that asks systemd for the installed apps over D-Bus.
#include <arpa/inet.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <systemd/sd-bus.h>
#include <systemd/sd-daemon.h>
#include <unistd.h>

#include <cstdio>
#include <memory>
#include <stdexcept>
#include <string>
#include <system_error>

constexpr uint16_t port = 8080;

struct Unref {
    void operator()(sd_bus* bus) const { sd_bus_flush_close_unref(bus); }
    void operator()(sd_bus_message* message) const { sd_bus_message_unref(message); }
};
using Bus = std::unique_ptr<sd_bus, Unref>;
using Message = std::unique_ptr<sd_bus_message, Unref>;

// sd-bus returns negative error numbers
int check(int result, const char* what) {
    if (result < 0) throw std::system_error(-result, std::generic_category(), what);
    return result;
}

// Same as: busctl call org.freedesktop.systemd1 /org/freedesktop/systemd1
//          org.freedesktop.systemd1.Manager ListUnitsByPatterns asas 0 1 'rugix-app-*'
std::string installed_apps() {
    sd_bus* opened = nullptr;
    check(sd_bus_open_system(&opened), "connect to D-Bus");
    Bus bus(opened);

    sd_bus_message* answer = nullptr;
    check(sd_bus_call_method(bus.get(), "org.freedesktop.systemd1", "/org/freedesktop/systemd1",
                             "org.freedesktop.systemd1.Manager", "ListUnitsByPatterns", nullptr, &answer,
                             "asas", 0, 1, "rugix-app-*"),
          "ask systemd");
    Message message(answer);

    std::string text;
    check(sd_bus_message_enter_container(answer, 'a', "(ssssssouso)"), "read the answer");
    const char *name, *description, *load, *active, *sub, *following, *path, *job_type, *job_path;
    uint32_t job;
    while (check(sd_bus_message_read(answer, "(ssssssouso)", &name, &description, &load, &active, &sub, &following,
                                     &path, &job, &job_type, &job_path),
                 "read a unit") > 0)
        text += std::string(name) + " " + active + "\n";
    return text;
}

void answer(int client) {
    // A client that sends nothing must not block the others
    timeval timeout{2, 0};
    setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof timeout);
    setsockopt(client, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof timeout);
    char request[4096];
    if (recv(client, request, sizeof request, 0) <= 0) return;

    std::string status = "200 OK", body = "hello from C++, version " VERSION "\n";
    try {
        body += installed_apps();
    } catch (const std::exception& error) {
        status = "500 Internal Server Error";
        body = std::string(error.what()) + "\n";
        fprintf(stderr, "%s", body.c_str());
    }
    const std::string response = "HTTP/1.0 " + status + "\r\nContent-Type: text/plain\r\nContent-Length: " +
                                 std::to_string(body.size()) + "\r\n\r\n" + body;
    for (size_t sent = 0; sent < response.size();) {
        const ssize_t n = send(client, response.data() + sent, response.size() - sent, MSG_NOSIGNAL);
        if (n <= 0) return;
        sent += n;
    }
}

int main() try {
    const int server = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
    const int on = 1;
    setsockopt(server, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
    // Only reachable on the device itself. There is no login, so do not open it to the network.
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_port = htons(port);
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (server < 0 || bind(server, reinterpret_cast<sockaddr*>(&address), sizeof address) || listen(server, 16))
        throw std::system_error(errno, std::generic_category(), "listen");

    installed_apps();  // Not ready if D-Bus does not work
    printf("hello from C++, version " VERSION ", port %d\n", port);
    fflush(stdout);
    sd_notify(0, "READY=1");

    for (;;) {
        const int client = accept4(server, nullptr, nullptr, SOCK_CLOEXEC);
        if (client < 0) continue;
        answer(client);
        close(client);
    }
} catch (const std::exception& error) {
    fprintf(stderr, "%s\n", error.what());
    return 1;
}
