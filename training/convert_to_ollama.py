#!/usr/bin/env python3
"""Convert fine-tuned MLX model to Ollama format.

This script merges LoRA adapters with the base model and creates
an Ollama-compatible model for use with PigeonAI.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def merge_adapter_mlx(
    base_model: str,
    adapter_path: Path,
    output_path: Path,
) -> Path:
    """Merge LoRA adapter with base model using MLX.

    Args:
        base_model: HuggingFace model path
        adapter_path: Path to LoRA adapter
        output_path: Path to save merged model

    Returns:
        Path to merged model
    """
    print(f"Merging adapter with base model...")
    print(f"  Base: {base_model}")
    print(f"  Adapter: {adapter_path}")
    print(f"  Output: {output_path}")

    output_path.mkdir(parents=True, exist_ok=True)

    cmd = [
        sys.executable, '-m', 'mlx_lm.fuse',
        '--model', base_model,
        '--adapter-path', str(adapter_path),
        '--save-path', str(output_path),
    ]

    subprocess.run(cmd, check=True)
    print(f"Merged model saved to: {output_path}")
    return output_path


def convert_to_gguf(
    model_path: Path,
    output_path: Path,
    quantization: str = "q4_k_m",
) -> Path:
    """Convert model to GGUF format for Ollama.

    Args:
        model_path: Path to merged model
        output_path: Path to save GGUF file
        quantization: Quantization type (q4_k_m recommended)

    Returns:
        Path to GGUF file
    """
    print(f"\nConverting to GGUF format...")
    print(f"  Quantization: {quantization}")

    # Check if llama.cpp converter is available
    converter_paths = [
        Path.home() / "llama.cpp" / "convert_hf_to_gguf.py",
        Path("/opt/homebrew/opt/llama.cpp/bin/convert_hf_to_gguf.py"),
        Path("./llama.cpp/convert_hf_to_gguf.py"),
    ]

    converter = None
    for p in converter_paths:
        if p.exists():
            converter = p
            break

    if not converter:
        print("\nllama.cpp converter not found.")
        print("Install it with: brew install llama.cpp")
        print("Or clone: git clone https://github.com/ggerganov/llama.cpp.git")
        print("\nAlternatively, use the manual conversion method below.")
        return None

    output_path.parent.mkdir(parents=True, exist_ok=True)
    gguf_path = output_path.with_suffix('.gguf')

    cmd = [
        sys.executable, str(converter),
        str(model_path),
        '--outfile', str(gguf_path),
        '--outtype', quantization,
    ]

    subprocess.run(cmd, check=True)
    print(f"GGUF model saved to: {gguf_path}")
    return gguf_path


def create_ollama_modelfile(
    model_path: Path,
    output_path: Path,
    model_name: str = "pigeonai-style",
    system_prompt: str = None,
) -> Path:
    """Create Ollama Modelfile.

    Args:
        model_path: Path to GGUF model or model directory
        output_path: Path to save Modelfile
        model_name: Name for the Ollama model
        system_prompt: Custom system prompt

    Returns:
        Path to Modelfile
    """
    if system_prompt is None:
        system_prompt = """You are a personal AI assistant that writes messages exactly like the user.
Match their vocabulary, sentence structure, emoji usage, punctuation style, and overall vibe.
Be natural and authentic - respond as if you ARE the user texting their friends.
Keep responses concise and casual unless the context calls for something different."""

    modelfile_content = f'''# PigeonAI Custom Style Model
# Fine-tuned on your personal messages

FROM {model_path}

# System prompt for style matching
SYSTEM """{system_prompt}"""

# Parameters tuned for natural conversation
PARAMETER temperature 0.7
PARAMETER top_p 0.9
PARAMETER top_k 40
PARAMETER repeat_penalty 1.1
PARAMETER num_predict 256

# Template for chat format
TEMPLATE """{{{{ if .System }}}}<|start_header_id|>system<|end_header_id|>

{{{{ .System }}}}<|eot_id|>{{{{ end }}}}{{{{ if .Prompt }}}}<|start_header_id|>user<|end_header_id|>

{{{{ .Prompt }}}}<|eot_id|>{{{{ end }}}}<|start_header_id|>assistant<|end_header_id|>

