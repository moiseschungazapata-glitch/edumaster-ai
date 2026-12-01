"""Offline completion-only candidate. Never serves or promotes predictions."""
import argparse
import copy
import hashlib
import json
import random
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import mlflow
import mlflow.pytorch
import yaml
from mlflow.models import infer_signature
import numpy as np
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, brier_score_loss, confusion_matrix,
                             f1_score, precision_score, recall_score, roc_auc_score)
from sklearn.tree import DecisionTreeClassifier
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

from app.ml.completion_data import distributions, encode, load_candidate


class CompletionNetwork(nn.Module):
    def __init__(self, inputs, config):
        super().__init__()
        first, second = config["hidden_units"]
        self.network = nn.Sequential(nn.Linear(inputs, first), nn.LayerNorm(first), nn.ReLU(),
                                     nn.Dropout(config["dropout"]), nn.Linear(first, second), nn.ReLU(),
                                     nn.Linear(second, 1))

    def forward(self, x):
        return self.network(x).squeeze(-1)


def metrics(truth, probabilities, threshold=.5):
    actual = np.asarray(truth, dtype=int)
    scores = np.asarray(probabilities, dtype=float)
    if not len(actual) or not np.isfinite(scores).all() or (scores < 0).any() or (scores > 1).any():
        raise ValueError("Invalid evaluation probabilities")
    predicted = (scores >= threshold).astype(int)
    bins = np.minimum((scores * 10).astype(int), 9)
    ece = sum(float((bins == index).mean()) * abs(float(actual[bins == index].mean()) -
                                                 float(scores[bins == index].mean()))
              for index in range(10) if (bins == index).any())
    return {"n": len(actual), "roc_auc": float(roc_auc_score(actual, scores)) if len(set(actual)) == 2 else None,
            "pr_auc": float(average_precision_score(actual, scores)) if actual.any() else None,
            "f1": float(f1_score(actual, predicted, zero_division=0)),
            "recall": float(recall_score(actual, predicted, zero_division=0)),
            "precision": float(precision_score(actual, predicted, zero_division=0)),
            "brier": float(brier_score_loss(actual, scores)), "ece_10_bins": ece,
            "confusion": confusion_matrix(actual, predicted, labels=[0, 1]).tolist()}


def train_network(arrays, labels, seed, max_epochs, config):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    data = {name: torch.tensor(value, dtype=torch.float32) for name, value in arrays.items()}
    targets = {name: torch.tensor(value, dtype=torch.float32) for name, value in labels.items()}
    loader = DataLoader(TensorDataset(data["train"], targets["train"]), batch_size=32, shuffle=True,
                        generator=torch.Generator().manual_seed(seed))
    model = CompletionNetwork(data["train"].shape[1], config)
    optimizer = torch.optim.AdamW(model.parameters(), lr=config["learning_rate"],
                                  weight_decay=config["weight_decay"])
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, factor=.5, patience=4)
    loss = nn.BCEWithLogitsLoss()
    best, weights, stale, history = float("inf"), None, 0, []
    for epoch in range(1, max_epochs + 1):
        model.train()
        total = 0.0
        for features, target in loader:
            optimizer.zero_grad()
            objective = loss(model(features), target)
            objective.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            total += float(objective.detach()) * len(target)
        model.eval()
        with torch.no_grad():
            validation_loss = float(loss(model(data["validation"]), targets["validation"]))
        scheduler.step(validation_loss)
        history.append({"epoch": epoch, "train_loss": total / len(labels["train"]),
                        "validation_loss": validation_loss})
        if validation_loss < best - 1e-4:
            best, weights, stale = validation_loss, copy.deepcopy(model.state_dict()), 0
        else:
            stale += 1
            if stale >= config["patience"]:
                break
    model.load_state_dict(weights)
    model.eval()
    with torch.no_grad():
        probabilities = {name: torch.sigmoid(model(value)).numpy() for name, value in data.items() if name != "train"}
    return model, history, probabilities


