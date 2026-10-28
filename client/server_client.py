"""
Thin HTTP client for the Maya server's text-only `/query` and `/health`
endpoints. Used as the offline-fallback path when the streaming WebSocket
and `/ask_audio` paths are both unavailable.

Lifted out of client.py so the main file can stay focused on the I/O
loop (and so server-touching tests don't have to import all of client).
"""
from __future__ import annotations

import logging

import requests

log = logging.getLogger("maya-client")


class MayaServerClient:
    def __init__(self, host: str, port: int):
        self.base_url = f"http://{host}:{port}"
        self.query_url = f"{self.base_url}/query"

    def health_check(self) -> bool:
        try:
            r = requests.get(f"{self.base_url}/health", timeout=5)
            return r.status_code == 200
        except Exception:
            return False

    def ask(self, query: str) -> str:
        try:
            resp = requests.post(
                self.query_url,
                json={"query": query},
                timeout=60,
            )
            resp.raise_for_status()
            return resp.json().get("response", "I could not get a response.")
        except requests.exceptions.ConnectionError:
            return "Sorry, I cannot reach the Maya server right now. Please check the connection."
        except requests.exceptions.Timeout:
            return "Sorry, the server took too long to respond. Please try again."
        except Exception as e:
            log.error(f"Server error: {e}")
            return "Sorry, something went wrong. Please try again."
