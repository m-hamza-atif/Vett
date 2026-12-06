# Fine-tuned scorer deployment

Vett's fine-tuned scorer is built with Llama. The shared model bundle contains the quantized GGUF with the trained adapter merged into Llama 3.2 3B Instruct, its Ollama Modelfile, license, attribution notice, checksum and a scoring probe.

## Import before Jenkins deployment

Download the bundle from Hamza and place the GGUF and Modelfile in the same directory. On the host running the Ollama instance reachable from Kind, verify the file and import it.

```powershell
(Get-FileHash .\vett-q4_k_m.gguf -Algorithm SHA256).Hash
ollama create llama-vett:3b -f .\Modelfile
ollama show llama-vett:3b
```

Compare the hash with `SHA256SUMS.txt` before importing. Then deploy the reviewed Git revision through Jenkins. `k8s/runtime.env` sets `SCORER_OLLAMA_MODEL=llama-vett:3b` for the scoring service and `OLLAMA_MODEL=llama3.2:3b` for the debate agents. The scorer's readiness probe checks that its configured model exists.

## Verify an actual score

From the download directory, send the supplied probe to the scorer pod.

```powershell
Get-Content -Raw -Encoding utf8 .\score-request.json |
  kubectl -n idea-validator exec -i deployment/scorer-verdict -- python -c "import json,sys,httpx; r=httpx.post('http://127.0.0.1:8000/score', json=json.load(sys.stdin), timeout=420, trust_env=False); print(r.status_code,r.headers.get('X-Vett-Model'),r.text); r.raise_for_status(); assert r.headers.get('X-Vett-Model') == r.json()['model'] == 'llama-vett:3b'"
```

Save the output for the deployment evidence. The HTTP response must be 200 and both model fields must show `llama-vett:3b`. A Groq response shows the fallback was used and does not demonstrate tuned scoring.
