"""Former un classifieur Iris et exporter le calcul appris pour l'API."""
import json
from pathlib import Path

import numpy as np
from sklearn.datasets import load_iris
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from skl2onnx import to_onnx

HERE = Path(__file__).resolve().parent
VERSION = "1.0.0"


def main():
    iris = load_iris()
    x_train, x_test, y_train, y_test = train_test_split(
        iris.data, iris.target, stratify=iris.target, test_size=0.2, random_state=42
    )
    # La normalisation apprend uniquement sur les 120 fleurs d'entraînement.
    model = make_pipeline(StandardScaler(), LogisticRegression(random_state=42, max_iter=500))
    baseline = DummyClassifier(strategy="most_frequent")
    results = {}
    for name, classifier in [("baseline", baseline), ("model", model)]:
        classifier.fit(x_train, y_train)
        prediction = classifier.predict(x_test)
        results[name] = {
            "accuracy": float(accuracy_score(y_test, prediction)),
            "f1_macro": float(f1_score(y_test, prediction, average="macro")),
        }
    graph = to_onnx(model, x_train[:1].astype(np.float32), target_opset=17,
                    options={id(model[-1]): {"zipmap": False}})
    graph.producer_name = "iris-ece"
    graph.graph.name = "iris"
    graph.metadata_props.add(key="version", value=VERSION)
    graph.metadata_props.add(key="classes", value=json.dumps(iris.target_names.tolist()))
    path = HERE / f"model-{VERSION}.onnx"
    path.write_bytes(graph.SerializeToString())
    results.update(train=len(y_train), test=len(y_test), version=VERSION, bytes=path.stat().st_size)
    (HERE / "metrics.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
