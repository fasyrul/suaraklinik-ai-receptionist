"""Download the public multilingual Whisper base conversion; retain a revision manifest."""
import hashlib
import json
import os
from pathlib import Path
os.environ.setdefault('HF_HUB_DISABLE_TELEMETRY', '1')
os.environ.setdefault('HF_HUB_DISABLE_SYMLINKS_WARNING', '1')
from huggingface_hub import HfApi, hf_hub_download

def main():
    root = Path(__file__).resolve().parent / 'models/whisper-base'
    root.mkdir(parents=True, exist_ok=True)
    manifest_path = root / 'model_manifest.json'
    previous = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() else {}
    repo = 'Systran/faster-whisper-base'
    revision = previous.get('revision') or HfApi(token=False).model_info(repo, token=False).sha
    manifest = {'model': repo, 'revision': revision, 'origin': 'openai/whisper-base', 'files': {}}
    for name in ('model.bin', 'config.json', 'tokenizer.json', 'vocabulary.txt'):
        print('Downloading ' + name, flush=True)
        file = Path(hf_hub_download(repo, name, revision=revision, token=False, local_dir=root))
        manifest['files'][name] = {'bytes': file.stat().st_size, 'sha256': hashlib.sha256(file.read_bytes()).hexdigest()}
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print('Whisper base ready: ' + revision, flush=True)

if __name__ == '__main__':
    main()
