import json
import random
import socket
import sys
import time
from pathlib import Path

from flux_sdk import Plugin
from flux_sdk.network import System
from flux_sdk.rpc import Request, Response
from pydantic import BaseModel
from pydantic.type_adapter import TypeAdapter
from typing_extensions import Text

import extractor
from extractor import ENTITY_LIST_ADAPTER, PlantRnDto, TextEntity, addRNToNetwork

plugin = Plugin("com.unofficialsancad.SancadExtractorBridge")


class TcpConnectionError(Exception):
    """Raised when a TCP connection cannot be established or maintened."""


def _recv_line(sock: socket.socket, chunk_size: int = 4096) -> bytes:
    buffer = bytearray()
    while True:
        chunk = sock.recv(chunk_size)
        if not chunk:
            break
        buffer.extend(chunk)
        if b"\n" in buffer:
            line, _, _ = buffer.partition(b"\n")
            return bytes(line)
    return bytes(buffer)


def buildNetworkSystem(response: bytes) -> System:
    response_str = response.decode("utf-8")

    res = Response.model_validate_json(response_str)

    if not res.result:
        raise Exception(f"Failed. {res.error}")

    entities = ENTITY_LIST_ADAPTER.validate_json(res.result)

    return extractor.convert(entities)


def try_connect(timeout_secs: float = 30.0, retry_interval: float = 0.5) -> System:
    host = "127.0.0.1"
    port = 8080
    deadline = time.monotonic() + timeout_secs
    attempt = 0

    while True:
        attempt += 1
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            plugin.logger.error(
                f"No connection could be established within {timeout_secs}s."
            )
            raise TcpConnectionError(
                f"No connection could be established within {timeout_secs}s."
            )

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.settimeout(min(2.0, remaining))
            try:
                plugin.logger.info(
                    f"Listening on {host}:{port} (Attempt {attempt}, "
                    f"{remaining:.1f}s remaining)..."
                )
                s.bind((host, port))
                s.listen(1)

                conn, addr = s.accept()

                with conn:
                    # Aguarda até o restante do prazo total para receber a resposta do CAD
                    conn.settimeout(max(1.0, deadline - time.monotonic()))
                    plugin.logger.info(f"Connection by {addr}.")

                    payload = '{"id": "request-123", "method": "extract_data"}\n'
                    conn.sendall(payload.encode("utf-8"))

                    response_bytes = _recv_line(conn)
                    if not response_bytes:
                        plugin.logger.info("EOF from client socket")
                        raise TcpConnectionError("Empty response from client.")

                    network = buildNetworkSystem(response_bytes)

                    plugin.logger.info("Chamando Funcao GETRN")

                    # Get RN
                    payload = '{"id": "request-123", "method": "get_rn"}\n'
                    conn.sendall(payload.encode("utf-8"))

                    plugin.logger.info("Funcao GETRN enviada")

                    response_bytes = _recv_line(conn)
                    if not response_bytes:
                        plugin.logger.info("EOF from client socket")
                        raise TcpConnectionError("Empty response from client.")

                    plugin.logger.info("Resposta de GTRN recebida")

                    response_str = response_bytes.decode("utf-8")

                    res = Response.model_validate_json(response_str)

                    if res.result:
                        listAdapter = TypeAdapter(list[PlantRnDto])
                        data = listAdapter.validate_json(res.result)
                        addRNToNetwork(network, data)

                    return network

            except (ConnectionRefusedError, TimeoutError, OSError) as e:
                plugin.logger.warning(
                    f"Attempt {attempt} failed ({type(e).__name__}): {e}"
                )
                remaining_after = deadline - time.monotonic()
                if remaining_after > 0:
                    sleep_for = min(retry_interval, remaining_after)
                    time.sleep(sleep_for)


@plugin.method("start_extraction")
def start():
    return try_connect()


if __name__ == "__main__":
    plugin.start()
