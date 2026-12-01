import json
import socket
import sys
import time
from pathlib import Path

from flux_sdk import Plugin
from flux_sdk.network import System
from flux_sdk.rpc import Request, Response
from pydantic import BaseModel

plugin = Plugin("com.unofficialsancad.SancadExtractorBridge")


def dealWithRequest(request: bytes) -> System:
    request_str = request.decode("utf-8")

    res = Response.model_validate_json(request_str)

    if not res.result:
        raise Exception(f"Failed. {res.error}")

    return res.result


def try_connect():
    host = "127.0.0.1"
    port = 8080

    max_attempts = 3
    interval_secs = 5

    for attempt in range(max_attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client_socket:
            try:
                plugin.logger.info(
                    f"Trying to connect to {host}:{port} (Attempt {attempt + 1}/{max_attempts})..."
                )
                client_socket.connect((host, port))

                plugin.logger.info(f"Connection with {host}:{port} done.")

                while True:
                    payload = '{"id": "request-123", "method": "extract_data"}\n'
                    client_socket.sendall(payload.encode("utf-8"))

                    response_bytes: bytes = client_socket.recv(1024)

                    if not response_bytes:
                        plugin.logger.info("EOF from client socket")
                        break

                    return dealWithRequest(response_bytes)

            except (ConnectionRefusedError, TimeoutError, OSError) as e:
                print(f"[WARNING]: Failed to Connect. Reason: {e}")

                if attempt < max_attempts - 1:
                    print(f"A new attempt will run after {interval_secs}s.")
                    time.sleep(interval_secs)
                else:
                    print(
                        "No connection could be done. Exiting the script...",
                        file=sys.stderr,
                    )
                    raise TcpConnectionError("No connection could be established.")


@plugin.method("start_extraction")
def start():
    try_connect()


if __name__ == "__main__":
    plugin.start()


class TcpConnectionError(Exception):
    """Raised when a TCP connection cannot be established or maintened."""
