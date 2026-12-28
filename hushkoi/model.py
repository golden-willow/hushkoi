"""Pinned, local OpenAI Privacy Filter inference. Networking is setup-only."""

import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = ROOT / ".local" / "model"
REVISION = "7ffa9a043d54d1be65afb281eddf0ffbe629385b"
FILES = {
    "config.json": (3039, "b2b26a4a4a000639ad30b0c264adbefe365bdb567fbd7bb27303b8c438375bd1"),
    "tokenizer.json": (27868174, "0614fe83cadab421296e664e1f48f4261fa8fef6e03e63bb75c20f38e37d07d3"),
    "onnx/model_q4.onnx": (160219, "8f7dee8b46d096f052b359375dfba5d983cc4d18c44a783bf548615c472f8dea"),
    "onnx/model_q4.onnx_data": (917120144, "f30998e28c71c5374cc7e8b7de8f0f83e981592c0c2d652d2ad4928454dbb496"),
}
MODEL_FILE = "onnx/model_q4.onnx"
LABELS = {
    "account_number": "account", "private_address": "address",
    "private_email": "email", "private_person": "person",
    "private_phone": "phone", "private_url": "url", "private_date": "dob",
    "secret": "secret",
}


def installed():
    return all((MODEL_DIR / name).is_file() for name in FILES)


def verify_file(path, size, fingerprint):
    if not path.is_file() or path.stat().st_size != size:
        return False
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for data in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(data)
    return digest.hexdigest() == fingerprint


def download():
    from urllib.request import urlopen

    os.umask(0o077)
    for name, (size, fingerprint) in FILES.items():
        path = MODEL_DIR / name
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if verify_file(path, size, fingerprint):
            print(f"{name}: verified", flush=True)
            continue
        partial = path.with_suffix(path.suffix + ".part")
        url = f"https://huggingface.co/openai/privacy-filter/resolve/{REVISION}/{name}?download=true"
        print(f"Downloading {name} ({size / (1024 * 1024):.1f} MiB)", flush=True)
        try:
            with urlopen(url, timeout=90) as source, partial.open("wb") as target:
                received, last = 0, -10
                for data in iter(lambda: source.read(1024 * 1024), b""):
                    received += len(data)
                    if received > size:
                        raise ValueError("Model download exceeded the pinned size.")
                    target.write(data)
                    percent = received * 100 // size
                    if percent - last >= 10 or percent == 100:
                        print(f"  {percent}%", flush=True)
                        last = percent
            if not verify_file(partial, size, fingerprint):
                raise ValueError(f"Checksum or size mismatch for {name}.")
            partial.replace(path)
            print(f"{name}: verified", flush=True)
        finally:
            partial.unlink(missing_ok=True)


