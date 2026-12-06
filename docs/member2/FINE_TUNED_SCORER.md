# Fine-tuned scorer deployment

Vett's fine-tuned scorer is built with Llama. The shared model bundle contains the quantized GGUF with the trained adapter merged into Llama 3.2 3B Instruct, its Ollama Modelfile, license, attribution notice, checksum and a scoring probe.

## Import before Jenkins deployment

Obtain the bundle from Muhammad Hamza Atif and place the GGUF and Modelfile in the same directory. Huzaima verified the downloaded bundle locally. Hamza still needs to confirm a working download for assessors. Guide ?6.2 calls for a release asset or registry for large weights. Vett had no GitHub release asset at the submission audit, and instructor access to the team's Drive share is unconfirmed. On the host running the Ollama instance reachable from Kind, verify the file and import it.

```powershell
$expectedModelHash = ((Get-Content -LiteralPath .\SHA256SUMS.txt -TotalCount 1) -split '\s+')[0]
$actualModelHash = (Get-FileHash -LiteralPath .\vett-q4_k_m.gguf -Algorithm SHA256).Hash
if ($actualModelHash -ne $expectedModelHash) { throw 'GGUF checksum mismatch' }
ollama create llama-vett:3b -f .\Modelfile
ollama show llama-vett:3b
```

Before importing, compare the hash with `SHA256SUMS.txt`. The verified `vett-q4_k_m.gguf` is 2,019,377,376 bytes and has SHA-256 `a96c0e647fc53ec7abc49a526e69e9c7100c06590167e140c80f2589936e16f2`. Then deploy the reviewed Git revision through Jenkins. `k8s/runtime.env` sets `SCORER_OLLAMA_MODEL=llama-vett:3b` for the scoring service and `OLLAMA_MODEL=llama3.2:3b` for the debate agents. The scorer's readiness probe checks that its configured model exists.

## Verify an actual score

From the download directory, send the supplied probe to the scorer pod.

```powershell
Get-Content -Raw -Encoding utf8 .\score-request.json |
  kubectl -n idea-validator exec -i deployment/scorer-verdict -- python -c "import json,sys,httpx; r=httpx.post('http://127.0.0.1:8000/score', json=json.load(sys.stdin), timeout=420, trust_env=False); print(r.status_code,r.headers.get('X-Vett-Model'),r.text); r.raise_for_status(); assert r.headers.get('X-Vett-Model') == r.json()['model'] == 'llama-vett:3b'"
```

Save the output for the deployment evidence. The HTTP response must be 200 and both model fields must show `llama-vett:3b`. A Groq response shows the fallback was used and does not demonstrate tuned scoring.

The saved Kubernetes probe from published revision `822a3a67b27707a853ca4aa0e2be479385d29596` returned HTTP 200 with `llama-vett:3b` in both fields after Jenkins delivery build #6. [Final handover](IMPLEMENTATION_HANDOVER.md#verified-deployment-and-serving)
