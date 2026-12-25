"""Download only the public, pinned E5 ONNX model. No clinic data is uploaded."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.setdefault('HF_HUB_DISABLE_TELEMETRY', '1')
os.environ.setdefault('HF_HUB_DISABLE_SYMLINKS_WARNING', '1')

def main():
    from huggingface_hub import HfApi, hf_hub_download
    repo = 'intfloat/multilingual-e5-small'
    directory = ROOT/'models/multilingual-e5-small'
    directory.mkdir(parents=True,exist_ok=True)
    revision = HfApi(token=False).model_info(repo,token=False).sha
    manifest = {'model':repo,'revision':revision,'backend':'ONNX Runtime CPU',
                'precision':'FP32','files':{},'downloaded_at':datetime.now(timezone.utc).isoformat()}
    for filename in ('onnx/model.onnx','onnx/tokenizer.json','onnx/config.json'):
        print('Downloading '+filename,flush=True)
        file=Path(hf_hub_download(repo,filename,revision=revision,token=False,local_dir=directory))
        digest=hashlib.sha256()
        with file.open('rb') as stream:
            for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
        manifest['files'][filename]={'bytes':file.stat().st_size,'sha256':digest.hexdigest()}
    (directory/'model_manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(json.dumps(manifest,indent=2),flush=True)

if __name__=='__main__':main()
