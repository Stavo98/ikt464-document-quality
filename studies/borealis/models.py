"""Load one pinned checkpoint at a time using the original BF16 generation settings."""

import gc
import time
from pathlib import Path


def load(model, config):
    import torch
    from huggingface_hub import snapshot_download

    if config["runtime"]["device"] == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable. Check the PyTorch installation or set runtime.device to cpu.")
    snapshot = snapshot_download(
        repo_id=model["repo_id"], revision=model["revision"],
        allow_patterns=["*.json", "*.safetensors", "*.model", "*.jinja", "*.txt"],
    )
    backend = TransformersBackend(Path(snapshot), config)
    backend.load_model()
    return backend


class TransformersBackend:
    """Gemma 3 multimodal class, with only text supplied to the native template."""

    def __init__(self, snapshot: Path, config: dict):
        import torch
        from transformers import AutoProcessor

        self.torch, self.config, self.snapshot = torch, config, snapshot
        self.processor = AutoProcessor.from_pretrained(str(snapshot), local_files_only=True,
                                                       trust_remote_code=False)
        self.model = None

    def _encode(self, prompt: str):
        messages = [{"role": "user", "content": [{"type": "text", "text": prompt}]}]
        return self.processor.apply_chat_template(messages, add_generation_prompt=True,
                                                  tokenize=True, return_dict=True,
                                                  return_tensors="pt",
                                                  processor_kwargs={"truncation": False})

    def load_model(self) -> None:
        from transformers import Gemma3ForConditionalGeneration

        torch = self.torch
        runtime = self.config.get("runtime", {})
        device_kind = runtime.get("device", "cuda")
        if device_kind not in {"cuda", "cpu"}:
            raise ValueError("runtime.device must be cuda or cpu.")
        if device_kind == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("The selected CUDA runtime is unavailable.")
        torch.set_num_threads(int(runtime.get("cpu_threads", 6)))
        memory = runtime.get("max_memory")
        if memory:
            memory = {int(k) if str(k).isdigit() else k: v for k, v in memory.items()}
        self.model = Gemma3ForConditionalGeneration.from_pretrained(
            str(self.snapshot), local_files_only=True, trust_remote_code=False,
            dtype=torch.bfloat16, device_map="auto" if device_kind == "cuda" else {"": "cpu"},
            max_memory=memory, attn_implementation=runtime.get("attention", "sdpa"),
            use_safetensors=True)
        if "disk" in set(getattr(self.model, "hf_device_map", {}).values()):
            raise RuntimeError("Model requires disk offload; choose a larger runtime for this run.")
        self.model.eval()

    def generate(self, prompt: str, seed: int) -> dict:
        from transformers import set_seed

        if self.model is None:
            raise RuntimeError("load_model must be called before generation.")
        options = self.config["generation"]
        encoded = self._encode(prompt)
        input_tokens = int(encoded["input_ids"].shape[-1])
        if input_tokens + options["max_new_tokens"] > options["context_tokens"]:
            raise ValueError("Prompt exceeds frozen context allowance; truncation is forbidden.")
        device = self.model.get_input_embeddings().weight.device
        if device.type == "meta":
            device = self.torch.device("cuda:0")
        encoded = encoded.to(device)
        set_seed(seed)
        kwargs = {key: options[key] for key in ("max_new_tokens", "temperature", "top_p",
                                               "top_k", "min_p", "repetition_penalty", "do_sample")}
        kwargs.update(typical_p=1.0, epsilon_cutoff=0.0, eta_cutoff=0.0,
                      no_repeat_ngram_size=0, num_beams=1)
        started = time.perf_counter()
        with self.torch.inference_mode():
            output = self.model.generate(**encoded, **kwargs)
        if self.torch.cuda.is_available():
            self.torch.cuda.synchronize()
        tokens = output[0, input_tokens:]
        eos = self.model.generation_config.eos_token_id
        eos_ids = set(eos if isinstance(eos, list) else [eos])
        truncated = len(tokens) >= options["max_new_tokens"] and int(tokens[-1]) not in eos_ids
        return {"raw_text": self.processor.decode(tokens, skip_special_tokens=True),
                "input_tokens": input_tokens, "output_tokens": len(tokens),
                "truncated": truncated, "wall_seconds": round(time.perf_counter() - started, 6)}

    def close(self) -> None:
        self.model = None
        self.processor = None
        gc.collect()
        if self.torch.cuda.is_available():
            self.torch.cuda.empty_cache()
