"""Forward the Docker bridge address to servers that listen on 127.0.0.1.

Ollama listens on 127.0.0.1:11434. Qwen 3.8 listens on 127.0.0.1:18765.
The API container reaches this machine as host.docker.internal, which is the
docker0 address (172.17.0.1 here). This process listens on that address and
forwards each connection.
"""

import socket
import sys
import threading

FORWARDS = (
    (("172.17.0.1", 11434), ("127.0.0.1", 11434)),
    (("172.17.0.1", 18765), ("127.0.0.1", 18765)),
)


def _pipe(source: socket.socket, dest: socket.socket) -> None:
    try:
        while True:
            data = source.recv(65536)
            if not data:
                break
            dest.sendall(data)
    except OSError:
        pass
    finally:
        for sock, how in ((source, socket.SHUT_RD), (dest, socket.SHUT_WR)):
            try:
                sock.shutdown(how)
            except OSError:
                pass


def _handle(client: socket.socket, target: tuple[str, int]) -> None:
    try:
        upstream = socket.create_connection(target, timeout=10)
        upstream.settimeout(None)
    except OSError as exc:
        print(f"bridge: {target[0]}:{target[1]} upstream {exc}", flush=True)
        client.close()
        return
    threading.Thread(target=_pipe, args=(client, upstream), daemon=True).start()
    _pipe(upstream, client)
    client.close()
    upstream.close()


def _serve(listen: tuple[str, int], target: tuple[str, int]) -> None:
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(listen)
    server.listen(64)
    print(f"bridge {listen[0]}:{listen[1]} -> {target[0]}:{target[1]}", flush=True)
    while True:
        client, _addr = server.accept()
        threading.Thread(target=_handle, args=(client, target), daemon=True).start()


def main() -> None:
    started = 0
    for listen, target in FORWARDS:
        try:
            probe = socket.socket()
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(listen)
            probe.close()
        except OSError as exc:
            print(f"bridge skipped {listen[0]}:{listen[1]}: {exc}", flush=True)
            continue
        threading.Thread(target=_serve, args=(listen, target), daemon=True).start()
        started += 1
    if started == 0:
        print("bridge failed: no listener started", file=sys.stderr)
        sys.exit(1)
    threading.Event().wait()


if __name__ == "__main__":
    try:
        main()
    except OSError as exc:
        print(f"bridge failed: {exc}", file=sys.stderr)
        sys.exit(1)
