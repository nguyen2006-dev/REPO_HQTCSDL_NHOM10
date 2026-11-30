"""Optional real model service. No random or simulated detector outputs."""
import base64
import io
import os
import secrets
import threading
from contextlib import asynccontextmanager
from typing import Annotated
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field
from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 40_000_000
lock = threading.Lock()
models = {}
CLIP_MODEL = "openai/clip-vit-base-patch32"
MOBILENET_MODEL = "torchvision/mobilenet-v3-small-imagenet1k-v1"


def mobilenet_tags():
    import torch
    from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small

    weights = MobileNet_V3_Small_Weights.IMAGENET1K_V1
    model = mobilenet_v3_small(weights=weights).eval()
    transform = weights.transforms()
    labels = weights.meta["categories"]

    def classify(image):
        with torch.inference_mode():
            indices = model(transform(image).unsqueeze(0))[0].topk(3).indices.tolist()
        return [labels[index] for index in indices]

    return classify

@asynccontextmanager
async def lifespan(app):
    if len(os.getenv("AI_API_KEY", "")) < 24:
        raise RuntimeError("Set a random AI_API_KEY of at least 24 characters")
    model = os.getenv("AI_DETECTOR_MODEL")
    label = os.getenv("AI_POSITIVE_LABEL")
    if os.getenv("AI_TAGS_ONLY") != "1":
        from transformers import pipeline

        if not model or not label:
            raise RuntimeError("Set AI_DETECTOR_MODEL and AI_POSITIVE_LABEL after evaluating a detector")
        detector = pipeline("image-classification", model=model, device=-1, trust_remote_code=False)
        labels = list(detector.model.config.id2label.values())
        if label not in labels:
            raise RuntimeError(f"AI_POSITIVE_LABEL must be one of model labels: {labels}")
        models["detector"] = detector

    tag_model = os.getenv("AI_TAG_MODEL", CLIP_MODEL)
    if tag_model == MOBILENET_MODEL:
        models["tags"] = mobilenet_tags()
    else:
        from transformers import pipeline

        tagger = pipeline("zero-shot-image-classification", model=tag_model, device=-1, trust_remote_code=False)
        labels = ["street photography", "portrait", "landscape", "architecture", "nature", "still life", "documentary", "black and white photography"]
        models["tags"] = lambda image: [tag["label"] for tag in tagger(image, candidate_labels=labels)[:3]]
    yield
    models.clear()

app = FastAPI(title="FilmRoom model adapter", lifespan=lifespan)

class Request(BaseModel):
    imageBase64: str = Field(max_length=30_000_000)
    mimeType: str

@app.post("/analyze")
def analyze(body: Request, x_api_key: Annotated[str | None, Header()] = None):
    if not secrets.compare_digest(x_api_key or "", os.environ["AI_API_KEY"]):
        raise HTTPException(401, "Invalid service key")
    try:
        raw = base64.b64decode(body.imageBase64, validate=True)
        if len(raw) > 20_000_000:
            raise ValueError("Too large")
        with Image.open(io.BytesIO(raw)) as src:
            if src.width * src.height > 40_000_000:
                raise ValueError("Too many pixels")
            image = ImageOps.exif_transpose(src).convert("RGB")
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise HTTPException(400, "Invalid image") from exc
    # CPU service serializes model execution; scale workers only after measuring RAM.
    with lock:
        score = None
        if "detector" in models:
            detection = models["detector"](image, top_k=None)
            matching = [float(r["score"]) for r in detection if r["label"] == os.environ["AI_POSITIVE_LABEL"]]
            if len(matching) != 1:
                raise HTTPException(502, "Model label mismatch")
            score = matching[0]
        tags = models["tags"](image)
    return {"aiProbability": score, "tags": tags}

@app.get("/health")
def health():
    return {"status": "ready", "model": os.getenv("AI_DETECTOR_MODEL") if "detector" in models else None,
            "tagsModel": os.getenv("AI_TAG_MODEL", CLIP_MODEL)}