class PrivacyFilter:
    """Use built-in ONNX operators and the local tokenizer JSON; load no model code."""

    WINDOW = 384
    OVERLAP = 128

    def __init__(self):
        os.environ["ORT_DISABLE_TELEMETRY"] = "1"
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        ort.disable_telemetry_events()

        for name, (size, sha) in FILES.items():
            if not verify_file(MODEL_DIR / name, size, sha):
                raise ValueError("Missing or invalid model files. Run setup to repair them.")
        self.np = np
        self.tokenizer = Tokenizer.from_file(str(MODEL_DIR / "tokenizer.json"))
        mapping = json.loads((MODEL_DIR / "config.json").read_text())["id2label"]
        self.tags = [mapping[str(i)] for i in range(len(mapping))]
        self.transitions, self.start, self.end = self._constraints()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        options.log_severity_level = 4
        providers = ["CPUExecutionProvider"]
        if os.environ.get("HUSHKOI_COREML") == "1" and "CoreMLExecutionProvider" in ort.get_available_providers():
            providers.insert(0, ("CoreMLExecutionProvider", {"ModelFormat": "MLProgram"}))
        try:
            self.session = ort.InferenceSession(str(MODEL_DIR / MODEL_FILE), options, providers=providers)
        except Exception:
            if providers == ["CPUExecutionProvider"]:
                raise
            self.session = ort.InferenceSession(str(MODEL_DIR / MODEL_FILE), options,
                                                providers=["CPUExecutionProvider"])
        self.inputs = {item.name: item.type for item in self.session.get_inputs()}
        self.provider = self.session.get_providers()[0]
        self._logits([199999])

    def _constraints(self):
        np = self.np
        tags = [(tag[0], tag[2:]) for tag in self.tags]
        transitions = np.full((len(tags), len(tags)), -np.inf, dtype=np.float32)
        start = np.full(len(tags), -np.inf, dtype=np.float32)
        end = start.copy()
        for i, (prefix, category) in enumerate(tags):
            if prefix in "OBS":
                start[i] = 0
            if prefix in "OES":
                end[i] = 0
            for j, (next_prefix, next_category) in enumerate(tags):
                if prefix in "BI":
                    legal = category == next_category and next_prefix in "IE"
                else:
                    legal = next_prefix in "OBS"
                if legal:
                    transitions[i, j] = 0
        return transitions, start, end

    def _logits(self, ids):
        np = self.np
        values = {
            "input_ids": [ids],
            "attention_mask": [[1] * len(ids)],
            "position_ids": [list(range(len(ids)))],
            "token_type_ids": [[0] * len(ids)],
        }
        feed = {
            key: np.asarray(values[key], dtype=np.int32 if kind == "tensor(int32)" else np.int64)
            for key, kind in self.inputs.items()
        }
        logits = self.session.run(None, feed)[0][0].astype(np.float32)
        if logits.shape != (len(ids), len(self.tags)) or not np.isfinite(logits).all():
            raise ValueError("Unexpected model output.")
        return logits

    def detect(self, text, sensitivity="balanced"):
        from .detection import Hit

        np = self.np
        encoded = self.tokenizer.encode(text, add_special_tokens=False)
        if not encoded.ids:
            return []
        # Evaluate overlapping token windows. Keep the most central logits for each
        # token, then decode across the entire page, including window boundaries.
        count = len(encoded.ids)
        logits = np.empty((count, len(self.tags)), dtype=np.float32)
        context = np.full(count, -1, dtype=np.int32)
        for start in range(0, count, self.WINDOW - self.OVERLAP):
            stop = min(count, start + self.WINDOW)
            result = self._logits(encoded.ids[start:stop])
            index = np.arange(start, stop)
            left = index - start if start else self.WINDOW
            right = stop - 1 - index if stop < count else self.WINDOW
            quality = np.minimum(left, right)
            use = quality > context[index]
            logits[index[use]] = result[use]
            context[index[use]] = np.broadcast_to(quality, index.shape)[use]
            if stop == count:
                break
        logits[:, 0] += {"high": -1.2, "balanced": 0, "low": 1.2}[sensitivity]
        score = logits[0] + self.start
        chain = np.empty((count, len(self.tags)), dtype=np.uint8)
        columns = np.arange(len(self.tags))
        for index in range(1, count):
            paths = score[:, None] + self.transitions
            parent = paths.argmax(axis=0)
            chain[index] = parent
            score = paths[parent, columns] + logits[index]
        label = int((score + self.end).argmax())
        sequence = [label]
        for index in range(count - 1, 0, -1):
            label = int(chain[index, label])
            sequence.append(label)

        hits = []
        for index, label in enumerate(reversed(sequence)):
            tag = self.tags[label]
            left, right = encoded.offsets[index]
            if tag[0] in "BS":
                first = left
            if tag[0] in "ES":
                while first < right and text[first].isspace():
                    first += 1
                while right > first and text[right - 1].isspace():
                    right -= 1
                if right > first:
                    hits.append(Hit(first, right, LABELS[tag[2:]], "Model"))
        return hits


if __name__ == "__main__":
    if sys.argv[1:] != ["download"]:
        raise SystemExit("Usage: python -m hushkoi.model download")
    download()
