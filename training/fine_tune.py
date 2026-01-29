#!/usr/bin/env python3
"""Fine-tune LLM on your messages using MLX (Apple Silicon optimized).

This script uses MLX-LM for efficient fine-tuning on Apple Silicon Macs.
Supports LoRA/QLoRA for memory-efficient training.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path


def check_mlx_installed() -> bool:
    """Check if MLX and MLX-LM are installed."""
    try:
        import mlx
        import mlx_lm
        return True
    except ImportError:
        return False


def install_mlx():
    """Install MLX dependencies."""
    print("Installing MLX dependencies...")
    subprocess.run([
        sys.executable, '-m', 'pip', 'install',
        'mlx', 'mlx-lm', '--upgrade'
    ], check=True)
    print("MLX installed successfully!")


def create_mlx_config(
    output_dir: Path,
    model_name: str,
    train_data: Path,
    eval_data: Path,
    lora_rank: int = 8,
    lora_layers: int = 16,
    batch_size: int = 4,
    learning_rate: float = 1e-5,
    epochs: int = 3,
    max_seq_length: int = 512,
) -> Path:
    """Create MLX-LM training configuration.

    Args:
        output_dir: Directory for output files
        model_name: Base model name (HuggingFace path)
        train_data: Path to training JSONL
        eval_data: Path to evaluation JSONL
        lora_rank: LoRA rank (higher = more capacity, more memory)
        lora_layers: Number of layers to apply LoRA
        batch_size: Training batch size
        learning_rate: Learning rate
        epochs: Number of training epochs
        max_seq_length: Maximum sequence length

    Returns:
        Path to config file
    """
    config = {
        "model": model_name,
        "train_data": str(train_data),
        "valid_data": str(eval_data),
        "adapter_path": str(output_dir / "adapters"),
        "lora_rank": lora_rank,
        "lora_layers": lora_layers,
        "batch_size": batch_size,
        "learning_rate": learning_rate,
        "epochs": epochs,
        "max_seq_length": max_seq_length,
        "save_every": 100,
        "test_batches": 10,
        "seed": 42,
    }

    config_path = output_dir / "training_config.json"
    output_dir.mkdir(parents=True, exist_ok=True)

    with open(config_path, 'w') as f:
        json.dump(config, f, indent=2)

    return config_path


def fine_tune_mlx(
    train_data: Path,
    eval_data: Path,
    output_dir: Path,
    model_name: str = "mlx-community/Llama-3.2-3B-Instruct-4bit",
    lora_rank: int = 8,
    batch_size: int = 4,
    learning_rate: float = 1e-5,
    epochs: int = 3,
    max_seq_length: int = 512,
) -> Path:
    """Run fine-tuning using MLX-LM.

    Args:
        train_data: Path to training JSONL file
        eval_data: Path to evaluation JSONL file
        output_dir: Directory for output files
        model_name: HuggingFace model path (preferably MLX-quantized)
        lora_rank: LoRA rank
        batch_size: Batch size
        learning_rate: Learning rate
        epochs: Number of epochs
        max_seq_length: Maximum sequence length

    Returns:
        Path to trained adapter
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    adapter_path = output_dir / "adapters"

    print(f"\n{'='*60}")
    print(f"Fine-tuning Configuration")
    print(f"{'='*60}")
    print(f"Base Model: {model_name}")
    print(f"Training Data: {train_data}")
    print(f"Eval Data: {eval_data}")
    print(f"Output: {adapter_path}")
    print(f"LoRA Rank: {lora_rank}")
    print(f"Batch Size: {batch_size}")
    print(f"Learning Rate: {learning_rate}")
    print(f"Epochs: {epochs}")
    print(f"Max Seq Length: {max_seq_length}")
    print(f"{'='*60}\n")

    # Build MLX-LM command
    cmd = [
        sys.executable, '-m', 'mlx_lm.lora',
        '--model', model_name,
        '--train',
        '--data', str(train_data.parent),
        '--adapter-path', str(adapter_path),
        '--batch-size', str(batch_size),
        '--lora-rank', str(lora_rank),
        '--learning-rate', str(learning_rate),
        '--iters', str(epochs * 100),  # Approximate iterations
        '--save-every', '50',
        '--test-batches', '10',
    ]

    print(f"Running: {' '.join(cmd)}\n")

    try:
        subprocess.run(cmd, check=True)
        print(f"\n{'='*60}")
        print(f"Fine-tuning complete!")
        print(f"Adapter saved to: {adapter_path}")
        print(f"{'='*60}")
        return adapter_path
    except subprocess.CalledProcessError as e:
        print(f"Error during fine-tuning: {e}")
        raise


