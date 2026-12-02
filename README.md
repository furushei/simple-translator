# Simple Translator

[![Tests](https://github.com/furushei/simple-translator/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/furushei/simple-translator/actions/workflows/test.yml)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Simple translator using the Claude and OpenAI APIs. This application allows you to translate text entered manually, pasted from the clipboard, or loaded from the clipboard at startup, then copy the translated text back to the clipboard.

## Requirements

- Python 3.11+ (uses the standard-library `tomllib` module)
- Tkinter
- Anthropic and/or OpenAI API key (at least one)

## Installation

1. Create and activate a virtual environment (recommended).
   Windows:
   ```
   python -m venv venv
   venv\Scripts\activate
   ```

   macOS/Linux:
   ```
   python3 -m venv venv
   source venv/bin/activate
   ```

2. Install the dependencies.
   ```
   pip install -r requirements.txt
   ```

3. Create a `.env` file and set your API key(s). Only the key matching the
   models you use is required.
   ```
   ANTHROPIC_API_KEY=your_anthropic_api_key_here
   OPENAI_API_KEY=your_openai_api_key_here
   ```

## Configuration

The available models, default model, max-token options, and target languages
are defined in [`config.toml`](config.toml). Edit this file to change the
options shown in the app without modifying the source code:

```toml
default_model = "claude-haiku-5-5"
models = [
    "claude-fable-5-2",
    "claude-opus-5-5",
    "claude-sonnet-5-5",
    "claude-haiku-5-5",
    "gpt-6.2-sol",
    "gpt-6.1-terra",
    "gpt-6-luna",
]
max_tokens = 16000
max_tokens_options = [4000, 8000, 16000, 32000]

[languages]
Japanese = "Japanese"
English = "English"
```

The API provider is inferred from the model id prefix: `claude-*` models use
the Anthropic API (`ANTHROPIC_API_KEY`) and `gpt-*` models use the OpenAI API
(`OPENAI_API_KEY`).

Note: the default models (both Claude and GPT) think before answering, and
the max-tokens budget also covers these thinking/reasoning tokens. A small
value can cut the translation short or leave no room for visible output, so
the default is 16000. You are billed only for the tokens actually generated,
not for the limit, so a higher value does not make short translations cost
more.

If `config.toml` is missing or invalid, the app falls back to its built-in
defaults. If you have customized `models` in an existing `config.toml`, add
the GPT model ids to your list to see them in the dropdown.

## Usage

1. Launch the application.
   ```
   python main.py
   ```

   To load text from the clipboard at startup, launch it with:
   ```
   python main.py --load-clipboard
   ```

2. Load text from the clipboard with the "Paste" button or enter it manually.

3. Select the target language for translation.

4. Click the "Translate" button.

5. Copy the translated result to the clipboard.

## Supported Languages

- Japanese
- English

## License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.
