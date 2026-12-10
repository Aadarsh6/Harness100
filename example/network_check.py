import socket
import time

HOST = "generativelanguage.googleapis.com"
PORT = 443

start = time.perf_counter()

addresses = socket.getaddrinfo(
    HOST,
    PORT,
    type=socket.SOCK_STREAM
)

print("DNS lookup:", round(time.perf_counter() - start, 2), "s")
print("Addresses found:", len(addresses))

print("\nTesting individual addresses...\n")

for family, socktype, proto, _, address in addresses:

    version = (
        "IPv6" if family == socket.AF_INET6
        else "IPv4"
    )

    start = time.perf_counter()

    try:
        with socket.socket(family, socktype, proto) as sock:

            sock.settimeout(2)
            sock.connect(address)

            elapsed = time.perf_counter() - start

            print(
                version,
                address[0],
                "SUCCESS",
                round(elapsed, 3),
                "s",
                flush=True
            )

    except OSError as error:

        print(
            version,
            address[0],
            "FAILED",
            type(error).__name__,
            round(time.perf_counter() - start, 3),
            "s",
            flush=True
        )