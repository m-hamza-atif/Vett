import argparse
import json
from collections import Counter
from importlib.metadata import version
from pathlib import Path

import torch
from bitsandbytes.functional import quantize_4bit
from datasets import Dataset
from peft import LoraConfig
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, set_seed
from trl import SFTConfig, SFTTrainer

BASE_MODEL = "meta-llama/Llama-3.2-3B-Instruct"


def load_training_rows(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    ideas = Counter(row["idea_id"] for row in rows)
    keys = {(row["idea_id"], row["request"]["dimension"]) for row in rows}
    if (len(rows) != 312 or len(ideas) != 52 or set(ideas.values()) != {6} or len(keys) != len(rows)
            or any(row["dataset_version"] != "v2" or row["reviewed"] is not False for row in rows)):
        raise ValueError("Upload Vett's v2 train.jsonl with 312 rows across 52 ideas.")
    return [{"prompt": row["prompt"], "completion": row["completion"]} for row in rows]


def train(path: Path, output: Path, epochs: float, max_steps: int) -> None:
    if not torch.cuda.is_available():
        raise RuntimeError("Select a CUDA GPU runtime in Colab first.")
    bf16 = torch.cuda.is_bf16_supported(including_emulation=False)
    dtype = torch.bfloat16 if bf16 else torch.float16
    probe = torch.ones(64, device="cuda", dtype=dtype)
    quantize_4bit(probe, quant_type="nf4")
    print(f"4-bit CUDA preflight passed ({torch.version.cuda}, {dtype}).", flush=True)
    dataset = Dataset.from_list(load_training_rows(path))
    print(f"GPU: {torch.cuda.get_device_name()}. Training rows: {len(dataset)}.", flush=True)
    print(f"Loading tokenizer and base model: {BASE_MODEL}", flush=True)
    set_seed(42)
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    quantization = BitsAndBytesConfig(
        load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=dtype,
    )
    model = AutoModelForCausalLM.from_pretrained(
        BASE_MODEL, quantization_config=quantization, device_map={"": 0}, torch_dtype=dtype,
    )
    model.config.use_cache = False
    lora = LoraConfig(
        r=16, lora_alpha=32, lora_dropout=0.05, bias="none", task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )
    args = SFTConfig(
        output_dir=str(output / "checkpoints"), max_length=1024, num_train_epochs=epochs,
        max_steps=max_steps, per_device_train_batch_size=2, gradient_accumulation_steps=8,
        learning_rate=2e-4, lr_scheduler_type="cosine", warmup_ratio=0.03,
        gradient_checkpointing=True, gradient_checkpointing_kwargs={"use_reentrant": False},
        optim="paged_adamw_8bit", bf16=bf16, fp16=not bf16, completion_only_loss=True,
        logging_steps=0.125, disable_tqdm=True, seed=42, report_to="none", save_strategy="no",
    )
    trainer = SFTTrainer(model=model, args=args, train_dataset=dataset, processing_class=tokenizer, peft_config=lora)
    print("Starting QLoRA training. Loss updates are spaced about 12.5% of the run apart.", flush=True)
    result = trainer.train()
    print(f"Saving the LoRA adapter and metrics to {output}", flush=True)
    trainer.save_model(str(output / "adapter"))
    tokenizer.save_pretrained(output / "adapter")
    meta = {
        "base": BASE_MODEL, "revision": getattr(model.config, "_commit_hash", None),
        "gpu": torch.cuda.get_device_name(), "training_rows": len(dataset),
        "quantization": quantization.to_dict(), "lora": lora.to_dict(),
        "training_args": args.to_dict(), "metrics": result.metrics,
        "packages": {name: version(name) for name in ["torch", "transformers", "trl", "peft", "bitsandbytes", "datasets"]},
    }
    (output / "training_metrics.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--train", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("vett_adapter"))
    parser.add_argument("--epochs", type=float, default=1)
    parser.add_argument("--max-steps", type=int, default=-1)
    args = parser.parse_args()
    train(args.train, args.output, args.epochs, args.max_steps)
