"""Trois fonctions indépendantes, une seule application Flex Consumption."""
import hashlib
import json
import logging
import math
import os
from functools import lru_cache

import azure.functions as func
import requests
from azure.core import MatchConditions
from azure.core.exceptions import ResourceExistsError, ResourceModifiedError, ResourceNotFoundError
from azure.cosmos import CosmosClient
from azure.data.tables import TableClient, UpdateMode
from azure.identity import DefaultAzureCredential
from azure.storage.blob import BlobServiceClient, ContentSettings
from azure.storage.queue import QueueClient, TextBase64EncodePolicy

app = func.FunctionApp()
http = requests.Session()
MAX_BYTES = 65536
QUEUE = "inference-requests"


@lru_cache
def credential():
    return DefaultAzureCredential()


@lru_cache
def storage():
    if os.getenv("LOCAL_STORAGE"):
        return BlobServiceClient.from_connection_string(os.environ["LOCAL_STORAGE"])
    return BlobServiceClient(f"https://{os.environ['STORAGE_NAME']}.blob.core.windows.net", credential())


@lru_cache
def queue():
    options = {"message_encode_policy": TextBase64EncodePolicy()}
    if os.getenv("LOCAL_STORAGE"):
        return QueueClient.from_connection_string(os.environ["LOCAL_STORAGE"], QUEUE, **options)
    return QueueClient(f"https://{os.environ['STORAGE_NAME']}.queue.core.windows.net",
                       QUEUE, credential(), **options)


@lru_cache
def database():
    if os.getenv("COSMOS_ENDPOINT"):
        client = CosmosClient(os.environ["COSMOS_ENDPOINT"], credential=credential())
        return client.get_database_client("pipeline").get_container_client("inferences")
    if os.getenv("LOCAL_STORAGE"):
        return TableClient.from_connection_string(os.environ["LOCAL_STORAGE"], "inferences")
    return TableClient(f"https://{os.environ['STORAGE_NAME']}.table.core.windows.net",
                       "inferences", credential=credential())


def validate(raw):
    item = json.loads(raw)
    if not isinstance(item, dict) or set(item) != {"features"}:
        raise ValueError("schema")
    values = item["features"]
    if not isinstance(values, list) or len(values) != 4:
        raise ValueError("four_measures_required")
    if not all(type(v) in (float, int) and 0 < v <= 30 and math.isfinite(v) for v in values):
        raise ValueError("invalid_measure")
    return item


def input_version(name, etag):
    # Un événement peut arriver après un second dépôt portant le même nom.
    blob = storage().get_blob_client("input", name)
    try:
        props = blob.get_blob_properties(etag=etag, match_condition=MatchConditions.IfNotModified)
    except (ResourceModifiedError, ResourceNotFoundError):
        versions = storage().get_container_client("input").list_blobs(name_starts_with=name, include=["versions"])
        for version in versions:
            if version.name == name and version.etag.strip('"') == etag.strip('"'):
                return storage().get_blob_client("input", name, version_id=version.version_id), version.size
        raise
    if props.version_id:
        blob = storage().get_blob_client("input", name, version_id=props.version_id)
    return blob, props.size


def identifier(name, etag):
    return hashlib.sha256(f"{name}\0{etag}".encode()).hexdigest()


@app.event_grid_trigger(arg_name="event")
def dispatcher(event: func.EventGridEvent):
    prefix = "/blobServices/default/containers/input/blobs/"
    if event.event_type != "Microsoft.Storage.BlobCreated" or not event.subject.startswith(prefix):
        return
    name = event.subject[len(prefix):]
    etag = '"' + event.get_json()["eTag"].strip('"') + '"'
    blob, size = input_version(name, etag)
    try:
        if not name.lower().endswith(".json"):
            raise ValueError("extension")
        if size > MAX_BYTES:
            raise ValueError("size_limit")
        data = blob.download_blob(etag=etag, match_condition=MatchConditions.IfNotModified).readall()
        flower = validate(data)
    except (ValueError, UnicodeError, RecursionError) as err:
        # Copie côté stockage, y compris pour un fichier trop grand pour la fonction.
        reason = str(err) if type(err) is ValueError and str(err) in {
            "schema", "four_measures_required", "invalid_measure", "extension", "size_limit"
        } else "invalid_json"
        target = storage().get_blob_client("rejected", identifier(name, etag))
        target.start_copy_from_url(blob.url, metadata={"reason": reason},
                                   source_etag=etag, source_match_condition=MatchConditions.IfNotModified)
        logging.info("IRIS_REJECT %s %s", name, reason)
        return
    # Les quatre mesures validées voyagent avec l'ETag. Une réécriture du blob
    # ne peut donc pas modifier ce que le worker donnera au modèle.
    message = {"fileName": name, "etag": etag, "size": size,
               "timestamp": event.event_time.isoformat(), "features": flower["features"]}
    queue().send_message(json.dumps(message))


def process(message):
    name, etag = message["fileName"], message["etag"]
    result_id = identifier(name, etag)
    output = storage().get_blob_client("output", result_id + ".json")
    # Le premier résultat écrit fait foi, même si deux workers reçoivent le doublon.
    try:
        result = json.loads(output.download_blob().readall())
    except ResourceNotFoundError:
        response = http.post(os.environ["API_URL"].rstrip("/") + "/predict",
                             json={"features": message["features"]}, timeout=(5, 45))
        response.raise_for_status()
        result = {**message, **response.json(), "id": result_id}
        try:
            output.upload_blob(json.dumps(result), overwrite=False,
                               content_settings=ContentSettings(content_type="application/json"))
        except ResourceExistsError:
            result = json.loads(output.download_blob().readall())
    # Une reprise répare également une interruption entre le blob et la base.
    meta = {key: result[key] for key in ("id", "timestamp", "fileName", "prediction",
                                         "confidence", "version", "modelMs")}
    if os.getenv("COSMOS_ENDPOINT"):
        database().upsert_item(meta)
    else:
        database().upsert_entity({"PartitionKey": "iris", "RowKey": result_id, **meta}, mode=UpdateMode.REPLACE)
    logging.info("IRIS_DONE %s", json.dumps(meta, ensure_ascii=True))


@app.queue_trigger(arg_name="msg", queue_name=QUEUE, connection="AzureWebJobsStorage")
def worker(msg: func.QueueMessage):
    # Une exception reste visible au runtime, qui gère les 5 tentatives et la file poison.
    process(json.loads(msg.get_body()))


@app.route(route="recent", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
def recent(req: func.HttpRequest) -> func.HttpResponse:
    fields = ("id", "fileName", "timestamp", "prediction", "confidence", "version", "modelMs")
    if os.getenv("COSMOS_ENDPOINT"):
        rows = database().query_items("SELECT TOP 20 * FROM c ORDER BY c.timestamp DESC",
                                      enable_cross_partition_query=True)
    else:
        # Table Storage n'ordonne que par ses clés. Le volume de la démo tient en mémoire.
        rows = sorted(database().query_entities("PartitionKey eq 'iris'"), key=lambda r: r["timestamp"],
                      reverse=True)[:20]
    payload = [{key: row[key] for key in fields} for row in rows]
    return func.HttpResponse(json.dumps(payload), mimetype="application/json",
                             headers={"Cache-Control": "no-store"})