{{{{ .Response }}}}<|eot_id|>"""
'''

    output_path.parent.mkdir(parents=True, exist_ok=True)
    modelfile_path = output_path / "Modelfile"

    with open(modelfile_path, 'w') as f:
        f.write(modelfile_content)

    print(f"Modelfile created: {modelfile_path}")
    return modelfile_path


def create_ollama_model(
    modelfile_path: Path,
    model_name: str = "pigeonai-style",
) -> bool:
    """Create Ollama model from Modelfile.

    Args:
        modelfile_path: Path to Modelfile
        model_name: Name for the model

    Returns:
        True if successful
    """
    print(f"\nCreating Ollama model: {model_name}")

    cmd = ['ollama', 'create', model_name, '-f', str(modelfile_path)]

    try:
        subprocess.run(cmd, check=True)
        print(f"\nSuccess! Model '{model_name}' created.")
        print(f"\nTo use in PigeonAI, update your .env:")
        print(f"  OLLAMA_MODEL={model_name}")
        print(f"\nOr test it directly:")
        print(f"  ollama run {model_name}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"Error creating Ollama model: {e}")
        return False
    except FileNotFoundError:
        print("Error: Ollama not found. Make sure it's installed and running.")
        return False


def alternative_conversion_instructions(adapter_path: Path, base_model: str):
    """Print manual conversion instructions if automatic fails."""
    print(f"""
{'='*60}
MANUAL CONVERSION INSTRUCTIONS
{'='*60}

If automatic conversion fails, you can manually convert:

1. First, export from MLX to Hugging Face format:

   python -m mlx_lm.fuse \\
     --model {base_model} \\
     --adapter-path {adapter_path} \\
     --save-path ./training/output/merged \\
     --de-quantize

2. Then convert to GGUF (requires llama.cpp):

   git clone https://github.com/ggerganov/llama.cpp.git
   cd llama.cpp
   pip install -r requirements.txt
   python convert_hf_to_gguf.py ../training/output/merged \\
     --outfile ../training/output/model.gguf \\
     --outtype q4_k_m

3. Create Ollama model:

   # Create Modelfile pointing to the GGUF
   ollama create pigeonai-style -f training/output/Modelfile

Alternative: Use the merged MLX model directly with mlx_lm.generate
for testing before converting to Ollama.
{'='*60}
""")


def main():
    parser = argparse.ArgumentParser(
        description='Convert fine-tuned model to Ollama format'
    )
    parser.add_argument(
        '--adapter-path',
        type=Path,
        default=Path('training/output/adapters'),
        help='Path to LoRA adapter'
    )
    parser.add_argument(
        '--base-model',
        type=str,
        default='mlx-community/Llama-3.2-3B-Instruct-4bit',
        help='Base model (HuggingFace path)'
    )
    parser.add_argument(
        '--output',
        type=Path,
        default=Path('training/output/ollama'),
        help='Output directory'
    )
    parser.add_argument(
        '--model-name',
        type=str,
        default='pigeonai-style',
        help='Ollama model name'
    )
    parser.add_argument(
        '--quantization',
        type=str,
        default='q4_k_m',
        choices=['q4_0', 'q4_k_m', 'q5_k_m', 'q8_0', 'f16'],
        help='Quantization type (default: q4_k_m)'
    )
    parser.add_argument(
        '--skip-merge',
        action='store_true',
        help='Skip adapter merge (use existing merged model)'
    )
    parser.add_argument(
        '--modelfile-only',
        action='store_true',
        help='Only create Modelfile (for existing GGUF)'
    )
    parser.add_argument(
        '--gguf-path',
        type=Path,
        help='Path to existing GGUF file (for modelfile-only)'
    )

    args = parser.parse_args()

    # Just create Modelfile for existing GGUF
    if args.modelfile_only:
        if not args.gguf_path:
            print("Error: --gguf-path required with --modelfile-only")
            sys.exit(1)
        modelfile_path = create_ollama_modelfile(
            args.gguf_path,
            args.output,
            args.model_name,
        )
        create_ollama_model(modelfile_path, args.model_name)
        return

    # Check adapter exists
    if not args.adapter_path.exists():
        print(f"Error: Adapter not found at {args.adapter_path}")
        print("Run fine_tune.py first to train the model.")
        sys.exit(1)

    # Merge adapter with base model
    merged_path = args.output / "merged"
    if not args.skip_merge:
        try:
            merge_adapter_mlx(args.base_model, args.adapter_path, merged_path)
        except Exception as e:
            print(f"Error merging adapter: {e}")
            alternative_conversion_instructions(args.adapter_path, args.base_model)
            sys.exit(1)

    # Convert to GGUF
    gguf_path = args.output / f"{args.model_name}.gguf"
    try:
        result = convert_to_gguf(merged_path, gguf_path, args.quantization)
        if result is None:
            alternative_conversion_instructions(args.adapter_path, args.base_model)
            # Still create modelfile pointing to merged model for testing
            create_ollama_modelfile(merged_path, args.output, args.model_name)
            return
    except Exception as e:
        print(f"Error converting to GGUF: {e}")
        alternative_conversion_instructions(args.adapter_path, args.base_model)
        return

    # Create Ollama Modelfile and model
    modelfile_path = create_ollama_modelfile(
        gguf_path,
        args.output,
        args.model_name,
    )
    create_ollama_model(modelfile_path, args.model_name)


if __name__ == '__main__':
    main()
