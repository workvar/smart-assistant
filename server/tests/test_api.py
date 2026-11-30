"""GraphQL API used by the admin UI."""
from __future__ import annotations

import io
import json

import numpy as np
from scipy.io import wavfile

from .fakes import WAKE_AMP, tone


def gql(client, query: str, variables: dict | None = None) -> dict:
    res = client.post("/graphql", json={"query": query, "variables": variables or {}})
    assert res.status_code == 200, res.text
    return res.json()


def upload(client, query: str, variables: dict, files: list[tuple[str, bytes]]) -> dict:
    ops = {"query": query, "variables": {**variables, "files": [None] * len(files)}}
    mapping = {str(i): [f"variables.files.{i}"] for i in range(len(files))}
    multipart = {str(i): (name, data) for i, (name, data) in enumerate(files)}
    res = client.post("/graphql", data={"operations": json.dumps(ops), "map": json.dumps(mapping)}, files=multipart)
    assert res.status_code == 200, res.text
    return res.json()


def wav_bytes(pcm: np.ndarray) -> bytes:
    buf = io.BytesIO()
    wavfile.write(buf, 16000, pcm)
    return buf.getvalue()


def test_status_and_health(client):
    data = gql(client, "{ status { version asrReady ttsReady assistantName wakePhrases activeWakeModel } }")
    status = data["data"]["status"]
    assert status["asrReady"] and status["ttsReady"]
    assert status["wakePhrases"]
    assert client.get("/health").json()["ok"] is True


def test_settings_round_trip_and_validation(client):
    data = gql(client, 'mutation { updateSettings(patch: {wake: {threshold: 0.65}}) { values } }')
    assert data["data"]["updateSettings"]["values"]["wake"]["threshold"] == 0.65
    bad = gql(client, 'mutation { updateSettings(patch: {wake: {threshold: 5}}) { values } }')
    assert "must be <=" in bad["errors"][0]["message"]
    unknown = gql(client, 'mutation { updateSettings(patch: {nope: {x: 1}}) { values } }')
    assert "unknown settings group" in unknown["errors"][0]["message"]
    schema = gql(client, "{ settings { schema } }")["data"]["settings"]["schema"]
    assert {g["group"] for g in schema} >= {"wake", "listen", "barge_in", "reply"}


def test_notes_documents_and_ask(client, services):
    note = gql(client, 'mutation { createNote(title: "Hours", text: "Office opens at 9 am.", pinned: true) { id pinned } }')
    doc_id = note["data"]["createNote"]["id"]
    result = upload(client, "mutation($files: [Upload!]!) { uploadDocuments(files: $files) { filename documentId error } }",
                    {}, [("fees.txt", b"Hostel fees\n\nThe hostel fee is 50,000 rupees per year."),
                         ("image.png", b"\x89PNG")])
    rows = result["data"]["uploadDocuments"]
    assert rows[0]["documentId"] and rows[0]["error"] is None
    assert "unsupported file type" in rows[1]["error"]

    import asyncio  # wait for background indexing
    asyncio.run(asyncio.sleep(0.2))
    docs = gql(client, "{ documents { id title status pinned chunkCount } }")["data"]["documents"]
    assert all(d["status"] == "ready" for d in docs)
    assert docs[0]["pinned"]  # pinned first

    answer = gql(client, 'mutation { askText(question: "how much is the hostel fee") { answer pinned hits { title } } }')
    ask = answer["data"]["askText"]
    assert ask["pinned"] == 1
    assert any(h["title"] == "fees" for h in ask["hits"])
    prompt = services.llm.requests[-1][-1]["content"]
    assert "Office opens at 9 am." in prompt and "50,000" in prompt

    gql(client, f"mutation {{ updateDocument(id: {doc_id}, enabled: false) {{ enabled }} }}")
    gql(client, 'mutation { askText(question: "hours") { answer } }')
    assert "Office opens" not in services.llm.requests[-1][-1]["content"]
    assert gql(client, f"mutation {{ deleteDocument(id: {doc_id}) }}")["data"]["deleteDocument"] is True


def test_sample_upload_quality_and_overrides(client):
    good = np.concatenate([np.zeros(4000, np.int16), tone(WAKE_AMP, 0.8), np.zeros(4000, np.int16)])
    silent = np.zeros(16000, np.int16)
    q = "mutation($files: [Upload!]!) { uploadSamples(kind: \"positive\", files: $files, source: \"browser\") { id accepted reasons source } }"
    rows = upload(client, q, {}, [("a.wav", wav_bytes(good)), ("b.wav", wav_bytes(silent))])["data"]["uploadSamples"]
    assert rows[0]["accepted"] and rows[0]["source"] == "browser"
    assert not rows[1]["accepted"] and any("no speech" in r for r in rows[1]["reasons"])

    sample_id = rows[1]["id"]
    flipped = gql(client, f'mutation {{ setSampleAccepted(id: "{sample_id}", accepted: true) {{ accepted }} }}')
    assert flipped["data"]["setSampleAccepted"]["accepted"]
    assert client.get(f"/media/samples/{rows[0]['id']}.wav").headers["content-type"] == "audio/wav"
    overview = gql(client, "{ training { counts { kind total accepted target } } }")["data"]["training"]["counts"]
    positive = next(c for c in overview if c["kind"] == "positive")
    assert positive == {"kind": "positive", "total": 2, "accepted": 2, "target": 40}
    assert gql(client, f'mutation {{ deleteSample(id: "{sample_id}") }}')["data"]["deleteSample"]


def test_record_sample_requires_a_device(client):
    data = gql(client, 'mutation { recordSample(kind: "positive") { id } }')
    assert "no device is connected" in data["errors"][0]["message"]
    bad = gql(client, 'mutation { recordSample(kind: "dance") { id } }')
    assert "kind must be one of" in bad["errors"][0]["message"]


def test_wake_models_listing_and_activation(client):
    models = gql(client, "{ wakeModels { id source active available } }")["data"]["wakeModels"]
    trained = next(m for m in models if m["source"] == "trained")
    assert trained["active"]
    builtin = next(m for m in models if m["source"] == "builtin")
    assert gql(client, f'mutation {{ activateWakeModel(id: "{builtin["id"]}") }}')["data"]["activateWakeModel"]
    models = gql(client, "{ wakeModels { id active } }")["data"]["wakeModels"]
    assert next(m for m in models if m["id"] == builtin["id"])["active"]
    missing = gql(client, 'mutation { activateWakeModel(id: "nope") }')
    assert "model not found" in missing["errors"][0]["message"]


def test_record_sample_from_device(client, services):
    """recordSample over the API while a fake device streams the wake phrase."""
    import threading

    from .conftest import FakeDevice

    with client.websocket_connect("/ws/device") as ws:
        dev = FakeDevice(ws)
        dev.hello()
        dev.wait_for("state", "idle")
        result: dict = {}
        worker = threading.Thread(target=lambda: result.update(
            gql(client, 'mutation { recordSample(kind: "positive") { accepted transcript source } }')))
        worker.start()
        dev.wait_for("state", "training")
        cue = dev.wait_for("cue")
        assert cue["name"] == "record_start"
        dev.send(np.zeros(8000, np.int16), realtime=1)  # the Pi streams in real time; the beep gap passes
        dev.send(tone(WAKE_AMP, 0.8))
        dev.send(np.zeros(16000, np.int16))
        led = dev.wait_for("led")
        worker.join(timeout=10)
        sample = result["data"]["recordSample"]
        assert sample["accepted"] and sample["source"] == "device"
        assert led["color"] == "green"
        assert dev.states()[-1] == "idle"
