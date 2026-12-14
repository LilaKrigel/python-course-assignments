"""Running the image models on the computer's graphics chip with OpenVINO (Intel Arc and the other
Intel graphics it supports), instead of PyTorch on the processor.

Measured on a laptop with Intel Arc graphics (Core Ultra 7 155H): the image model (CLIP) 8.5x
faster, 76 instead of 649 ms per photo, and the subject detector 2.2x, with the same subjects found.
The graphics chip computes with 16-bit numbers, so the values differ very slightly (embeddings
99.98% the same, subject blur within 0.003).

Each model is converted once to OpenVINO's format and saved in model_cache/ next to the app;
OpenVINO keeps the versions compiled for the graphics chip there too, so later starts take
seconds. Without OpenVINO or a graphics chip it supports, or with the environment variable
ALBUM_STUDIO_DEVICE=cpu, the models run in PyTorch on the processor, as before.
"""
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)  # debug lines: shown by the tests when a test fails

CACHE_DIR = Path(__file__).resolve().parent.parent / "model_cache"
DEVICE_SETTING = "ALBUM_STUDIO_DEVICE"  # "cpu": always PyTorch on the processor
_core = None


def core():
    """The OpenVINO runtime (raises ImportError without OpenVINO)."""
    global _core
    if _core is None:
        import openvino as ov
        _core = ov.Core()
        _core.set_property({"CACHE_DIR": str(CACHE_DIR / "compiled")})  # compiled models are kept
    return _core


def device():
    """"GPU" when the models can run on the graphics chip, else None (PyTorch on the processor)."""
    if os.environ.get(DEVICE_SETTING, "").strip().lower() == "cpu":
        return None
    try:
        devices = core().available_devices
    except Exception as err:  # no OpenVINO, or it cannot start
        log.debug("no OpenVINO (%s): the models run on the processor", err)
        return None
    return "GPU" if "GPU" in devices else None


def load_model(name, export):
    """The OpenVINO model saved as model_cache/<name>.xml; the first time, export() (a
    torch.export.ExportedProgram) is converted and saved. Several processes may do this at
    once: each writes its own files and the last one wins, all of them the same model."""
    import openvino as ov
    path = CACHE_DIR / f"{name}.xml"
    if not path.exists():
        model = ov.convert_model(export())
        CACHE_DIR.mkdir(exist_ok=True)
        temp = path.with_name(f"{name}.{os.getpid()}.tmp.xml")
        ov.save_model(model, str(temp), compress_to_fp16=False)
        try:
            os.replace(temp.with_suffix(".bin"), path.with_suffix(".bin"))
            os.replace(temp, path)  # the .xml last: it is what tells that the model is saved
        except OSError as err:  # another process saved it at the same moment
            log.debug("saving %s: %s", path.name, err)
            for leftover in (temp, temp.with_suffix(".bin")):
                leftover.unlink(missing_ok=True)
        log.debug("converted %s for OpenVINO", name)
        return model
    return core().read_model(str(path))


def compile_for(model, shape):
    """The model compiled for the graphics chip, for inputs of this shape."""
    model = model.clone()
    model.reshape(list(shape))
    return core().compile_model(model, device())


def run_padded(compiled, batch, size):
    """Run a model compiled for batches of `size` on any number of rows: the last batch is filled
    up with zeros, and only the real rows are returned (the first output, as a numpy array)."""
    import numpy as np
    out = []
    for start in range(0, len(batch), size):
        chunk = batch[start:start + size]
        padded = np.zeros((size, *chunk.shape[1:]), dtype=np.float32)
        padded[:len(chunk)] = chunk
        out.append(compiled({0: padded})[0][:len(chunk)].copy())
    return np.concatenate(out)
