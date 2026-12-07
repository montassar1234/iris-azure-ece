"""Exécuter avec python -m pytest. Azurite et l'API tournent sur des ports éphémères."""
import base64
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import azure.functions as func
import pytest
import requests
from azure.data.tables import TableClient
from azure.storage.blob import BlobServiceClient
from azure.storage.queue import QueueClient, TextBase64DecodePolicy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "functions"))
import function_app as pipeline  # noqa: E402


def free_ports():
    sockets = [socket.socket() for _ in range(4)]
    try:
        for sock in sockets:
            sock.bind(("127.0.0.1", 0))
        return [sock.getsockname()[1] for sock in sockets]
    finally:
        for sock in sockets:
            sock.close()


def test_local_event_to_dashboard(tmp_path, monkeypatch):
    azurite = shutil.which("azurite.cmd" if os.name == "nt" else "azurite")
    if not azurite:
        pytest.skip("Installer Azurite pour le test d’intégration")
    blob_port, queue_port, table_port, api_port = free_ports()
    key = base64.b64encode(secrets.token_bytes(32)).decode()
    base = "http://127.0.0.1"
    connection = (f"DefaultEndpointsProtocol=http;AccountName=irislocal;AccountKey={key};"
                  f"BlobEndpoint={base}:{blob_port}/irislocal;QueueEndpoint={base}:{queue_port}/irislocal;"
                  f"TableEndpoint={base}:{table_port}/irislocal;")
    monkeypatch.setenv("LOCAL_STORAGE", connection)
    monkeypatch.setenv("API_URL", f"{base}:{api_port}")
    monkeypatch.delenv("COSMOS_ENDPOINT", raising=False)
    for client in (pipeline.storage, pipeline.queue, pipeline.database):
        client.cache_clear()
    # Lancer Node directement sous Windows permet d'arrêter le bon processus.
    command = [azurite]
    if os.name == "nt":
        command = ["node", str(Path(azurite).parent / "node_modules/azurite/dist/src/azurite.js")]
    emulator = subprocess.Popen([*command, "--silent", "--skipApiVersionCheck", "--location", str(tmp_path),
                                 "--blobPort", str(blob_port), "--queuePort", str(queue_port),
                                 "--tablePort", str(table_port)], env={**os.environ, "AZURITE_ACCOUNTS": "irislocal:" + key})
    api = subprocess.Popen([sys.executable, "-m", "uvicorn", "api.main:app", "--port", str(api_port)])
    try:
        for port in (table_port, api_port):
            for _ in range(300):
                assert emulator.poll() is None and api.poll() is None, "Un serveur local s'est arrêté"
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                        break
                except OSError:
                    time.sleep(0.3)
            else:
                pytest.fail(f"Le serveur local sur le port {port} ne répond pas")
        blobs = BlobServiceClient.from_connection_string(connection)
        for name in ("input", "output", "rejected"):
            blobs.create_container(name)
        table = TableClient.from_connection_string(connection, "inferences")
        table.create_table()
        queue = QueueClient.from_connection_string(connection, pipeline.QUEUE, message_decode_policy=TextBase64DecodePolicy())
        queue.create_queue()
        for filename, body in [("valide.json", b'{"features":[5.1,3.5,1.4,0.2]}'), ("rejet.json", b"[]")]:
            props = blobs.get_blob_client("input", filename).upload_blob(body)
            event = func.EventGridEvent(id=filename, data={"eTag": props["etag"]}, topic="local",
                              subject="/blobServices/default/containers/input/blobs/" + filename,
                              event_type="Microsoft.Storage.BlobCreated", event_time=datetime.now(timezone.utc),
                              data_version="1")
            pipeline.dispatcher(event)
        messages = queue.peek_messages(max_messages=2)
        assert len(messages) == 1
        message = json.loads(messages[0].content)
        pipeline.process(message)
        pipeline.process(message)
        response = pipeline.recent(func.HttpRequest(method="GET", url="/api/recent", body=b""))
        results = json.loads(response.get_body())
        assert len(results) == 1 and results[0]["prediction"] == "setosa"
        assert results[0]["modelMs"] < 1000
        assert len(list(blobs.get_container_client("output").list_blobs())) == 1
        rejected = list(blobs.get_container_client("rejected").list_blobs(include=["metadata"]))
        assert len(rejected) == 1 and rejected[0].metadata["reason"] == "schema"
        assert requests.get(f"{base}:{api_port}/metrics", timeout=5).json()["calls"] == 1
    finally:
        for proc in (api, emulator):
            proc.terminate()
            proc.wait(timeout=15)
        for client in (pipeline.storage, pipeline.queue, pipeline.database):
            client.cache_clear()
