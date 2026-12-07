"""API d'inférence CPU. Le conteneur charge son modèle une fois au démarrage."""
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter
from typing import Annotated

import numpy as np
import onnxruntime as ort
from fastapi import FastAPI
from opentelemetry import metrics
from pydantic import BaseModel, ConfigDict, Field

if os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING"):
    from azure.monitor.opentelemetry import configure_azure_monitor
    configure_azure_monitor()

meter = metrics.get_meter("iris.api")
calls = meter.create_counter("iris.inferences", unit="1")
latency = meter.create_histogram("iris.model.duration", unit="ms")
model_path = Path(__file__).resolve().parents[1] / "model" / "model-1.0.0.onnx"


@asynccontextmanager
async def startup(app):
    start = perf_counter()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(os.getenv("MODEL_PATH", str(model_path)), options,
                                   providers=["CPUExecutionProvider"])
    app.state.model = session
    meta = session.get_modelmeta().custom_metadata_map
    app.state.classes = json.loads(meta["classes"])
    app.state.version = meta["version"]
    app.state.load_ms = round((perf_counter() - start) * 1000, 3)
    app.state.count = 0
    app.state.total_ms = 0.0
    yield


app = FastAPI(title="Mesures d’iris", lifespan=startup)
Measure = Annotated[float, Field(strict=True, gt=0, le=30, allow_inf_nan=False)]


class Flower(BaseModel):
    model_config = ConfigDict(extra="forbid")
    features: Annotated[list[Measure], Field(min_length=4, max_length=4)]


@app.get("/health")
async def health():
    return {"status": "ok", "load_ms": app.state.load_ms}


@app.get("/version")
async def version():
    return {"api": os.getenv("APP_VERSION", "1.0.0-local"), "model": app.state.version}


@app.post("/predict")
async def predict(item: Flower):
    model = app.state.model
    value = np.asarray([item.features], dtype=np.float32)
    start = perf_counter()
    labels, probabilities = model.run(None, {model.get_inputs()[0].name: value})
    elapsed = (perf_counter() - start) * 1000
    label = int(labels[0])
    app.state.count += 1
    app.state.total_ms += elapsed
    calls.add(1)
    latency.record(elapsed)
    return {"prediction": app.state.classes[label], "confidence": round(float(probabilities[0, label]), 5),
            "version": app.state.version, "modelMs": round(elapsed, 4)}


@app.get("/metrics")
async def current_metrics():
    count = app.state.count
    return {"calls": count, "mean_model_ms": app.state.total_ms / count if count else 0.0}
