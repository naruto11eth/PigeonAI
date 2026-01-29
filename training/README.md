# Fine-Tuning Pipeline for PigeonAI

Train a local LLM to match your personal texting style.

## Requirements

- Apple Silicon Mac (M1/M2/M3)
- 8GB+ unified memory (16GB+ recommended)
- 50+ outgoing messages in PigeonAI database

## Quick Start

### 1. Install Dependencies

```bash
pip install -r training/requirements.txt
```

### 2. Export Your Messages

First, sync some messages in PigeonAI, then export:

```bash
python training/export_messages.py
```

This creates `training/data/raw_messages.json` with your conversations.

### 3. Prepare Training Data

```bash
python training/prepare_data.py
```

Creates training examples in `training/data/`:
- `training_data_train.jsonl` - Training set (90%)
- `training_data_eval.jsonl` - Evaluation set (10%)

### 4. Fine-Tune the Model

```bash
python training/fine_tune.py
```

This uses MLX-LM for efficient training on Apple Silicon.
Default base model: `Llama-3.2-3B-Instruct-4bit`

**Options:**
```bash
python training/fine_tune.py \
  --model mlx-community/Llama-3.2-3B-Instruct-4bit \
  --lora-rank 8 \
  --batch-size 4 \
  --epochs 3
```

### 5. Convert to Ollama

```bash
python training/convert_to_ollama.py
```

Creates an Ollama model called `pigeonai-style`.

### 6. Use in PigeonAI

Update your `.env`:
```
OLLAMA_MODEL=pigeonai-style
```

Then restart PigeonAI!

## File Structure

```
training/
├── README.md              # This file
├── requirements.txt       # Python dependencies
├── export_messages.py     # Step 1: Export from DB
├── prepare_data.py        # Step 2: Format for training
├── fine_tune.py          # Step 3: Train with MLX
├── convert_to_ollama.py  # Step 4: Create Ollama model
├── data/                  # Generated data files
│   ├── raw_messages.json
│   ├── training_data_train.jsonl
│   └── training_data_eval.jsonl
└── output/               # Training outputs
    ├── adapters/         # LoRA adapters
    └── ollama/           # Ollama model files
```

## Tips

### Getting Better Results

1. **More data is better**: Try to have 200+ outgoing messages
2. **Quality over quantity**: Personal 1:1 chats work better than groups
3. **Consistent style**: Train on chats where you write naturally

### Training Parameters

| Parameter | Default | Notes |
|-----------|---------|-------|
| `--lora-rank` | 8 | Higher = more capacity, more memory |
| `--batch-size` | 4 | Lower if running out of memory |
| `--epochs` | 3 | More epochs if underfitting |
| `--lr` | 1e-5 | Lower if loss is unstable |

### Memory Usage (Approximate)

| Model | VRAM Needed |
|-------|-------------|
| Llama-3.2-3B-4bit | ~6GB |
| Mistral-7B-4bit | ~8GB |
| Llama-3.1-8B-4bit | ~10GB |

## Troubleshooting

### "MLX not found"
```bash
pip install mlx mlx-lm --upgrade
```

### "Out of memory"
- Reduce `--batch-size` to 2 or 1
- Use a smaller model (3B instead of 8B)
- Close other apps using GPU

### "Not enough training data"
- Sync more messages in PigeonAI first
- Try `--include-groups` when exporting
- Lower `--min-length` to 2

### "Model quality is bad"
- Train for more epochs (5-10)
- Increase `--lora-rank` to 16
- Check your training data for quality
