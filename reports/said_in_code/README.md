# Public code that says what an alternate chip name is

Lines found by searching GitHub for the alternate name and the real chip name together. These are the authors' own statements and nobody has checked their hardware. Later copies of the same file in other repositories are listed too. GitHub returns at most 1,000 files per name, so there may be more. Articles and link lists are left out.

## L20X: 4 repositories say H200

- [InferMatrixLab/system1-omni](https://github.com/InferMatrixLab/system1-omni/blob/3a93485528205ce0796a456a01b4e75b55440a1c/benchmarks/gdn/README.md), on the first search, 2026-12-23: device as \`NVIDIA L20X\`; H200 is the corrected hardware label used here.
- [InferMatrixLab/system1-omni](https://github.com/InferMatrixLab/system1-omni/blob/3a93485528205ce0796a456a01b4e75b55440a1c/benchmarks/prefill_batching/README.md), on the first search, 2026-12-23: The driver/scheduler labels this H200 device L20X.
- [InferMatrixLab/system1-omni](https://github.com/InferMatrixLab/system1-omni/blob/3a93485528205ce0796a456a01b4e75b55440a1c/recipe/open_jev/validation.md), on the first search, 2026-12-23: NVIDIA H200, 143771 MiB (reported as \`NVIDIA L20X\` in the archived device metadata);
- [InferMatrixLab/system1-omni](https://github.com/InferMatrixLab/system1-omni/blob/3a93485528205ce0796a456a01b4e75b55440a1c/recipe/pplx_decider/README.md), on the first search, 2026-12-23: labeled L20X are the H200 target. The kept primary is head
- [InferMatrixLab/system1-omni](https://github.com/InferMatrixLab/system1-omni/blob/3a93485528205ce0796a456a01b4e75b55440a1c/recipe/pplx_decider/install_causal_conv1d.py), on the first search, 2026-12-23: install this package. Lab GPUs labeled L20X are the H200 target and may
- [InferMatrixLab/system1-omni](https://github.com/InferMatrixLab/system1-omni/blob/3a93485528205ce0796a456a01b4e75b55440a1c/src/models/pplx_decider/conv.py), on the first search, 2026-12-23: Lab GPUs labeled \`\`NVIDIA L20X\`\` are the H200 target. That label can report
- [Jianyu010/gpu\_daemon](https://github.com/Jianyu010/gpu_daemon/blob/66434ecb03851bcf5e1975daf9004b57b27a6649/docs/architecture/phase4/GOVERNANCE.md), on the first search, 2026-12-23: \*\*Verification:\*\* 9/9 E2E cases PASS on Node\_H200 (L20X sm\_89, CUDA 13.0, 3× GPU).
- [Jianyu010/gpu\_daemon](https://github.com/Jianyu010/gpu_daemon/blob/66434ecb03851bcf5e1975daf9004b57b27a6649/docs/architecture/phase4p5_ipc_socket/OVERVIEW.md), on the first search, 2026-12-23: Verified on Node\_H200 (L20X sm\_89, CUDA 13.0, 3× GPU), 2026-05-29. \`ipc\_e2e\_runner --all\`
- [Jianyu010/gpu\_daemon](https://github.com/Jianyu010/gpu_daemon/blob/66434ecb03851bcf5e1975daf9004b57b27a6649/docs/architecture/phase4p5_ipc_socket/PROGRESS.md), on the first search, 2026-12-23: \*\*Status: COMPLETE\*\* — verified on Node\_H200 (L20X, CUDA 13.0, sm\_89, 3× GPU), 2026-05-29.
- [inclusionAI/Duo](https://github.com/inclusionAI/Duo/blob/068e357ede2bdea233b408645301e522f560da73/duo/runtime/tools/utils.py), on the first search, 2026-12-23: \# note hard code for h200 as h200 is detected as L20X in aistudio
- [mglyn/asymsparse](https://github.com/mglyn/asymsparse/blob/ed27ab1d409b252fc204d755e1262439b151d96e/asymsparse/benchmarks/run.py), on the first search, 2026-12-23: if gpu == 'NVIDIA L20X':gpu='NVIDIA H200'
- [Jianyu010/gpu\_daemon](https://github.com/Jianyu010/gpu_daemon/blob/66434ecb03851bcf5e1975daf9004b57b27a6649/docs/architecture/phase3_pipeline/IMPLEMENTATION_PLAN.md), found 2026-12-31: \| \~\~RowStripe/CrossStripe/FullBarrier not hardware-E2E verified\~\~ \| G8, closed 2026-05-26; moved 2026-05-27 \| \`src/scheduler\_daemons.cu\`, \`tests/phase3\_e2e\_runner.cu\` \| \*\*Closed.\*\* Bug fixed: \`PromoteReadyWaitingJobs\` used \`OMNI\_RETRY\_LIMIT\` + \`return\` on pq-full, blocking ScoreBoardWatcher. Fix: \`P

Saying it is not the H200:

- [hsliuustc0106/vllm-omni-cookbook](https://github.com/hsliuustc0106/vllm-omni-cookbook/blob/d327b1f563501a01cb503b415149bf6d74ef1147/omni/qwen3-tts/index.md), on the first search, 2026-12-23: \| \*\*H200\*\* \| NVIDIA L20X 141GB \| Ada-class (reports as \`NVIDIA L20X\`; \*\*not\*\* a true H200) \| 2026-06-08 \|
- [hsliuustc0106/vllm-omni-cookbook](https://github.com/hsliuustc0106/vllm-omni-cookbook/blob/d327b1f563501a01cb503b415149bf6d74ef1147/omni/qwen3-tts/index.md), on the first search, 2026-12-23: Both runs: 1 GPU for Stage 0 (Talker), 1 GPU for Stage 1 (Code2Wav), single replica. The "H200" box label maps to \`data/h200/\` for path continuity; the silicon is an Ada-class L20X, so read it as a cheaper-streaming-target floor, not an H200 ceiling.

## L20D: 3 repositories say B300

- [CyberSecurityErial/fuse](https://github.com/CyberSecurityErial/fuse/blob/f9d4fb6393b52f5544845807d41d9f55cf85742a/scripts/l20d.py), on the first search, 2026-12-23: hardware\_user\_description='B300 (reported name may be L20D)', physical\_devices=devices,
- [lengrongfu/gc-moe](https://github.com/lengrongfu/gc-moe/blob/2cfe272e3df8d798e466ef7a1524064d01c1231e/docs/b300_gc_moe.md), on the first search, 2026-12-23: 数据日期：2026-10-31。设备：8 × NVIDIA B300（设备报告名 NVIDIA L20D）。数据模式：FP8 激活、FP4 routed 权重；PyTorch 2.11.0+cu130，CuTe DSL 4.8.1。
- [lengrongfu/gc-moe](https://github.com/lengrongfu/gc-moe/blob/2cfe272e3df8d798e466ef7a1524064d01c1231e/docs/b300_gc_moe_se.md), on the first search, 2026-12-23: 数据日期：2026-10-31。设备：8 × NVIDIA B300（设备报告名 NVIDIA L20D）。数据模式：FP8 激活、FP4 routed 权重、FP8 shared 权重；PyTorch 2.11.0+cu130，CuTe DSL 4.8.1。
- [macrogrants/alibaba-gc-moe](https://github.com/macrogrants/alibaba-gc-moe/blob/740d1f9d2b0090d23a188e3d841e0b75e6cb0c9c/docs/README.md), on the first search, 2026-12-23: On eight NVIDIA L20D (B300) GPUs, the FP8/FP4 results cover GLM5.2 and DSV4.1-Flash.
- [macrogrants/alibaba-gc-moe](https://github.com/macrogrants/alibaba-gc-moe/blob/740d1f9d2b0090d23a188e3d841e0b75e6cb0c9c/docs/sm103/b300_gc_moe.md), on the first search, 2026-12-23: 2026-11-15；GC MoE 0.6.2；DeepGEMM MegaMoE 2.8.2+fcad603；8 × NVIDIA B300（设备报告名 L20D，compute capability 10.3），CUDA Graph。FP8 激活、FP4 routed 权重。
- [macrogrants/alibaba-gc-moe](https://github.com/macrogrants/alibaba-gc-moe/blob/740d1f9d2b0090d23a188e3d841e0b75e6cb0c9c/docs/sm103/b300_gc_moe_se.md), on the first search, 2026-12-23: 2026-11-15；GC MoE 0.6.2；DeepGEMM MegaMoE 2.8.2+fcad603；8 × NVIDIA B300（设备报告名 L20D，compute capability 10.3），CUDA Graph。FP8 激活、FP4 routed 权重、FP8 shared 权重。
- [macrogrants/alibaba-gc-moe](https://github.com/macrogrants/alibaba-gc-moe/blob/740d1f9d2b0090d23a188e3d841e0b75e6cb0c9c/docs/sm103/b300_nvfp4_gc_moe.md), on the first search, 2026-12-23: 2026-12-10，GC MoE \`0.10.2\`，8 × NVIDIA B300（L20D，CC 10.3），EP=8，primary context，PyTorch 2.11.0+cu130。DeepGEMM \`2.8.2\`（\`157a27395be51d158943c54e0228e2d3228ff586\`）。FlashInfer \`0.7.6\`（\`c15d50bc\`，Python 3.10）。每个算子使用同一份随机 BF16 原始权重、激活、路由 ID 和分数。
- [macrogrants/alibaba-gc-moe](https://github.com/macrogrants/alibaba-gc-moe/blob/740d1f9d2b0090d23a188e3d841e0b75e6cb0c9c/docs/sm103/b300_nvfp4_gc_moe_se.md), on the first search, 2026-12-23: 2026-12-10，GC MoE \`0.10.2\`，8 × NVIDIA B300（L20D，CC 10.3），EP=8，primary context，PyTorch 2.11.0+cu130。DeepGEMM \`2.8.2\`（\`157a27395be51d158943c54e0228e2d3228ff586\`）。每个算子使用同一份随机 BF16 原始权重、激活、路由 ID 和分数。

## L20A: 1 repository says GB200

- [macrogrants/alibaba-gc-moe](https://github.com/macrogrants/alibaba-gc-moe/blob/740d1f9d2b0090d23a188e3d841e0b75e6cb0c9c/docs/README.md), on the first search, 2026-12-23: GLM5.2 and DSV4.1-Flash on 32 NVIDIA L20A (GB200) GPUs. Kimi K3 results cover 8, 16 and 32 GPUs.
- [macrogrants/alibaba-gc-moe](https://github.com/macrogrants/alibaba-gc-moe/blob/740d1f9d2b0090d23a188e3d841e0b75e6cb0c9c/docs/sm100/gb200_gc_moe.md), on the first search, 2026-12-23: 2026-11-09；GC MoE 0.5.0；DeepGEMM MegaMoE 2.8.2+local；32 × NVIDIA GB200（设备报告名 L20A，compute capability 10.0），CUDA Graph。FP8 激活、FP4 routed 权重。
- [macrogrants/alibaba-gc-moe](https://github.com/macrogrants/alibaba-gc-moe/blob/740d1f9d2b0090d23a188e3d841e0b75e6cb0c9c/docs/sm100/gb200_gc_moe_k3.md), on the first search, 2026-12-23: 2026-11-28 · GC MoE 0.7.1 · NVIDIA GB200（L20A）· CUDA Graph · 带 prefix 的 Kimi K3 decode。输入为注意力后的 BF16 hidden states，输出为 routed 分支经 RMSNorm 和 BF16 升维后与 shared expert、prefix 的 BF16 加和。
- [macrogrants/alibaba-gc-moe](https://github.com/macrogrants/alibaba-gc-moe/blob/740d1f9d2b0090d23a188e3d841e0b75e6cb0c9c/docs/sm100/gb200_gc_moe_se.md), on the first search, 2026-12-23: 2026-11-09；GC MoE 0.5.0；DeepGEMM MegaMoE 2.8.2+local；32 × NVIDIA GB200（设备报告名 L20A，compute capability 10.0），CUDA Graph。FP8 激活、FP4 routed 权重、FP8 shared 权重。

## L20Y: 1 repository says H800

- [rednote-machine-learning/RedKnot](https://github.com/rednote-machine-learning/RedKnot/blob/95e3ad4a45a38d7baafd90bb9d0e068b8aee8b4e/deepinfer/redknot/KVCacheManager/transfer.py), found 2026-12-31: 1. \*\*Hardware Link Profiles & DeepSeek-V4.1-Flash Memory Layout\*\* (\`ascend950dt\`, \`h200\`, \`h800\_l20y\`)

## L20Z: 1 repository says H100

- [macrogrants/alibaba-gc-moe](https://github.com/macrogrants/alibaba-gc-moe/blob/740d1f9d2b0090d23a188e3d841e0b75e6cb0c9c/docs/README.md), on the first search, 2026-12-23: DSV4.1-Flash on eight NVIDIA L20Z (H100) GPUs.

## M403: 1 repository says H200

- [chiakicage/cxldsagr](https://github.com/chiakicage/cxldsagr/blob/a7c56442167f70b27f19f3d147bbe93eba0de1f0/docs/agents/kda/deepseek_topk_wrapper/t3_checkpoint.md), on the first search, 2026-12-23: Hardware/software were PyTorch-reported NVIDIA H200 (nvidia-smi NVIDIA M403),
- [chiakicage/cxldsagr](https://github.com/chiakicage/cxldsagr/blob/a7c56442167f70b27f19f3d147bbe93eba0de1f0/experiments/deepseek_v32_mfu/README.md), on the first search, 2026-12-23: 本组运行于 GPU0 的 H200 SXM（名称字段为 NVIDIA M403，SM90），CPU 绑定

## B30Z: 1 repository says B300

- [RuiyangSi/Faster-MetaQuery](https://github.com/RuiyangSi/Faster-MetaQuery/blob/26c5445b6bf13d4056e6ba0a692742cddb9cd67a/rba/GOAL.md), on the first search, 2026-12-23: - 4 NVIDIA B300 (B30Z, sm\_103a, 275 GB each), numbered 0–3 in the sandbox (\`nvidia-smi\` order). (Phase 1 had 3; card 3 was added in phase 2.)

## B20Z: 1 repository says B200

- [FreedomIntelligence/NumericBridge](https://github.com/FreedomIntelligence/NumericBridge/blob/c67b275fe0543deeb4ed0b8bb02a844131090662/community/records/README.md), on the first search, 2026-12-23: - \*\*Alias normalization\*\*: The search index normalizes \`H20Z → NVIDIA H200\`, \`B20Z → NVIDIA B200\`, and \`910\_9382 → Ascend 910C\` while keeping device counts and execution settings on the config; unknown names remain searchable verbatim.
- [FreedomIntelligence/NumericBridge](https://github.com/FreedomIntelligence/NumericBridge/blob/c67b275fe0543deeb4ed0b8bb02a844131090662/community/records/search.py), on the first search, 2026-12-23: \# B20Z is the device name the B200 host reports (PCI 10de:2bb9), as H20Z is for H200.
- [FreedomIntelligence/NumericBridge](https://github.com/FreedomIntelligence/NumericBridge/blob/c67b275fe0543deeb4ed0b8bb02a844131090662/community/site/README.md), on the first search, 2026-12-23: - \*\*Recommendation & alias rules\*\*: Recommendations require pinned versions, coverage, acceptance, and solution→issue + verification→workload links. Search-index hardware aliases normalize \`H20Z → NVIDIA H200\`, \`B20Z → NVIDIA B200\`, and \`910\_9382 → Ascend 910C\` while keeping device counts/settings i
- [FreedomIntelligence/NumericBridge](https://github.com/FreedomIntelligence/NumericBridge/blob/c67b275fe0543deeb4ed0b8bb02a844131090662/docs/community-storage.md), on the first search, 2026-12-23: - \*\*Explicit \`B20Z → B200\` flags (\`--b200-evaluation ID\`, \`--b200-case ID\`)\*\*: Allow standalone case-insensitive \`B20Z → B200\` in evaluation \`title\`, \`content.title\`, \`differences\`, and side \`hardware\`/\`label\` (preserving counts/separators like \`2xB20Z → 2xB200\`), and in case \`details.request.hardwa
- [FreedomIntelligence/NumericBridge](https://github.com/FreedomIntelligence/NumericBridge/blob/c67b275fe0543deeb4ed0b8bb02a844131090662/tests/test_catalog_store_b200.py), on the first search, 2026-12-23: '--b200-evaluation', 'run-b20z', '--b200-evaluation', 'second-run', '--b200-case', 'linked-case'\]
