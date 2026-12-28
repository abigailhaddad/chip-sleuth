# Fine-tune Jev-Tiny with ms-swift on CPU or one GPU

[Run in Colab](https://colab.research.google.com/github/QwenAudio/Qwen-Audio-Jev/blob/main/finetune/ms_swift/quickstart.ipynb) · [View the notebook](quickstart.ipynb). Choose a CPU runtime and run all cells. Download the Choice ZIP and [try it on your own recording](https://huggingface.co/spaces/FunAudioLLM/Qwen-Audio-Jev?demo=portable-head). The example uses six short WAV files and downloads Tiny (about 1.9 GB) plus Python packages to the runtime.

[在 Colab 上运行](https://colab.research.google.com/github/QwenAudio/Qwen-Audio-Jev/blob/main/finetune/ms_swift/quickstart.ipynb)。选 CPU 运行时，运行全部单元格。两步训练结束后，下载 Choice ZIP，再[上传到在线演示](https://huggingface.co/spaces/FunAudioLLM/Qwen-Audio-Jev?demo=portable-head)，试读 `up`、`down` 或 `go`。模型和依赖下载到云端运行时。

Choose [CPU](#run-on-cpu) or [one CUDA GPU](#run-on-one-gpu). Start with the [six bundled recordings](#recordings-and-license). One command prepares the data and trains the Choice, Noul and Score heads. The audio encoder, adaptor and language model stay frozen. The example works with complete recordings, including paired audio. For streaming supervision, use the [FunASR recipe](../README.md).

The [launcher](train_cpu.py) runs `swift sft` with the [external plugin](plugin.py) on the ms-swift v4 CLI. It selects `qwen_audio_jev`. The built-in `jev` name refers to a different model. The plugin uses the released Jev SDK and requires no Transformers source checkout.

## Install

Run these commands from the root of the [Jev repository](https://github.com/QwenAudio/Qwen-Audio-Jev) in a fresh Python 3.12 environment with FFmpeg on `PATH`. Keep a compatible PyTorch and torchaudio pair if already installed. On Linux without a GPU, add `--index-url https://download.pytorch.org/whl/cpu` to the first install command.

```bash
python -m pip install torch torchaudio
python -m pip install -e '.[hf]' pyarrow 'datasets>=4.7' 'ms-swift>=4.6.2,<5'
python -m pip check
hf download FunAudioLLM/Qwen-Audio-3.1-Jev-Tiny \
  --revision 63057b786f90c0faf5a98ffaa285e05c9bb76a5d --local-dir jev-tiny
```

If loading a manifest fails with `cannot import name Json`, rerun the install command above. The ms-swift v4 message writer uses `datasets.features.Json`, available from Datasets 4.7.

For inference, [save small heads](#save-small-inference-heads) to skip both full checkpoints. Allow about 1.9 GB for Tiny and 3.8 GB per checkpoint. The supervised example saves two full checkpoints. Each optional run below needs more space. Use local checkpoints from trusted sources.

## Run on CPU

```bash
python finetune/ms_swift/train_cpu.py --model ./jev-tiny --output ./jev-sft
```

Use a new output directory for each run. The two epochs take two optimizer steps with the bundled examples. Each batch has one example per task. The final model is in `jev-sft/checkpoint-2`. Check `trainer_state.json` there for the validation losses.

The trainer uses `--task_type decision --loss_type scoring` for supervised cross-entropy. The data converter preserves Choice order, maps a Noul probability to `[1-p, p]` and interpolates a fractional Score across adjacent levels. On CPU we use one gradient accumulation step and float32. See the [ms-swift decision guide](https://github.com/modelscope/ms-swift/blob/v4.6.2/docs/source_en/BestPractices/Decision.md) for the trainer options.

## Run on one GPU

Use a CUDA build of PyTorch and a GPU with native BF16 support. The same launcher accepts `--device cuda`. Set `CUDA_VISIBLE_DEVICES` to the index of one GPU. For the six bundled recordings, run this from the repository root.

```bash
CUDA_VISIBLE_DEVICES=0 python finetune/ms_swift/train_cpu.py --device cuda --model ./jev-tiny --output ./jev-gpu
```

Use `./jev-gpu/checkpoint-2` in the reload command below. The launcher keeps the parameters in float32 and enables BF16 mixed precision. Only the decision heads train. With no `--device` argument it still uses CPU, even on a GPU host.

For [your own recordings](#use-your-own-data), add both `--train` and `--validation`. To [keep only the heads](#save-small-inference-heads), add `--portable` with the original Tiny export. For [resume](#resume-from-step-one) or [RLCD](#calibrate-after-supervised-training), keep the full checkpoints and use the same device option on the next run.

单卡训练请安装支持 CUDA 的 PyTorch，选一张原生支持 BF16 的显卡，把上面命令中的 `0` 换成实际卡号。脚本默认使用 CPU，加上 `--device cuda` 才会启用单卡混合精度。参数保持 float32，只更新三个决策头。用示例录音训练后，下方重载命令的检查点改成 `./jev-gpu/checkpoint-2`。换成自己的数据时，同时传入训练和验证清单。

## Reload the checkpoint

Run the Choice question on the validation recording of “down” with the native SDK.

```bash
python -m qwen_audio_jev --gpus 0 --checkpoint ./jev-sft/checkpoint-2 \
  --audio finetune/ms_swift/examples/down/28ef2a01_nohash_0.wav \
  --task choice --question 'Which command word is spoken?' \
  --criteria '{"up":null,"down":null,"go":null}'
```

Check `answers.q1.choice`. The reference run returned `down`.

## Save small inference heads

To keep only the trained heads, add `--portable` to a fresh run. The same six clips take two optimizer steps. The launcher skips both full checkpoints and prints a descriptor path for each task in the training set.

```bash
python finetune/ms_swift/train_cpu.py --model ./jev-tiny --output ./jev-heads --portable

python -m qwen_audio_jev --gpus 0 --checkpoint ./jev-tiny \
  --decision-head ./jev-heads/heads/choice/decision-head.json \
  --audio finetune/ms_swift/examples/down/28ef2a01_nohash_0.wav \
  --task choice --question 'Which command word is spoken?' \
  --criteria '{"up":null,"down":null,"go":null}'
```

Look for `down` in `answers.q1.choice`. Copy the two files in `heads/choice/` together. For Noul or Score use the corresponding directory and a matching request. Keep the original question and option order.

All three directories together took **154,861 bytes** on the bundled example. This is the size of the inference heads and descriptors. You still need Tiny (about 1.9 GB) and its original `HF_EXPORT_COMPLETE.json`. Keep the exact base snapshot you trained with. The SDK checks the receipt and weights before inference. The files use the base precision (BF16 for the published Tiny), so probabilities can differ slightly from the float32 trainer checkpoint. For resume or a separate calibration run, use the full checkpoints above.

只需推理时，可用上面的 `--portable` 命令。六段示例录音训练出的三个决策头和描述文件合计约 151 KiB。复制某个任务的整个目录即可带走这个头。推理时仍需原始 Tiny 底座，保留原问题和候选项顺序。请在训练和推理时使用同一份底座快照，魔搭和 Hugging Face 的校验文件可能不同。如需断点续训或继续做校准，请保留默认的完整检查点。

## Resume from step one

Resume with the same data, base model and objective. The trainer restores the optimizer and random state from step one. The two-epoch target includes the first epoch. A successful `cmp` prints nothing.

```bash
python finetune/ms_swift/train_cpu.py --model ./jev-tiny --output ./jev-resumed \
  --resume-from-checkpoint ./jev-sft/checkpoint-1
cmp jev-sft/checkpoint-2/model.safetensors jev-resumed/checkpoint-2/model.safetensors
```

## Calibrate after supervised training

To start a new calibration run from supervised weights, pass them as `--model`. This resets the optimizer. The optional `jev_rlcd` loss applies reinforcement learning for calibrated decisions during training. Validation uses the exact calibration loss. Its scale differs from the supervised loss. See [the report, section 3.2](https://arxiv.org/abs/2610.21614) and [the community request](https://github.com/modelscope/ms-swift/issues/10581).

```bash
python finetune/ms_swift/train_cpu.py --model ./jev-sft/checkpoint-2 \
  --loss-type jev_rlcd --output ./jev-calibrated
```

## Use your own data

Supply both [native JSONL manifests](../README.md). Use `"split": "train"` and `"split": "validation"` respectively. The converter resolves audio paths relative to each manifest. [Check for speaker or session overlap](../check-splits.md) and reserve separate test recordings. The launcher uses two epochs, a batch size of three and a constant learning rate of 0.001 for the small example. Adjust these settings in a copy of the launcher for your task.

```bash
python finetune/ms_swift/train_cpu.py --model ./jev-tiny --output ./my-run \
  --train ./data/train.jsonl --validation ./data/validation.jsonl
```

Before creating the run directory, the launcher checks both manifests for shared IDs and recordings. Renaming a WAV file keeps the same audio fingerprint. If a check fails, fix the data and rerun the same command. In paired examples, you can share a reference by marking it as `reference` on both sides, for example `"audio_roles": ["reference", "comparison"]`. Keep the comparison clips separate. The [standalone checker](../check-splits.md) reports shared references too.

启动训练前，脚本会检查训练集和验证集是否共用样本 ID 或录音。WAV 文件改名后仍会被识别。检查失败时还未创建输出目录，修正数据后可用原命令重试。配对任务可在两边都将参考音频标为 `reference`，例如 `"audio_roles": ["reference", "comparison"]`。用于比较的录音应分开。[独立检查脚本](../check-splits.md)也会报告共用的参考音频。

## Prepare train and validation data

The launcher runs [prepare.py](prepare.py) for both splits. To inspect a converted manifest before training, run this step independently and keep the recordings in place.

```bash
python finetune/ms_swift/prepare.py --data finetune/ms_swift/examples/train.jsonl \
  --split train --output ./swift-train.jsonl
```

## Verified runs

On CPU with Linux and ms-swift 4.6.2, supervised validation loss went from 0.07906 after step one to 0.01429 after step two. Only the six decision-head tensors changed. The other 384 tensors matched the original after conversion to float32. Continuous and resumed training produced byte-identical weights. The same run with the [development checkout](https://github.com/modelscope/ms-swift/tree/cf97376c0f7b5f110d81e77797574000d97017ea) on its v4 CLI produced the same weights. The optional calibration run also completed two steps.

On a single NVIDIA L20Z with the same six recordings and ms-swift 4.6.2, validation loss was 0.08004 after step one and 0.01460 after step two. Only the six decision-head tensors changed. Resuming from step one produced the same final weights byte for byte. Mixed precision can give slightly different results from CPU training.

**Each task has just one training example and one validation example with the same target.** These checks cover training, export and resume. Evaluate accuracy and calibration on separate held-out data before deployment.

## Recordings and license

[Speech Commands v0.02](https://storage.googleapis.com/download.tensorflow.org/data/speech_commands_v0.02.tar.gz) by Pete Warden and the Speech Commands contributors, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The WAV files retain their original bytes, names and [train](https://huggingface.co/FunAudioLLM/Qwen-Audio-3.1-Jev-Tiny-Speech-Commands/blob/a7f4f2df774fbcbfa5099535b817b558f9412c2f/training/train.jsonl) or [validation](https://huggingface.co/FunAudioLLM/Qwen-Audio-3.1-Jev-Tiny-Speech-Commands/blob/a7f4f2df774fbcbfa5099535b817b558f9412c2f/training/validation.jsonl) assignment. The questions and targets below are specific to this exercise. See the [full Speech Commands recipe](../speech_commands.md) for the larger classification task.

| Question and reference | [Training](examples/train.jsonl) | [Validation](examples/validation.jsonl) |
| --- | --- | --- |
| Choice, word among up, down, go → down | [down](examples/down/f839238a_nohash_0.wav) | [down](examples/down/28ef2a01_nohash_0.wav) |
| Noul, does the speaker say up? → true | [up](examples/up/9151f184_nohash_0.wav) | [up](examples/up/099d52ad_nohash_1.wav) |
| Score, number of words → one (index 1) | [go](examples/go/c1d39ce8_nohash_8.wav) | [go](examples/go/c6ee87a7_nohash_2.wav) |
