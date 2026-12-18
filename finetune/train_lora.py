"""Train a Qwen3 LoRA adapter with Unsloth; requires a compatible Linux/CUDA setup."""

from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="Qwen/Qwen3-8B")
    parser.add_argument("--train-file", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--merged-dir", type=Path)
    parser.add_argument("--epochs", type=float, default=3.0)
    parser.add_argument("--learning-rate", type=float, default=1e-4)
    parser.add_argument("--max-length", type=int, default=2048)
    args = parser.parse_args()

    import torch
    from datasets import load_dataset
    from trl import SFTConfig, SFTTrainer
    from unsloth import FastLanguageModel

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU is required; no CPU-only fallback is provided for the 8B model")
    if not args.train_file.is_file():
        raise FileNotFoundError(args.train_file)

    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=args.model,
        max_seq_length=args.max_length,
        load_in_4bit=True,
    )
    model = FastLanguageModel.get_peft_model(
        model,
        r=16,
        lora_alpha=32,
        lora_dropout=0.05,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        bias="none",
        use_gradient_checkpointing="unsloth",
    )

    dataset = load_dataset("json", data_files=str(args.train_file), split="train")

    def render(example: dict) -> dict:
        try:
            text = tokenizer.apply_chat_template(
                example["messages"], tokenize=False, add_generation_prompt=False, enable_thinking=False
            )
        except TypeError:
            text = tokenizer.apply_chat_template(
                example["messages"], tokenize=False, add_generation_prompt=False
            )
        if tokenizer.eos_token and not text.endswith(tokenizer.eos_token):
            text += tokenizer.eos_token
        return {"text": text}

    dataset = dataset.map(render, remove_columns=dataset.column_names)
    bf16 = torch.cuda.is_bf16_supported()
    config = SFTConfig(
        output_dir=str(args.output_dir),
        dataset_text_field="text",
        max_length=args.max_length,
        packing=False,
        per_device_train_batch_size=2,
        gradient_accumulation_steps=8,
        num_train_epochs=args.epochs,
        learning_rate=args.learning_rate,
        logging_steps=10,
        save_strategy="epoch",
        bf16=bf16,
        fp16=not bf16,
        optim="adamw_8bit",
        report_to=[],
        seed=42,
    )
    trainer = SFTTrainer(
        model=model,
        processing_class=tokenizer,
        train_dataset=dataset,
        args=config,
    )
    trainer.train()
    model.save_pretrained(args.output_dir)
    tokenizer.save_pretrained(args.output_dir)

    if args.merged_dir:
        FastLanguageModel.save_pretrained_merged(
            model,
            tokenizer,
            save_directory=str(args.merged_dir),
            save_method="merged_16bit",
        )


if __name__ == "__main__":
    main()
