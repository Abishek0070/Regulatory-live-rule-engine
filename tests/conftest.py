"""Block accidental external traffic before test modules import application code."""

import ipaddress
import socket

import psycopg


_connect = socket.socket.connect


def offline_socket(self, address):
    if isinstance(address, tuple):
        try:
            if not ipaddress.ip_address(address[0]).is_loopback:
                raise RuntimeError("External connections are disabled in offline tests")
        except ValueError:
            raise RuntimeError("DNS connections are disabled in offline tests") from None
    return _connect(self, address)


def offline_database(*_args, **_kwargs):
    raise RuntimeError("Database connections are disabled in offline tests")


socket.socket.connect = offline_socket
psycopg.connect = offline_database