def load_config(path):
    config = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(config, dict) or config.get("schema") != "enrollment-features-v1" or config.get("objective") != "completion_30d":
        raise ValueError("Training configuration schema or objective is invalid")
    network = config.get("network", {})
    if (not isinstance(network, dict) or not isinstance(network.get("hidden_units"), list) or
            len(network["hidden_units"]) != 2 or any(not isinstance(size, int) or size < 2 or size > 256 for size in network["hidden_units"]) or
            not 0 <= network.get("dropout", -1) < 1 or not 0 < network.get("learning_rate", 0) <= .1 or
            not 0 <= network.get("weight_decay", -1) <= 1 or not 1 <= network.get("patience", 0) <= 100 or
            not isinstance(config.get("seed"), int) or config["seed"] < 0 or
            not isinstance(config.get("epochs"), int) or not 1 <= config["epochs"] <= 300 or
            not isinstance(config.get("min_train"), int) or config["min_train"] < 50 or
            not isinstance(config.get("min_holdout"), int) or config["min_holdout"] < 20):
        raise ValueError("Training configuration parameters are invalid")
    return config


def run(dataset: Path, output: Path, seed=None, epochs=None, config_path=None):
    config_path = Path(config_path) if config_path else Path(__file__).with_name("completion_config.yaml")
    config = load_config(config_path)
    seed = config["seed"] if seed is None else seed
    epochs = config["epochs"] if epochs is None else epochs
    if not 1 <= epochs <= 300:
        raise ValueError("epochs must be 1..300")
    partitions, manifest = load_candidate(dataset, min_train=config["min_train"],
                                          min_holdout=config["min_holdout"])
    arrays, preprocessing = encode(partitions)
    labels = {name: [row["label"] for row in group] for name, group in partitions.items()}
    train_x = np.asarray(arrays["train"], dtype=np.float32)
    validation_x = np.asarray(arrays["validation"], dtype=np.float32)
    test_x = np.asarray(arrays["test"], dtype=np.float32)
    baselines = {"logistic": LogisticRegression(max_iter=1000, random_state=seed),
                 "tree_depth_3": DecisionTreeClassifier(max_depth=3, min_samples_leaf=10, random_state=seed)}
    baseline_validation, baseline_test = {}, {}
    for name, baseline in baselines.items():
        baseline.fit(train_x, labels["train"])
        baseline_validation[name] = metrics(labels["validation"], baseline.predict_proba(validation_x)[:, 1])
        baseline_test[name] = metrics(labels["test"], baseline.predict_proba(test_x)[:, 1])
    chosen = min(baseline_validation, key=lambda name: baseline_validation[name]["brier"])
    model, history, predicted = train_network(arrays, labels, seed, epochs, config["network"])
    validation = metrics(labels["validation"], predicted["validation"])
    test = metrics(labels["test"], predicted["test"])
    # Segments under 20 records are not reported individually.
    segments = {}
    for level in ("beginner", "intermediate", "advanced"):
        indices = [i for i, row in enumerate(partitions["test"]) if row["level"] == level]
        if len(indices) >= 20:
            segments[level] = metrics([labels["test"][i] for i in indices], predicted["test"][indices])
    learners = {name: {row["student_key"] for row in group} for name, group in partitions.items()}
    overlap = {"train_validation": len(learners["train"] & learners["validation"]),
               "train_test": len(learners["train"] & learners["test"]),
               "validation_test": len(learners["validation"] & learners["test"])}
    digest = hashlib.sha256(b"".join(value.detach().cpu().numpy().tobytes()
                                     for _, value in sorted(model.state_dict().items()))).hexdigest()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False).stdout.strip() or "unknown"
    result = {"status": "candidate_pending_human_review", "source": "institution-candidate",
              "objective": "completion within 30 days after enrollment day 14",
              "data_version": manifest["version"], "model_version": digest, "pipeline_schema": manifest["schema"],
              "git_commit": commit, "seed": seed, "epochs_trained": len(history),
              "config_sha256": hashlib.sha256(config_path.read_bytes()).hexdigest(),
              "split": distributions(partitions), "baseline_validation": baseline_validation,
              "baseline_test": baseline_test, "selected_baseline": chosen,
              "network_validation": validation, "network_test": test, "test_by_course_level": segments,
              "student_overlap_between_splits": overlap,
              "comparison": {"brier_improved": test["brier"] < baseline_test[chosen]["brier"],
                             "pr_auc_improved": test["pr_auc"] > baseline_test[chosen]["pr_auc"]},
              "supported_targets": ["completion"],
              "unsupported_targets": ["mastery", "dropout_risk", "next_resource"]}
    (output / "evaluation.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    (output / "history.json").write_text(json.dumps(history, indent=2) + "\n", encoding="utf-8")
    (output / "preprocessing.json").write_text(json.dumps(preprocessing, indent=2) + "\n", encoding="utf-8")
    (output / "training_config.yaml").write_bytes(config_path.read_bytes())
    torch.save({"state_dict": model.state_dict(), "input_columns": preprocessing["columns"],
                "schema": manifest["schema"], "dataset_version": manifest["version"],
                "model_version": digest}, output / "candidate.pt")
    card = f"""# EduMaster completion candidate\n\nStatus: candidate_pending_human_review; no production inference.\n\nObjective: {result['objective']}. Dataset: {manifest['version']}; code: {commit}.\nPopulation: institution from the approved-access reference in the local dataset manifest; verify permission independently.\nSplit: temporal with 30-day label embargo; counts and distributions in evaluation.json.\nBaselines: train-only logistic regression and depth-3 tree, chosen using validation Brier.\nModel: versioned two-layer feedforward network, BCE, AdamW, dropout, scheduler and early stopping.\nEvaluation: validation chooses training checkpoint; test is held out. Calibration: Brier and ECE reported, no post-hoc calibration.\nUse: offline research only. No mastery, dropout or recommendations; no penalties or official grades.\nLimitations: course-level segments under 20 are suppressed; cross-split learner overlap: {overlap}; no unseen-student or fairness claim, and there is no shadow/staging validation.\nNext gate: data owner, academic and technical approval; coverage, representativeness, baseline improvement, calibration, subgroup error, staging and rollback.\n"""
    (output / "model_card.md").write_text(card, encoding="utf-8")
    tracking = (output.parent / "mlruns" / "tracking.db").resolve()
    tracking.parent.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{tracking.as_posix()}")
    mlflow.set_experiment("edumaster-completion-candidate")
    with mlflow.start_run(run_name=f"completion-{digest[:12]}") as tracked:
        mlflow.log_params({"schema": manifest["schema"], "dataset": manifest["version"], "seed": seed,
                           "epochs": len(history), "baseline": chosen, "git_commit": commit,
                           "config_sha256": result["config_sha256"]})
        for prefix, scores in (("network", test), ("baseline", baseline_test[chosen])):
            for key, value in scores.items():
                if isinstance(value, (int, float)) and value is not None:
                    mlflow.log_metric(f"test.{prefix}.{key}", value)
        for step in history:
            mlflow.log_metrics({"train_loss": step["train_loss"], "validation_loss": step["validation_loss"]},
                               step=step["epoch"])
        for artifact in ("evaluation.json", "history.json", "preprocessing.json", "training_config.yaml", "model_card.md", "candidate.pt"):
            mlflow.log_artifact(str(output / artifact))
        with torch.no_grad():
            raw_example = model(torch.tensor(train_x[:2])).numpy()
        signature = infer_signature(train_x[:2], raw_example)
        registered = mlflow.pytorch.log_model(model, artifact_path="model",
                                               registered_model_name="EduMasterCompletionCandidate",
                                               signature=signature, input_example=train_x[:2],
                                               extra_files=[str(output / "preprocessing.json")])
        registry_version = registered.registered_model_version
        if registry_version is None:
            raise RuntimeError("MLflow did not confirm candidate registration")
        mlflow.tracking.MlflowClient().set_model_version_tag("EduMasterCompletionCandidate", str(registry_version),
                                                             "approval_status", "candidate_pending_human_review")
    registry = {"model_version": digest, "data_version": manifest["version"],
                "mlflow_registered_version": registry_version,
                "mlflow_run_id": tracked.info.run_id, "status": result["status"],
                "promoted": False, "inference_enabled": False, "rollback": "No deployment or automatic promotion"}
    (output / "registry.json").write_text(json.dumps(registry, indent=2) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description="Offline, completion-only experiment; no production inference")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--epochs", type=int)
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    result = run(args.dataset, args.out, args.seed, args.epochs, args.config)
    print(json.dumps({"status": result["status"], "model_version": result["model_version"],
                      "comparison": result["comparison"]}))


if __name__ == "__main__":
    main()
