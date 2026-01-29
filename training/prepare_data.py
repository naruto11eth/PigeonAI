#!/usr/bin/env python3
"""Prepare training data from exported messages for fine-tuning."""

import argparse
import json
import random
from pathlib import Path
from typing import Optional


def create_training_examples(
    conversations: list[dict],
    context_messages: int = 5,
    min_response_length: int = 2,
) -> list[dict]:
    """Convert conversations to training examples.

    Each example has context (previous messages) and the user's response.

    Args:
        conversations: List of conversation dictionaries
        context_messages: Number of previous messages to include as context
        min_response_length: Minimum words in response to include

    Returns:
        List of training examples
    """
    examples = []

    for conv in conversations:
        messages = conv.get('messages', [])
        contact_name = conv.get('contact_name', 'Someone')

        for i, msg in enumerate(messages):
            # Only train on outgoing (user's) messages
            if not msg.get('is_outgoing'):
                continue

            response = msg['text'].strip()

            # Skip very short responses
            if len(response.split()) < min_response_length:
                continue

            # Get context (previous messages)
            start_idx = max(0, i - context_messages)
            context_msgs = messages[start_idx:i]

            # Need at least one context message
            if not context_msgs:
                continue

            # Format context as conversation
            context_lines = []
            for ctx_msg in context_msgs:
                sender = "You" if ctx_msg['is_outgoing'] else contact_name
                context_lines.append(f"{sender}: {ctx_msg['text']}")

            context = "\n".join(context_lines)

            # Create training example
            example = {
                "instruction": f"Reply to this conversation naturally in your texting style:\n\n{context}",
                "input": "",
                "output": response,
            }
            examples.append(example)

    return examples


def create_style_examples(conversations: list[dict]) -> list[dict]:
    """Create examples that teach the model your specific style patterns.

    Args:
        conversations: List of conversation dictionaries

    Returns:
        List of style-focused training examples
    """
    examples = []

    # Collect all outgoing messages
    my_messages = []
    for conv in conversations:
        for msg in conv.get('messages', []):
            if msg.get('is_outgoing'):
                my_messages.append(msg['text'].strip())

    # Create style continuation examples
    for msg in my_messages:
        if len(msg) < 10:  # Skip very short
            continue

        # Split message and use first part as prompt
        words = msg.split()
        if len(words) < 4:
            continue

        split_point = len(words) // 2
        prompt = " ".join(words[:split_point])
        completion = " ".join(words[split_point:])

        example = {
            "instruction": "Complete this message in your natural texting style:",
            "input": prompt,
            "output": completion,
        }
        examples.append(example)

    return examples


def prepare_training_data(
    input_path: Path,
    output_path: Path,
    context_messages: int = 5,
    train_split: float = 0.9,
    include_style_examples: bool = True,
    seed: Optional[int] = 42,
) -> dict:
    """Prepare and split training data.

    Args:
        input_path: Path to exported messages JSON
        output_path: Base path for output files (will create train.jsonl and eval.jsonl)
        context_messages: Number of context messages to include
        train_split: Fraction of data for training (rest for eval)
        include_style_examples: Include style continuation examples
        seed: Random seed for reproducibility

    Returns:
        Statistics about the prepared data
    """
    if seed is not None:
        random.seed(seed)

    # Load exported messages
    with open(input_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    conversations = data.get('conversations', [])
    print(f"Loaded {len(conversations)} conversations")

    # Create training examples
    examples = create_training_examples(
        conversations,
        context_messages=context_messages,
    )
    print(f"Created {len(examples)} conversation examples")

    if include_style_examples:
        style_examples = create_style_examples(conversations)
        examples.extend(style_examples)
        print(f"Added {len(style_examples)} style examples")

    # Shuffle
    random.shuffle(examples)

    # Split
    split_idx = int(len(examples) * train_split)
    train_examples = examples[:split_idx]
    eval_examples = examples[split_idx:]

    # Save
    output_path.parent.mkdir(parents=True, exist_ok=True)

    train_path = output_path.parent / f"{output_path.stem}_train.jsonl"
    eval_path = output_path.parent / f"{output_path.stem}_eval.jsonl"

    with open(train_path, 'w', encoding='utf-8') as f:
        for ex in train_examples:
            f.write(json.dumps(ex, ensure_ascii=False) + '\n')

    with open(eval_path, 'w', encoding='utf-8') as f:
        for ex in eval_examples:
            f.write(json.dumps(ex, ensure_ascii=False) + '\n')

    # Also save combined for some training setups
    combined_path = output_path.parent / f"{output_path.stem}.jsonl"
    with open(combined_path, 'w', encoding='utf-8') as f:
        for ex in examples:
            f.write(json.dumps(ex, ensure_ascii=False) + '\n')

    stats = {
        'total_examples': len(examples),
        'train_examples': len(train_examples),
        'eval_examples': len(eval_examples),
        'train_path': str(train_path),
        'eval_path': str(eval_path),
        'combined_path': str(combined_path),
    }

    print(f"\nData prepared!")
    print(f"  Total examples: {stats['total_examples']}")
    print(f"  Training: {stats['train_examples']}")
    print(f"  Evaluation: {stats['eval_examples']}")
    print(f"  Files saved to: {output_path.parent}")

    return stats


def main():
    parser = argparse.ArgumentParser(description='Prepare training data for fine-tuning')
    parser.add_argument(
        '-i', '--input',
        type=Path,
        default=Path('training/data/raw_messages.json'),
        help='Input file (exported messages)'
    )
    parser.add_argument(
        '-o', '--output',
        type=Path,
        default=Path('training/data/training_data'),
        help='Output base path'
    )
    parser.add_argument(
        '--context',
        type=int,
        default=5,
        help='Number of context messages (default: 5)'
    )
    parser.add_argument(
        '--train-split',
        type=float,
        default=0.9,
        help='Training split ratio (default: 0.9)'
    )
    parser.add_argument(
        '--no-style-examples',
        action='store_true',
        help='Skip style continuation examples'
    )
    parser.add_argument(
        '--seed',
        type=int,
        default=42,
        help='Random seed (default: 42)'
    )

    args = parser.parse_args()

    prepare_training_data(
        input_path=args.input,
        output_path=args.output,
        context_messages=args.context,
        train_split=args.train_split,
        include_style_examples=not args.no_style_examples,
        seed=args.seed,
    )


if __name__ == '__main__':
    main()