def test_model(
    adapter_path: Path,
    model_name: str = "mlx-community/Llama-3.2-3B-Instruct-4bit",
    prompt: str = "Reply to this conversation naturally:\n\nFriend: hey whats up\nFriend: you free tonight?",
):
    """Test the fine-tuned model with a sample prompt.

    Args:
        adapter_path: Path to LoRA adapter
        model_name: Base model name
        prompt: Test prompt
    """
    print(f"\n{'='*60}")
    print("Testing fine-tuned model")
    print(f"{'='*60}")
    print(f"Prompt: {prompt}\n")

    cmd = [
        sys.executable, '-m', 'mlx_lm.generate',
        '--model', model_name,
        '--adapter-path', str(adapter_path),
        '--prompt', prompt,
        '--max-tokens', '100',
    ]

    subprocess.run(cmd)


def main():
    parser = argparse.ArgumentParser(
        description='Fine-tune LLM on your messages using MLX (Apple Silicon)'
    )
    parser.add_argument(
        '--train-data',
        type=Path,
        default=Path('training/data/training_data_train.jsonl'),
        help='Training data JSONL'
    )
    parser.add_argument(
        '--eval-data',
        type=Path,
        default=Path('training/data/training_data_eval.jsonl'),
        help='Evaluation data JSONL'
    )
    parser.add_argument(
        '--output',
        type=Path,
        default=Path('training/output'),
        help='Output directory'
    )
    parser.add_argument(
        '--model',
        type=str,
        default='mlx-community/Llama-3.2-3B-Instruct-4bit',
        help='Base model (HuggingFace path)'
    )
    parser.add_argument(
        '--lora-rank',
        type=int,
        default=8,
        help='LoRA rank (default: 8)'
    )
    parser.add_argument(
        '--batch-size',
        type=int,
        default=4,
        help='Batch size (default: 4)'
    )
    parser.add_argument(
        '--lr',
        type=float,
        default=1e-5,
        help='Learning rate (default: 1e-5)'
    )
    parser.add_argument(
        '--epochs',
        type=int,
        default=3,
        help='Number of epochs (default: 3)'
    )
    parser.add_argument(
        '--max-seq-length',
        type=int,
        default=512,
        help='Maximum sequence length (default: 512)'
    )
    parser.add_argument(
        '--install-mlx',
        action='store_true',
        help='Install MLX dependencies first'
    )
    parser.add_argument(
        '--test-only',
        action='store_true',
        help='Only test existing adapter'
    )

    args = parser.parse_args()

    # Check/install MLX
    if args.install_mlx or not check_mlx_installed():
        install_mlx()

    if not check_mlx_installed():
        print("Error: MLX not installed. Run with --install-mlx")
        sys.exit(1)

    adapter_path = args.output / "adapters"

    if args.test_only:
        if not adapter_path.exists():
            print(f"Error: No adapter found at {adapter_path}")
            sys.exit(1)
        test_model(adapter_path, args.model)
        return

    # Check training data exists
    if not args.train_data.exists():
        print(f"Error: Training data not found: {args.train_data}")
        print("Run prepare_data.py first to create training data.")
        sys.exit(1)

    # Run fine-tuning
    adapter_path = fine_tune_mlx(
        train_data=args.train_data,
        eval_data=args.eval_data,
        output_dir=args.output,
        model_name=args.model,
        lora_rank=args.lora_rank,
        batch_size=args.batch_size,
        learning_rate=args.lr,
        epochs=args.epochs,
        max_seq_length=args.max_seq_length,
    )

    # Test the model
    test_model(adapter_path, args.model)


if __name__ == '__main__':
    main()
