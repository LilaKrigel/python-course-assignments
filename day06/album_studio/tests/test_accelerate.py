"""Running the image models on the graphics chip (studio/accelerate.py), and falling back to the
processor. The real models on the real graphics chip are checked by the photo dataset
(test_dataset.py with --dataset): they must give the same verdicts there. Here a tiny model is
converted and run with OpenVINO on the processor, so the tests need no graphics chip."""
import logging

import numpy as np
import pytest

from studio import accelerate, analysis

torch = pytest.importorskip("torch")


def test_the_processor_can_be_chosen(monkeypatch):
    monkeypatch.setenv(accelerate.DEVICE_SETTING, "CPU")
    assert accelerate.device() is None


def test_without_openvino_the_models_run_on_the_processor(monkeypatch):
    monkeypatch.delenv(accelerate.DEVICE_SETTING, raising=False)

    def no_openvino():
        raise ImportError("No module named 'openvino'")
    monkeypatch.setattr(accelerate, "core", no_openvino)
    assert accelerate.device() is None


def test_the_last_batch_is_filled_up_and_only_real_rows_come_back():
    seen = []

    def model(inputs):  # stands in for a compiled model: doubles its input
        seen.append(inputs[0].shape)
        return [inputs[0] * 2]
    rows = np.arange(5 * 3, dtype=np.float32).reshape(5, 3)
    assert np.array_equal(accelerate.run_padded(model, rows, 4), rows * 2)
    assert seen == [(4, 3), (4, 3)]  # always full batches: the compiled shape


@pytest.fixture
def openvino_on_the_processor(tmp_path, monkeypatch):
    pytest.importorskip("openvino")
    monkeypatch.setattr(accelerate, "CACHE_DIR", tmp_path / "model_cache")
    monkeypatch.setattr(accelerate, "_core", None)
    monkeypatch.setattr(accelerate, "device", lambda: "CPU")  # no graphics chip needed
    return tmp_path / "model_cache"


class Tiny(torch.nn.Module):
    def __init__(self):
        super().__init__()
        torch.manual_seed(0)
        self.layer = torch.nn.Linear(3, 2)

    def forward(self, x):
        return self.layer(x)


def test_a_model_is_converted_once_then_read_from_the_cache(openvino_on_the_processor):
    model, example = Tiny().eval(), torch.zeros(4, 3)
    exports = []

    def export():
        exports.append(1)
        return torch.export.export(model, (example,))
    accelerate.load_model("tiny", export)
    accelerate.load_model("tiny", export)
    assert exports == [1]
    assert sorted(p.name for p in openvino_on_the_processor.iterdir() if p.is_file()) == ["tiny.bin", "tiny.xml"]


def test_a_converted_model_gives_the_same_results(openvino_on_the_processor):
    model, example = Tiny().eval(), torch.zeros(4, 3)
    compiled = accelerate.compile_for(accelerate.load_model("tiny", lambda: torch.export.export(model, (example,))),
                                      example.shape)
    rows = torch.randn(6, 3)
    with torch.no_grad():
        expected = model(rows).numpy()
    assert np.allclose(accelerate.run_padded(compiled, rows.numpy(), 4), expected, atol=1e-5)


def test_the_image_model_falls_back_to_the_processor_when_the_graphics_chip_fails(caplog):
    clip = analysis.Clip.__new__(analysis.Clip)
    clip.torch = torch
    clip.preprocess = lambda image: torch.tensor(image, dtype=torch.float32)
    clip.model = type("Model", (), {"encode_image": lambda self, batch: batch * 3})()

    def broken(inputs):
        raise RuntimeError("the graphics driver stopped")
    clip.on_gpu = broken
    with caplog.at_level(logging.WARNING):
        embeddings = clip.embed_images([[3.0, 4.0], [0.0, 2.0]])
    assert np.allclose(embeddings, [[0.6, 0.8], [0.0, 1.0]]) and clip.on_gpu is False
    assert "using the processor" in caplog.text
