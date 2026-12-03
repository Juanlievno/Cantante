"""A private key file, separate from portable user settings. Never logs values."""
import json
import os
from pathlib import Path
import tempfile

def key_path(root):
    return Path(root) / 'config/gemini-private.json'

def load_key(root):
    try:
        data = json.loads(key_path(root).read_text(encoding='utf-8'))
        value = data.get('api_key', '')
        if not isinstance(value, str):
            raise ValueError()
        return value.strip()
    except FileNotFoundError:
        return ''
    except (OSError, ValueError, AttributeError):
        raise ValueError('No se pudo leer la clave local Gemini. Vuelve a guardarla en Conversación.') from None

def save_key(root, value):
    value = value.strip()
    if not value or len(value) > 512 or any(ord(c) < 33 or ord(c) > 126 for c in value):
        raise ValueError('Pega solo la clave de Gemini, sin espacios, comillas ni saltos de línea.')
    if any(c in value for c in ('"', "'")):
        raise ValueError('Pega la clave Gemini sin comillas.')
    path = key_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.gemini-private-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump({'api_key': value}, stream)
        os.chmod(name, 0o600)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)
