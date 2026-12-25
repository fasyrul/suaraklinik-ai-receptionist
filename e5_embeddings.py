"""Encode clinic passages and questions with local E5 or Cloud (Gemini/OpenAI) embeddings."""

import math
from pathlib import Path
from data import cloud_client, cloud_credentials

MODEL_DIR = Path(__file__).resolve().parent / "models" / "multilingual-e5-small"

class RagError(Exception):
    pass


class CloudEmbedder:
    """L2-normalized cloud embedding encoder (Gemini / OpenAI) with E5-compatible interface."""

    def __init__(self, provider: str, model: str):
        if not cloud_credentials.get_api_key(provider):
            raise RagError(f"Kunci API untuk {provider} belum ditetapkan dalam .env.local.")
        self.provider = provider
        self.model = model

    def token_count(self, text: str) -> int:
        # Conservative word/char token estimate for single-chunk FAQ validation.
        return max(1, len((text or "").split()) * 4 // 3)

    def embed(self, texts: list[str], prefix: str = "") -> list[list[float]]:
        cleaned = [t.strip() for t in texts]
        vectors: list[list[float]] = []
        for i in range(0, len(cleaned), 25):
            out = cloud_client.embed_texts(self.provider, self.model, cleaned[i:i + 25])
            for vec in out["vectors"]:
                norm = math.sqrt(sum(x * x for x in vec)) or 1.0
                vectors.append([x / norm for x in vec])
        return vectors


class E5Embedder:
    def __init__(self, model_dir=MODEL_DIR):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self.np=np
        if not (model_dir/'onnx/model.onnx').exists():raise RagError('Jalankan SETUP_RAG.cmd dahulu.')
        self.tokenizer=Tokenizer.from_file(str(model_dir/'onnx/tokenizer.json'))
        self.tokenizer.no_truncation();self.tokenizer.no_padding()
        options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
        self.session=ort.InferenceSession(str(model_dir/'onnx/model.onnx'),sess_options=options,providers=['CPUExecutionProvider'])
        self.names={x.name for x in self.session.get_inputs()}
    def token_count(self,text):return len(self.tokenizer.encode(text).ids)
    def embed(self,texts,prefix):
        np=self.np;output=[]
        for text in texts:  # small batches keep peak RAM down on the 8 GB laptop
            encoding=self.tokenizer.encode(prefix+text)
            if len(encoding.ids)>512:raise RagError('Teks melebihi had 512 token embedding.')
            ids=np.asarray([encoding.ids],dtype=np.int64);mask=np.ones(ids.shape,dtype=np.int64)
            inputs={'input_ids':ids,'attention_mask':mask}
            if 'token_type_ids' in self.names:inputs['token_type_ids']=np.zeros(ids.shape,dtype=np.int64)
            outputs=self.session.run(None,{k:v for k,v in inputs.items() if k in self.names})
            hidden=outputs[0]
            pooled=(hidden*mask[...,None]).sum(axis=1)/mask.sum(axis=1)[:,None]
            pooled=pooled/np.linalg.norm(pooled,axis=1,keepdims=True)
            output.append(pooled[0].astype(np.float32).tolist())
        return output
