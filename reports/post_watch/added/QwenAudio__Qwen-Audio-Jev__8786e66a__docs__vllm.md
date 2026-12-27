# Jev with vLLM

Want to hear a result first? [Try the four-second instrument clip](https://huggingface.co/spaces/FunAudioLLM/qwen-audio-jev?demo=tiny-instrument)
in your browser, or [run Tiny on CPU](environment.md#run-jev-tiny-on-cpu).
Neither path requires vLLM.

| What you need | How to run it |
| --- | --- |
| Python, batch JSONL, or the existing `--backend vllm` CLI | [FunASR split engine](#funasr-vllm-inference) |
| A decision every 160 ms as audio arrives | [Tiny streaming](streaming.md#receive-waveform-chunks-with-native-vllm) |
| An HTTP service for complete recordings | [Upstream vLLM](#upstream-vllm-http) with Jev or Jev-Tiny |

## FunASR vLLM inference

The Jev CLI and Python SDK share FunASR’s `AutoModelVLLM` engine. FunASR loads
the audio encoder, adaptor and three decision heads from the official checkpoint.
vLLM runs the Qwen3.5 text backbone. Both variants support Choice, Noul and Score
on complete audio. Tiny also returns one decision per 160 ms step in a file.
For incoming waveforms, use a [native live session](streaming.md#receive-waveform-chunks-with-native-vllm).

## Installation

Use Linux with one BF16-capable NVIDIA GPU, a compatible CUDA driver and FFmpeg
on `PATH`. From the root of the Qwen-Audio-Jev checkout, create a separate
Python 3.12 environment. vLLM selects specific PyTorch wheels and constrains
Transformers, so install these packages together. Keep your existing HF
environment separate.

```sh
python3.12 -m venv .venv-vllm
. .venv-vllm/bin/activate
python -m pip install vllm torch torchaudio transformers openai-whisper funasr -e .
python -m pip check
python -c "from funasr.auto.auto_model_vllm import AutoModelVLLM; print(AutoModelVLLM)"
```

The import checks the FunASR entry point. Verify GPU execution with the
[Tiny example](#command-line) below. For the original GPU setup, use a
fresh environment and run the following command instead of the install line above.

```sh
python -m pip install -c requirements/vllm-reference.txt vllm torch torchaudio transformers openai-whisper funasr -e .
```

The [reference constraints](../requirements/vllm-reference.txt)
record the tested vLLM, PyTorch, TorchAudio, Transformers and FunASR versions.
Other combinations depend on driver and engine compatibility.

Download a complete [Tiny or base checkpoint](huggingface.md#weight-downloads).
The first run prepares a reusable text-backbone cache. Allow about 1.4 GiB of
additional space for Tiny or 63.6 GiB for the base model. By default this cache is under
`$XDG_CACHE_HOME/funasr/jev-backbone` or `~/.cache/funasr/jev-backbone`.
The SDK accepts `backbone_cache_dir` to select a directory outside the checkpoint.

## Command line

Set the checkpoint path and visible GPU. These examples use Tiny. For the base
model, see the [tested memory settings](#validation-on-one-gpu).
[Check the allocated GPU](environment.md#select-one-gpu) in the same environment before running the commands.

```sh
export JEV_CHECKPOINT=/path/to/Qwen-Audio-3.1-Jev-Tiny
qwen-audio-jev --backend vllm --input examples/choice.json
qwen-audio-jev --backend vllm --batch examples/batch.jsonl --output decisions.jsonl
```

The JSONL command loads the engine once for the batch. Choose a new output path
for each run. For per-step decisions on a file, see the
[Tiny streaming example](streaming.md#decode-an-audio-file).

## Python SDK

Keep one `JevVLLMModel` for successive calls. `infer()` returns one decision and
`infer_batch()` returns decisions in input order. `base_dir` resolves relative
audio paths in the request objects.

```python
import json
from pathlib import Path

from qwen_audio_jev import JevVLLMModel

if __name__ == "__main__":
    examples = Path("examples")
    choice = json.loads((examples / "choice.json").read_text())
    model = JevVLLMModel()  # reads JEV_CHECKPOINT
    decision = model.infer(choice, base_dir=examples)
    print(decision["answers"][choice["question_id"]])

    requests = [json.loads((examples / name).read_text()) for name in ("noul.json", "score.json")]
    decisions = model.infer_batch(requests, base_dir=examples)
    for request, decision in zip(requests, decisions):
        print(decision["answers"][request["question_id"]])
```

## FunASR Python API

For the FunASR entry point, pass the same local checkpoint to `AutoModelVLLM`. The optional `jev_base_dir` resolves relative audio paths. FunASR returns one record per request containing its key and the official decision response. See the [FunASR Jev example](https://github.com/modelscope/FunASR/blob/9d3e62bc052fbcb4121caf80394806eef35622ca/examples/qwen_audio_jev/README.md) for the engine configuration.

```python
import json
import os
from pathlib import Path

from funasr.auto.auto_model_vllm import AutoModelVLLM

if __name__ == "__main__":
    examples = Path("examples")
    request = json.loads((examples / "choice.json").read_text())
    engine = AutoModelVLLM(model=os.environ["JEV_CHECKPOINT"], max_model_len=2048)
    rows = engine.generate(inputs=[request], jev_base_dir=examples)
    print(rows[0]["decision"]["answers"][request["question_id"]])
```

## Validation on one GPU

On a single GPU with 81,559 MiB of device memory, the FunASR engine ran the
official examples with `max_model_len=2048` and `max_num_seqs=2`. The GPU
memory fractions were 0.30 for Tiny and 0.88 for base. The tested checkpoint
revisions are [Tiny `63057b7`](https://huggingface.co/FunAudioLLM/Qwen-Audio-3.1-Jev-Tiny/tree/63057b786f90c0faf5a98ffaa285e05c9bb76a5d)
and [base `b75807f`](https://huggingface.co/FunAudioLLM/Qwen-Audio-3.1-Jev/tree/b75807fcec42050ab711902df7d75e9ecf4c0f95).

For the base checkpoint, select it via `JEV_CHECKPOINT` and allow the engine to use the tested GPU memory fraction.

```sh
qwen-audio-jev --backend vllm --gpu-memory-utilization 0.88 --batch examples/batch.jsonl --output base-decisions.jsonl
```

In Python, use `JevVLLMModel(os.environ["JEV_CHECKPOINT"], gpu_memory_utilization=0.88, max_num_seqs=2)`.

The default `reference` precision mode uses the released model’s accumulation
and rounding order inside the vLLM worker. Requests can share a scheduled
batch. Each text prefix is evaluated in full, with its own attention and expert
reductions. If your CUDA environment forces TF32 via
`TORCH_ALLOW_TF32_CUBLAS_OVERRIDE=1`, unset that variable before starting
Python.

Across the nine published requests, single-request and two-request batches
each matched the release reference at all 126 decision positions. The complete
decoder inputs, BF16 decision hidden states, three raw logit tensors and final
JSON responses matched exactly on the tested GPU. The full model returned
3.61118 for the expected index in the score example.

For optimized vLLM attention and fused expert kernels, pass
`--vllm-precision native` on the CLI or `jev_precision="native"` in the SDK.
This mode shares the reference mode’s checkpoint cache and input format.
Its raw logits, probabilities and expected scores can vary with batch formation.
Repeated live sessions on the same waveform can also produce different native VAD
decisions or SNR levels. Validate thresholds and calibration on representative recordings.

## Upstream vLLM HTTP

[Upstream support](https://github.com/vllm-project/vllm/pull/77316) adds
`JevForAudioDecision` and the `/v1/systemone` endpoint for both checkpoints.
The v0.36.0 release does not contain this change. Check the installed
build before downloading weights. If the check fails, use a build containing
the change or continue with [FunASR](#installation) in a separate environment.

<details>
<summary>Optional development build for an isolated NVIDIA environment</summary>

On Linux, the following uses the
[official development wheel index](https://docs.vllm.ai/en/latest/getting_started/installation/gpu/)
at the merge commit. If your installed vLLM already passes the check and has
audio dependencies, skip the install. The server needs neither the FunASR
plugin nor `--trust-remote-code`.

```sh
uv venv --python 3.12 .venv-jev-server
. .venv-jev-server/bin/activate
uv pip install 'vllm[audio]' --extra-index-url https://wheels.vllm.ai/746517e30e15a44896aea1b67cee3f90c7233e09
```

</details>

```sh
python -c 'from vllm import ModelRegistry; assert "JevForAudioDecision" in ModelRegistry.get_supported_archs(), "vLLM build lacks Jev"'
vllm serve FunAudioLLM/Qwen-Audio-3.1-Jev-Tiny --host 127.0.0.1 --port 8000 --max-model-len 8192
```

Use a local checkpoint directory in place of the model ID if you already have
the weights. The larger `FunAudioLLM/Qwen-Audio-3.1-Jev` needs more memory.
[Upstream's test](https://github.com/vllm-project/vllm/pull/77316) used two
80 GB GPUs with `--tensor-parallel-size 2` for that model.

Once the server is ready, run these commands from the Jev checkout in another
terminal. The [client](../examples/vllm_systemone.py) uses the SDK's request
validator from the checkout and Python's standard library.

```sh
python examples/vllm_systemone.py
python examples/vllm_systemone.py examples/noul.json
python examples/vllm_systemone.py examples/score.json
```

The first command uses the four-second clip. Look for `"choice": "bass"` in
`instrument_family`. On one NVIDIA L20Z with Tiny and the development build
above, all three requests returned HTTP 200. Here is how to read the results.

| Answer | Example result | Meaning |
| --- | --- | --- |
| `instrument_family.choice` | `bass` | Most likely instrument family |
| `same_speaker.noul` | 0.997 | Probability that both clips feature the same speaker |
| `speech_quality.score` | 3.13 | Probability-weighted index on the 0–4 scale in `legend` |

Small numerical differences are expected. The example labels run from 1 to 5.
For this example the SDK's mapped score would be 4.13. For other scales use
the SDK with your own `score_values`.

<details>
<summary>GPU test settings and startup troubleshooting</summary>

The test used local Tiny weights and added
`--enforce-eager --gdn-prefill-backend triton --max-num-seqs 8 --gpu-memory-utilization 0.40`
to the server command. These settings are optional. If audio warmup fails with
`CUDNN_STATUS_SUBLIBRARY_LOADING_FAILED`, check whether `LD_LIBRARY_PATH`
loads another CUDA environment's libraries first. On the test host, giving the
server environment's cuDNN and CUDA libraries priority for that process fixed
the error.

</details>

The client sends the WAV bytes inline. Only use trusted request files, since
they select local files to send. No server-side file access is required.

- Supply one or two complete recordings. Each can be at most 600 seconds and
  the prompt must fit the server's context length. The example uses short clips.
- Put the ordered audio roles in `state.audio` and the instructions inside each
  question. The two-clip example preserves reference and comparison order.
- The client prints the upstream `answers` object. SDK-only `score_values` are
  not sent. For mapped scores, use the SDK.
- This endpoint does not accept Tiny live packets. The FunASR precision
  setting `native` selects arithmetic in the split engine and does not start
  the upstream HTTP server.

See the [upstream request format](https://github.com/vllm-project/vllm/blob/main/docs/models/structured_decisions_models.md#qwen-audio-jev).
